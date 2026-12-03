"""Phone reminders: subscribing a browser, its settings, and the hourly job.

A subscription is named by its `endpoint` (the push service address), sent
in the request body rather than the URL so it stays out of access logs.
"""

import logging
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import delete, select

from task_master.auth.users import CurrentUserDep
from task_master.dependencies import NowDep, SessionDep, SettingsDep
from task_master.models import PushSubscription, User
from task_master.push import PushMessage, PushResult, PushSender, is_allowed_endpoint
from task_master.reminders import record_result, send_due_reminders
from task_master.schemas import (
    PushConfig,
    PushEndpoint,
    PushSendReport,
    PushSubscriptionRead,
    PushSubscriptionSave,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/push", tags=["push"])

# Phones and browsers per account; saving one more drops the oldest.
MAX_SUBSCRIPTIONS_PER_USER = 10
TEST_MESSAGE = PushMessage(
    title="Reminders are on",
    body="This is how Task Master reminders will look on this phone.",
    tag="test",
)


def get_push_sender(request: Request) -> PushSender | None:
    """The app's push sender, or None when reminders are off."""
    sender: PushSender | None = request.app.state.push_sender
    return sender


PushSenderDep = Annotated[PushSender | None, Depends(get_push_sender)]


@router.get("/config")
async def handle_push_config(
    _: CurrentUserDep, settings: SettingsDep, sender: PushSenderDep
) -> PushConfig:
    """Whether reminders work here, and the public key to subscribe with."""
    available = sender is not None
    return PushConfig(
        available=available,
        public_key=settings.vapid_public_key if available else None,
    )


@router.put("/subscriptions")
async def handle_save_subscription(
    body: PushSubscriptionSave, user: CurrentUserDep, session: SessionDep, now: NowDep
) -> PushSubscriptionRead:
    """Save this browser's subscription and reminder settings.

    The endpoint belongs to one device, so if another account saved it
    before, it moves to this one. Only alerts from now on are pushed.
    """
    if not is_allowed_endpoint(body.endpoint):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unsupported push service",
        )
    subscription = await session.scalar(
        select(PushSubscription).where(PushSubscription.endpoint == body.endpoint)
    )
    if subscription is None or subscription.user_id != user.id:
        if subscription is not None:
            await session.delete(subscription)
            await session.flush()
        subscription = PushSubscription(
            user_id=user.id, endpoint=body.endpoint, alerts_sent_until=now
        )
        session.add(subscription)
    subscription.p256dh = body.keys.p256dh
    subscription.auth = body.keys.auth
    for name, value in body.model_dump(exclude={"endpoint", "keys"}).items():
        setattr(subscription, name, value)
    await session.flush()
    await _drop_oldest_beyond_limit(session, user)
    await session.commit()
    return PushSubscriptionRead.model_validate(subscription)


@router.post("/subscriptions/lookup")
async def handle_lookup_subscription(
    body: PushEndpoint, user: CurrentUserDep, session: SessionDep
) -> PushSubscriptionRead:
    """This browser's saved settings; 404 if it has not subscribed."""
    subscription = await _owned(session, user, body.endpoint)
    return PushSubscriptionRead.model_validate(subscription)


@router.post("/subscriptions/remove", status_code=status.HTTP_204_NO_CONTENT)
async def handle_remove_subscription(
    body: PushEndpoint, user: CurrentUserDep, session: SessionDep
) -> Response:
    """Stop reminders on this browser. Removing it again changes nothing."""
    await session.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint == body.endpoint,
            PushSubscription.user_id == user.id,
        )
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/test", status_code=status.HTTP_202_ACCEPTED)
async def handle_send_test(
    body: PushEndpoint,
    user: CurrentUserDep,
    session: SessionDep,
    sender: PushSenderDep,
    now: NowDep,
) -> Response:
    """Send one example reminder to this browser."""
    if sender is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Reminders are not set up",
        )
    subscription = await _owned(session, user, body.endpoint)
    result = await sender.send(subscription, TEST_MESSAGE)
    record_result(subscription, result, now)
    await session.commit()
    if result is PushResult.GONE:
        await session.delete(subscription)
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Subscription not found"
        )
    if result is PushResult.FAILED:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The push service did not accept the reminder",
        )
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post("/send-due")
async def handle_send_due(
    session: SessionDep,
    settings: SettingsDep,
    sender: PushSenderDep,
    now: NowDep,
    authorization: Annotated[str | None, Header()] = None,
) -> PushSendReport:
    """Send every reminder now due. Called hourly by the reminders workflow.

    Needs `Authorization: Bearer <cron secret>`; without a configured secret
    the endpoint does not exist (404), so nobody can trigger it.
    """
    if settings.cron_secret is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    expected = f"Bearer {settings.cron_secret.get_secret_value()}"
    if authorization is None or not secrets.compare_digest(
        authorization.encode(), expected.encode()
    ):
        logger.warning("Reminders job refused", extra={"event": "cron_refused"})
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    if sender is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Reminders are not set up",
        )
    report = await send_due_reminders(session, sender, now)
    logger.info(
        "Reminders sent",
        extra={
            "event": "reminders_sent",
            "sent": report.sent,
            "failed": report.failed,
            "removed": report.removed,
        },
    )
    return PushSendReport(
        sent=report.sent, failed=report.failed, removed=report.removed
    )


async def _owned(session: SessionDep, user: User, endpoint: str) -> PushSubscription:
    subscription = await session.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == endpoint,
            PushSubscription.user_id == user.id,
        )
    )
    if subscription is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Subscription not found"
        )
    return subscription


async def _drop_oldest_beyond_limit(session: SessionDep, user: User) -> None:
    keep = (
        select(PushSubscription.id)
        .where(PushSubscription.user_id == user.id)
        .order_by(PushSubscription.updated_at.desc(), PushSubscription.id.desc())
        .limit(MAX_SUBSCRIPTIONS_PER_USER)
    )
    await session.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user.id,
            PushSubscription.id.not_in(keep.scalar_subquery()),
        )
    )
