"""Phone reminders: what each one says, and the hourly job that sends them.

Each subscription (one phone or browser) has a morning and an evening hour
in its owner's time zone. The job runs once an hour (a GitHub workflow calls
`POST /push/send-due`), so a reminder goes out in the first run at or after
its hour, and up to `CATCH_UP_HOURS` later if runs were missed; after that
the day's reminder is skipped. Nothing is sent when there is nothing to do.

- Morning: the first open task of today's three and its next step, or, with
  no three picked, how many suggestions are waiting. With alerts on, the
  bell's new notifications follow, one push each (at most `MAX_ALERTS`).
- Evening: routines due today and not yet ticked.

Each subscription remembers when a push last got through and since when
every push has failed. After `STOPPED_AFTER` of failures (for example when
the VAPID keys changed) the bell says so, once per spell, since the phone
itself can no longer be told. The web app also renews a subscription made
with an old key by itself when it opens (`web/src/reminders.ts`).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from task_master.alerts import check_notifications
from task_master.day_guide import load_suggestions
from task_master.models import (
    DailyPlan,
    DailyPlanItem,
    Notification,
    NotificationKind,
    PushSubscription,
    Task,
    TaskStatus,
    User,
)
from task_master.push import PushMessage, PushResult, PushSender
from task_master.routines import load_due_routines
from task_master.schemas import TaskRead

# A missed hourly run is made up for this many hours after the chosen hour.
CATCH_UP_HOURS = 3
# The bell's alerts sent with one morning reminder, newest left for the bell.
MAX_ALERTS = 3
# How long pushes to a phone must keep failing before the bell says so.
STOPPED_AFTER = timedelta(days=5)
# Where a tapped reminder opens: the web app reads the hash (`App.tsx`).
TODAY_URL = "/"
ALERT_URLS = {
    NotificationKind.GOAL_DEADLINE: "/#goals",
    NotificationKind.GOAL_DONE: "/#goals",
    NotificationKind.GOAL_STALE: "/#goals",
    NotificationKind.TASKS_DUE_SOON: "/#tasks",
    NotificationKind.REMINDERS_STOPPED: "/#settings",
}


@dataclass
class SendReport:
    """What one run of the job did, for its log line and the workflow."""

    sent: int = 0
    failed: int = 0
    removed: int = 0
    gone: list[uuid.UUID] = field(default_factory=list[uuid.UUID])


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def is_due(hour: int, sent_on: date | None, local_now: datetime) -> bool:
    """Whether a reminder set for `hour` should go out at `local_now`."""
    return (
        sent_on != local_now.date() and hour <= local_now.hour < hour + CATCH_UP_HOURS
    )


async def morning_message(
    session: AsyncSession, user: User, today: date
) -> PushMessage | None:
    """Today's three and where to start, or a nudge to pick them."""
    rows = await session.scalars(
        select(Task)
        .join(DailyPlanItem, DailyPlanItem.task_id == Task.id)
        .join(DailyPlan, DailyPlan.id == DailyPlanItem.plan_id)
        .where(
            DailyPlan.user_id == user.id,
            DailyPlan.plan_date == today,
            Task.status != TaskStatus.DONE,
        )
        .order_by(DailyPlanItem.rank)
    )
    open_tasks = [TaskRead.model_validate(task) for task in rows]
    if open_tasks:
        first = open_tasks[0]
        start = first.next_step or first.title
        more = len(open_tasks) - 1
        then = f" Then {_plural(more, 'more task')}." if more else ""
        return PushMessage(
            title="Your three for today",
            body=f"Start with: {start}.{then}",
            url=TODAY_URL,
            tag="morning",
        )
    planned = await session.scalar(
        select(DailyPlan.id).where(
            DailyPlan.user_id == user.id, DailyPlan.plan_date == today
        )
    )
    if planned is not None:
        # The three are picked and all done: nothing to remind about.
        return None
    suggestions = await load_suggestions(session, user.id, today, today, [])
    if not suggestions:
        return None
    waiting = _plural(len(suggestions), "suggestion")
    verb = "is" if len(suggestions) == 1 else "are"
    return PushMessage(
        title="No three picked yet",
        body=f"Pick today's three. {waiting} {verb} waiting.",
        url=TODAY_URL,
        tag="morning",
    )


async def evening_message(
    session: AsyncSession, user: User, today: date
) -> PushMessage | None:
    """Routines due today and not yet ticked, if any."""
    due = await load_due_routines(session, user.id, today, today)
    still_open = [routine for routine, done, _, _ in due if not done]
    if not still_open:
        return None
    count = len(still_open)
    more = f", and {count - 1} more" if count > 1 else ""
    return PushMessage(
        title=f"{_plural(count, 'routine')} still open today",
        body=f"{still_open[0].title}{more}. Keep your streak going.",
        url=TODAY_URL,
        tag="evening",
    )


