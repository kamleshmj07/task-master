"""API tests for phone reminders. "Now" is pinned to 2026-11-22 12:00 UTC.

The push service is replaced by `FakeSender`, which records what would have
been sent; reminder hours are set around 12:00 to make them due.
"""

from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from task_master.config import Settings
from task_master.dependencies import get_now, get_session
from task_master.main import create_app
from task_master.models import PushSubscription, User
from task_master.push import PushMessage, PushResult
from task_master.reminders import is_due
from tests.conftest import FIXED_NOW, login_headers

pytestmark = [pytest.mark.anyio, pytest.mark.db]

Headers = dict[str, str]
ENDPOINT = "https://fcm.googleapis.com/fcm/send/phone-1"
KEYS = {"p256dh": "BPublicKey", "auth": "AuthSecret"}
CRON_SECRET = "c" * 32
CRON = {"Authorization": f"Bearer {CRON_SECRET}"}
TODAY = "2026-11-22"
HOUR = timedelta(hours=1)


class FakeSender:
    """Records each push and answers with `result`."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, PushMessage]] = []
        self.result = PushResult.SENT

    async def send(
        self, subscription: PushSubscription, message: PushMessage
    ) -> PushResult:
        self.sent.append((subscription.endpoint, message))
        return self.result

    @property
    def titles(self) -> list[str]:
        return [message.title for _, message in self.sent]


@pytest.fixture
def sender() -> FakeSender:
    return FakeSender()


@pytest.fixture
def push_app(
    settings: Settings, db_session: AsyncSession, sender: FakeSender
) -> FastAPI:
    """The app with reminders configured, a fake push service and the test DB."""

    async def override_session() -> AsyncIterator[AsyncSession]:
        yield db_session

    configured = settings.model_copy(
        update={"vapid_public_key": "BPublic", "cron_secret": SecretStr(CRON_SECRET)}
    )
    app = create_app(configured)
    app.state.push_sender = sender
    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_now] = lambda: FIXED_NOW
    return app


@pytest.fixture
async def push_client(push_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Like `api_client`, for `push_app`."""
    transport = ASGITransport(app=push_app)
    async with AsyncClient(transport=transport, base_url="https://test") as client:
        yield client


@pytest.fixture
async def owner(push_client: AsyncClient) -> Headers:
    return await login_headers(push_client, "owner@example.com")


async def subscribe(
    client: AsyncClient, headers: Headers, endpoint: str = ENDPOINT, /, **fields: Any
) -> Any:
    response = await client.put(
        "/push/subscriptions",
        json={"endpoint": endpoint, "keys": KEYS, **fields},
        headers=headers,
    )
    return response


async def send_due(client: AsyncClient) -> Any:
    response = await client.post("/push/send-due", headers=CRON)
    assert response.status_code == 200
    return response.json()


async def new_task(client: AsyncClient, headers: Headers, **fields: Any) -> Any:
    body = {"title": "Plan the week", "steps": ["List the meals"], **fields}
    return (await client.post("/tasks", json=body, headers=headers)).json()


NOON_ONLY: dict[str, Any] = {
    "morning_hour": 12,
    "evening_enabled": False,
    "alerts_enabled": False,
}


class TestConfig:
    async def test_offers_the_public_key_when_reminders_are_set_up(
        self, push_client: AsyncClient, owner: Headers
    ) -> None:
        response = await push_client.get("/push/config", headers=owner)

        assert response.json() == {"available": True, "public_key": "BPublic"}

    async def test_unavailable_without_vapid_keys(
        self, api_client: AsyncClient, auth_headers: Headers
    ) -> None:
        response = await api_client.get("/push/config", headers=auth_headers)

        assert response.json() == {"available": False, "public_key": None}

    async def test_needs_a_signed_in_user(self, push_client: AsyncClient) -> None:
        response = await push_client.get("/push/config")

        assert response.status_code == 401