async def alert_messages(
    session: AsyncSession, user: User, since: datetime | None, now: datetime
) -> list[PushMessage]:
    """The bell's unread notifications created after `since`, oldest first."""
    await check_notifications(session, user, now)
    statement = select(Notification).where(
        Notification.user_id == user.id, Notification.read_at.is_(None)
    )
    if since is not None:
        statement = statement.where(Notification.created_at > since)
    rows = await session.scalars(
        statement.order_by(Notification.created_at, Notification.id).limit(MAX_ALERTS)
    )
    return [
        PushMessage(
            title=row.title,
            body=row.body,
            url=ALERT_URLS.get(row.kind, TODAY_URL),
            tag=f"alert-{row.id}",
        )
        for row in rows
    ]


async def due_messages(
    session: AsyncSession,
    subscription: PushSubscription,
    user: User,
    now: datetime,
) -> list[PushMessage]:
    """Everything this subscription should get now; marks what was handled.

    A reminder whose time has come is marked handled even when there was
    nothing to say, so the next runs that day stay quiet.
    """
    local_now = now.astimezone(ZoneInfo(user.timezone))
    today = local_now.date()
    messages: list[PushMessage] = []
    if subscription.morning_enabled and is_due(
        subscription.morning_hour, subscription.morning_sent_on, local_now
    ):
        subscription.morning_sent_on = today
        morning = await morning_message(session, user, today)
        messages.extend([morning] if morning else [])
        if subscription.alerts_enabled:
            since = subscription.alerts_sent_until or subscription.created_at
            messages.extend(await alert_messages(session, user, since, now))
            subscription.alerts_sent_until = now
    if subscription.evening_enabled and is_due(
        subscription.evening_hour, subscription.evening_sent_on, local_now
    ):
        subscription.evening_sent_on = today
        evening = await evening_message(session, user, today)
        messages.extend([evening] if evening else [])
    return messages


async def send_due_reminders(
    session: AsyncSession, sender: PushSender, now: datetime
) -> SendReport:
    """Send every reminder now due, to every subscription; one run of the job."""
    report = SendReport()
    subscriptions = await session.scalars(
        select(PushSubscription).order_by(
            PushSubscription.created_at, PushSubscription.id
        )
    )
    for subscription in subscriptions.all():
        user = subscription.user
        if not user.is_active:
            continue
        messages = await due_messages(session, subscription, user, now)
        await _deliver(sender, subscription, messages, report, now)
        await _note_if_stopped(session, subscription, now)
    await _remove(session, report.gone)
    report.removed = len(report.gone)
    await session.commit()
    return report


async def _deliver(
    sender: PushSender,
    subscription: PushSubscription,
    messages: Sequence[PushMessage],
    report: SendReport,
    now: datetime,
) -> None:
    for message in messages:
        result = await sender.send(subscription, message)
        if result is PushResult.GONE:
            report.gone.append(subscription.id)
            return
        record_result(subscription, result, now)
        if result is PushResult.SENT:
            report.sent += 1
        else:
            report.failed += 1


def record_result(
    subscription: PushSubscription, result: PushResult, now: datetime
) -> None:
    """Remember a push that got through, or when pushes started failing."""
    if result is PushResult.SENT:
        subscription.last_sent_at = now
        subscription.failing_since = None
    elif result is PushResult.FAILED and subscription.failing_since is None:
        subscription.failing_since = now


async def _note_if_stopped(
    session: AsyncSession, subscription: PushSubscription, now: datetime
) -> None:
    """Put one note under the bell once a phone's pushes failed for days."""
    since = subscription.failing_since
    if since is None or now - since < STOPPED_AFTER:
        return
    await session.execute(
        insert(Notification)
        .values(
            id=uuid.uuid4(),
            user_id=subscription.user_id,
            kind=NotificationKind.REMINDERS_STOPPED,
            # One note per failing spell of one phone.
            key=f"reminders_stopped:{subscription.id}:{since.isoformat()}",
            title="Reminders stopped on one of your phones",
            body=(
                "Reminders have not reached it for 5 days. Open Task Master on "
                "that phone and turn reminders on again in Settings."
            ),
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "key"])
    )


async def _remove(session: AsyncSession, ids: Sequence[uuid.UUID]) -> None:
    if ids:
        await session.execute(
            delete(PushSubscription).where(PushSubscription.id.in_(ids))
        )