class TestSaveSubscription:
    async def test_saves_with_default_hours(
        self, push_client: AsyncClient, owner: Headers
    ) -> None:
        response = await subscribe(push_client, owner)

        assert response.status_code == 200
        assert response.json() == {
            "endpoint": ENDPOINT,
            "morning_enabled": True,
            "morning_hour": 8,
            "evening_enabled": True,
            "evening_hour": 19,
            "alerts_enabled": True,
        }

    async def test_saving_again_updates_the_settings(
        self, push_client: AsyncClient, owner: Headers
    ) -> None:
        await subscribe(push_client, owner)

        response = await subscribe(
            push_client, owner, morning_hour=7, evening_enabled=False
        )

        assert response.json()["morning_hour"] == 7
        assert response.json()["evening_enabled"] is False

    async def test_refuses_an_unknown_push_service(
        self, push_client: AsyncClient, owner: Headers
    ) -> None:
        response = await subscribe(push_client, owner, "https://169.254.169.254/latest")

        assert response.status_code == 422

    @pytest.mark.parametrize("hour", [-1, 24])
    async def test_refuses_an_hour_outside_the_day(
        self, push_client: AsyncClient, owner: Headers, hour: int
    ) -> None:
        response = await subscribe(push_client, owner, morning_hour=hour)

        assert response.status_code == 422

    async def test_moves_to_whoever_signs_in_on_that_phone(
        self, push_client: AsyncClient, owner: Headers
    ) -> None:
        await subscribe(push_client, owner)
        stranger = await login_headers(push_client, "stranger@example.com")

        await subscribe(push_client, stranger)

        lookup = {"endpoint": ENDPOINT}
        mine = await push_client.post(
            "/push/subscriptions/lookup", json=lookup, headers=owner
        )
        theirs = await push_client.post(
            "/push/subscriptions/lookup", json=lookup, headers=stranger
        )
        assert mine.status_code == 404
        assert theirs.status_code == 200

    async def test_keeps_only_the_newest_ten_per_account(
        self, push_client: AsyncClient, owner: Headers, db_session: AsyncSession
    ) -> None:
        for number in range(11):
            await subscribe(push_client, owner, f"{ENDPOINT}-{number}")

        count = await db_session.scalar(
            select(func.count()).select_from(PushSubscription)
        )
        assert count == 10


class TestLookupAndRemove:
    async def test_lookup_of_an_unknown_phone_is_404(
        self, push_client: AsyncClient, owner: Headers
    ) -> None:
        response = await push_client.post(
            "/push/subscriptions/lookup", json={"endpoint": ENDPOINT}, headers=owner
        )

        assert response.status_code == 404

    async def test_remove_stops_reminders_and_can_repeat(
        self, push_client: AsyncClient, owner: Headers
    ) -> None:
        await subscribe(push_client, owner)
        body = {"endpoint": ENDPOINT}

        first = await push_client.post(
            "/push/subscriptions/remove", json=body, headers=owner
        )
        again = await push_client.post(
            "/push/subscriptions/remove", json=body, headers=owner
        )

        lookup = await push_client.post(
            "/push/subscriptions/lookup", json=body, headers=owner
        )
        assert (first.status_code, again.status_code) == (204, 204)
        assert lookup.status_code == 404

    async def test_cannot_remove_someone_elses_phone(
        self, push_client: AsyncClient, owner: Headers
    ) -> None:
        await subscribe(push_client, owner)
        stranger = await login_headers(push_client, "stranger@example.com")

        await push_client.post(
            "/push/subscriptions/remove", json={"endpoint": ENDPOINT}, headers=stranger
        )

        lookup = await push_client.post(
            "/push/subscriptions/lookup", json={"endpoint": ENDPOINT}, headers=owner
        )
        assert lookup.status_code == 200


class TestTestReminder:
    async def test_sends_one_example(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        await subscribe(push_client, owner)

        response = await push_client.post(
            "/push/test", json={"endpoint": ENDPOINT}, headers=owner
        )

        assert response.status_code == 202
        assert sender.titles == ["Reminders are on"]

    async def test_a_gone_phone_is_forgotten(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        await subscribe(push_client, owner)
        sender.result = PushResult.GONE

        response = await push_client.post(
            "/push/test", json={"endpoint": ENDPOINT}, headers=owner
        )

        lookup = await push_client.post(
            "/push/subscriptions/lookup", json={"endpoint": ENDPOINT}, headers=owner
        )
        assert response.status_code == 404
        assert lookup.status_code == 404

    async def test_a_refused_push_is_502(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        await subscribe(push_client, owner)
        sender.result = PushResult.FAILED

        response = await push_client.post(
            "/push/test", json={"endpoint": ENDPOINT}, headers=owner
        )

        assert response.status_code == 502

    async def test_unavailable_without_vapid_keys(
        self, api_client: AsyncClient, auth_headers: Headers
    ) -> None:
        response = await api_client.post(
            "/push/test", json={"endpoint": ENDPOINT}, headers=auth_headers
        )

        assert response.status_code == 503


class TestSendDueAccess:
    async def test_does_not_exist_without_a_cron_secret(
        self, api_client: AsyncClient
    ) -> None:
        response = await api_client.post("/push/send-due", headers=CRON)

        assert response.status_code == 404

    @pytest.mark.parametrize(
        "headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "x"}]
    )
    async def test_refuses_a_wrong_secret(
        self, push_client: AsyncClient, headers: Headers
    ) -> None:
        response = await push_client.post("/push/send-due", headers=headers)

        assert response.status_code == 401


class TestMorning:
    async def test_names_the_first_open_task_and_its_next_step(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        first = await new_task(push_client, owner, title="Plan grocery")
        second = await new_task(push_client, owner, title="Call the bank")
        await push_client.put(
            f"/plans/{TODAY}",
            json={"task_ids": [first["id"], second["id"]]},
            headers=owner,
        )
        await subscribe(push_client, owner, **NOON_ONLY)

        report = await send_due(push_client)

        assert report == {"sent": 1, "failed": 0, "removed": 0}
        message = sender.sent[0][1]
        assert message.title == "Your three for today"
        assert message.body == "Start with: List the meals. Then 1 more task."
        assert message.url == "/"

    async def test_nudges_to_pick_three_when_suggestions_wait(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **NOON_ONLY)

        await send_due(push_client)

        assert sender.sent[0][1].body == "Pick today's three. 1 suggestion is waiting."

    async def test_quiet_when_there_is_nothing_to_do(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        await subscribe(push_client, owner, **NOON_ONLY)

        report = await send_due(push_client)

        assert report["sent"] == 0

    async def test_quiet_once_all_three_are_done(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        task = await new_task(push_client, owner)
        await push_client.put(
            f"/plans/{TODAY}", json={"task_ids": [task["id"]]}, headers=owner
        )
        await push_client.patch(
            f"/tasks/{task['id']}", json={"status": "done"}, headers=owner
        )
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **NOON_ONLY)

        await send_due(push_client)

        assert sender.sent == []

    async def test_sent_once_a_day(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **NOON_ONLY)

        await send_due(push_client)
        await send_due(push_client)

        assert len(sender.sent) == 1

    @pytest.mark.parametrize(("hour", "sent"), [(10, 1), (9, 0), (13, 0)])
    async def test_catches_up_a_missed_run_for_a_few_hours(
        self,
        push_client: AsyncClient,
        owner: Headers,
        sender: FakeSender,
        hour: int,
        sent: int,
    ) -> None:
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **(NOON_ONLY | {"morning_hour": hour}))

        await send_due(push_client)

        assert len(sender.sent) == sent

    async def test_follows_the_owners_time_zone(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        # 12:00 UTC is 17:30 in Kolkata.
        await push_client.patch(
            "/users/me", json={"timezone": "Asia/Kolkata"}, headers=owner
        )
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **(NOON_ONLY | {"morning_hour": 17}))

        await send_due(push_client)

        assert len(sender.sent) == 1

    async def test_brings_new_bell_alerts_along(
        self,
        push_client: AsyncClient,
        owner: Headers,
        sender: FakeSender,
        db_session: AsyncSession,
    ) -> None:
        await new_task(push_client, owner, due_date="2026-11-23")
        await subscribe(push_client, owner, **(NOON_ONLY | {"alerts_enabled": True}))
        # Saved an hour before the job runs, as it would be for real.
        await db_session.execute(
            update(PushSubscription).values(alerts_sent_until=FIXED_NOW - HOUR)
        )

        await send_due(push_client)

        alerts = [m for _, m in sender.sent if m.tag.startswith("alert-")]
        assert len(alerts) == 1
        assert alerts[0].url == "/#tasks"


class TestEvening:
    async def test_lists_routines_still_open(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        for title in ("Water the plants", "Stretch"):
            await push_client.post(
                "/routines",
                json={
                    "title": title,
                    "frequency": "daily",
                    "start_date": TODAY,
                    "end_date": "2026-12-31",
                },
                headers=owner,
            )
        await subscribe(
            push_client,
            owner,
            morning_enabled=False,
            evening_hour=12,
            alerts_enabled=False,
        )

        await send_due(push_client)

        message = sender.sent[0][1]
        assert message.title == "2 routines still open today"
        assert message.body == "Stretch, and 1 more. Keep your streak going."

    async def test_quiet_when_every_routine_is_ticked(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        routine = (
            await push_client.post(
                "/routines",
                json={
                    "title": "Stretch",
                    "frequency": "daily",
                    "start_date": TODAY,
                    "end_date": "2026-12-31",
                },
                headers=owner,
            )
        ).json()
        await push_client.put(
            f"/routines/{routine['id']}/completions/{TODAY}", headers=owner
        )
        await subscribe(
            push_client,
            owner,
            morning_enabled=False,
            evening_hour=12,
            alerts_enabled=False,
        )

        await send_due(push_client)

        assert sender.sent == []


class TestSendDueHousekeeping:
    async def test_forgets_phones_that_are_gone(
        self,
        push_client: AsyncClient,
        owner: Headers,
        sender: FakeSender,
        db_session: AsyncSession,
    ) -> None:
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **NOON_ONLY)
        sender.result = PushResult.GONE

        report = await send_due(push_client)

        count = await db_session.scalar(
            select(func.count()).select_from(PushSubscription)
        )
        assert report["removed"] == 1
        assert count == 0

    async def test_counts_refused_pushes(
        self, push_client: AsyncClient, owner: Headers, sender: FakeSender
    ) -> None:
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **NOON_ONLY)
        sender.result = PushResult.FAILED

        report = await send_due(push_client)

        assert report == {"sent": 0, "failed": 1, "removed": 0}

    async def test_skips_deactivated_accounts(
        self,
        push_client: AsyncClient,
        owner: Headers,
        sender: FakeSender,
        db_session: AsyncSession,
    ) -> None:
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **NOON_ONLY)
        await db_session.execute(update(User).values(is_active=False))

        await send_due(push_client)

        assert sender.sent == []

    async def test_unavailable_without_vapid_keys(
        self, push_client: AsyncClient, push_app: FastAPI
    ) -> None:
        push_app.state.push_sender = None

        response = await push_client.post("/push/send-due", headers=CRON)

        assert response.status_code == 503


def test_a_reminder_already_sent_today_is_not_due() -> None:
    assert not is_due(12, FIXED_NOW.date(), FIXED_NOW)


class TestStoppedReminders:
    async def stopped_notes(self, client: AsyncClient, headers: Headers) -> list[Any]:
        listed = (await client.get("/notifications", headers=headers)).json()
        return [n for n in listed if n["kind"] == "reminders_stopped"]

    async def failing_for(self, db_session: AsyncSession, days: int) -> None:
        await db_session.execute(
            update(PushSubscription).values(
                failing_since=FIXED_NOW - timedelta(days=days)
            )
        )

    async def test_the_bell_says_so_after_five_days_of_failures(
        self,
        push_client: AsyncClient,
        owner: Headers,
        sender: FakeSender,
        db_session: AsyncSession,
    ) -> None:
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **NOON_ONLY)
        await self.failing_for(db_session, 5)
        sender.result = PushResult.FAILED

        await send_due(push_client)

        notes = await self.stopped_notes(push_client, owner)
        assert [n["title"] for n in notes] == [
            "Reminders stopped on one of your phones"
        ]

    async def test_says_so_once_per_failing_spell(
        self,
        push_client: AsyncClient,
        owner: Headers,
        sender: FakeSender,
        db_session: AsyncSession,
    ) -> None:
        await subscribe(push_client, owner, **NOON_ONLY)
        await self.failing_for(db_session, 6)

        await send_due(push_client)
        await send_due(push_client)

        assert len(await self.stopped_notes(push_client, owner)) == 1

    async def test_quiet_before_five_days(
        self,
        push_client: AsyncClient,
        owner: Headers,
        sender: FakeSender,
        db_session: AsyncSession,
    ) -> None:
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **NOON_ONLY)
        await self.failing_for(db_session, 4)
        sender.result = PushResult.FAILED

        await send_due(push_client)

        assert await self.stopped_notes(push_client, owner) == []

    async def test_a_push_that_gets_through_ends_the_spell(
        self,
        push_client: AsyncClient,
        owner: Headers,
        db_session: AsyncSession,
    ) -> None:
        await new_task(push_client, owner, due_date=TODAY)
        await subscribe(push_client, owner, **NOON_ONLY)
        await self.failing_for(db_session, 6)

        await send_due(push_client)

        subscription = await db_session.scalar(select(PushSubscription))
        assert subscription is not None
        assert subscription.failing_since is None
        assert subscription.last_sent_at == FIXED_NOW
        assert await self.stopped_notes(push_client, owner) == []

    async def test_the_first_failure_starts_the_spell(
        self,
        push_client: AsyncClient,
        owner: Headers,
        sender: FakeSender,
        db_session: AsyncSession,
    ) -> None:
        await subscribe(push_client, owner)
        sender.result = PushResult.FAILED

        await push_client.post("/push/test", json={"endpoint": ENDPOINT}, headers=owner)

        subscription = await db_session.scalar(select(PushSubscription))
        assert subscription is not None
        assert subscription.failing_since == FIXED_NOW
