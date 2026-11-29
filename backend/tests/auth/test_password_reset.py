"""Password reset by email: the request, the code, the link and the new password."""

import re
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from task_master.config import Settings
from task_master.mail import ConsoleEmailSender, EmailMessage
from task_master.main import create_app
from task_master.models import PasswordReset, User, utc_now
from tests.auth.test_routes import EMAIL, PASSWORD
from tests.conftest import FIXED_NOW

pytestmark = [pytest.mark.anyio, pytest.mark.db]

NEW_PASSWORD = "lighthouse-orbit-maple"


@pytest.fixture
def settings() -> Settings:
    """Test settings with room for many auth calls in one test."""
    return Settings(
        environment="test",
        cors_origins=["http://test.local"],
        database_url=SecretStr("postgresql+asyncpg://unused@localhost/unused"),
        auth_secret=SecretStr("test-auth-secret"),
        auth_rate_limit="100/minute",
        app_url="https://app.test",
    )


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[EmailMessage]:
    """Emails the console sender would have written to the log."""
    sent: list[EmailMessage] = []

    async def capture(_: ConsoleEmailSender, message: EmailMessage) -> None:
        sent.append(message)

    monkeypatch.setattr(ConsoleEmailSender, "send", capture)
    return sent


async def register(client: AsyncClient) -> None:
    await client.post("/auth/register", json={"email": EMAIL, "password": PASSWORD})


async def ask(client: AsyncClient, email: str = EMAIL) -> Response:
    return await client.post("/auth/password-reset/request", json={"email": email})


def code_of(message: EmailMessage) -> str:
    match = re.search(r"\b(\d{3}) (\d{3})\b", message.text)
    assert match
    return match.group(1) + match.group(2)


def link_token_of(message: EmailMessage) -> str:
    match = re.search(r"https://app\.test/#reset=(\S+)", message.text)
    assert match
    return match.group(1)


async def send_code(client: AsyncClient, code: str, email: str = EMAIL) -> Response:
    return await client.post(
        "/auth/password-reset/code", json={"email": email, "code": code}
    )


async def confirm(
    client: AsyncClient, token: str, password: str = NEW_PASSWORD
) -> Response:
    return await client.post(
        "/auth/password-reset/confirm", json={"token": token, "password": password}
    )


async def login(client: AsyncClient, password: str) -> Response:
    form = {"username": EMAIL, "password": password}
    return await client.post("/auth/mobile/login", data=form)


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


class TestRequest:
    async def test_is_offered_outside_production(self, api_client: AsyncClient) -> None:
        response = await api_client.get("/auth/password-reset")

        assert response.json() == {"available": True}

    async def test_emails_a_code_and_a_link(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)

        response = await ask(api_client)

        assert (response.status_code, len(outbox), outbox[0].to) == (202, 1, EMAIL)
        assert code_of(outbox[0]) and link_token_of(outbox[0])

    async def test_unknown_email_gets_the_same_answer_and_no_email(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        response = await ask(api_client, "nobody@example.com")

        assert (response.status_code, outbox) == (202, [])

    async def test_matches_the_email_ignoring_case(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)

        await ask(api_client, " ADA@Example.com ")

        assert len(outbox) == 1

    async def test_stores_only_hashes(
        self,
        api_client: AsyncClient,
        outbox: list[EmailMessage],
        db_session: AsyncSession,
    ) -> None:
        await register(api_client)
        await ask(api_client)

        reset = await db_session.scalar(select(PasswordReset))

        assert reset is not None
        secrets = {code_of(outbox[0]), link_token_of(outbox[0])}
        assert not secrets & {reset.code_hash, reset.token_hash}

    async def test_a_new_request_replaces_the_old_one(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)
        await ask(api_client)
        await ask(api_client)

        response = await confirm(api_client, link_token_of(outbox[0]))

        assert response.json()["detail"] == "RESET_INVALID"


class TestCode:
    async def test_right_code_gives_a_token_that_sets_the_password(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)
        await ask(api_client)
        token = (await send_code(api_client, code_of(outbox[0]))).json()["token"]

        await confirm(api_client, token)

        statuses = [
            (await login(api_client, password)).status_code
            for password in (NEW_PASSWORD, PASSWORD)
        ]
        assert statuses == [200, 400]

    async def test_wrong_code_says_so(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)
        await ask(api_client)

        response = await send_code(api_client, wrong(code_of(outbox[0])))

        assert (response.status_code, response.json()["detail"]) == (
            400,
            "RESET_CODE_WRONG",
        )

    async def test_unknown_email_looks_like_a_wrong_code(
        self, api_client: AsyncClient
    ) -> None:
        response = await send_code(api_client, "123456", "nobody@example.com")

        assert response.json()["detail"] == "RESET_CODE_WRONG"

    async def test_five_wrong_codes_end_the_reset(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)
        await ask(api_client)
        code = code_of(outbox[0])
        for _ in range(5):
            await send_code(api_client, wrong(code))

        response = await send_code(api_client, code)

        assert response.json()["detail"] == "RESET_INVALID"

    async def test_using_the_code_retires_the_link(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)
        await ask(api_client)
        await send_code(api_client, code_of(outbox[0]))

        response = await confirm(api_client, link_token_of(outbox[0]))

        assert response.json()["detail"] == "RESET_INVALID"

    async def test_rejects_codes_that_are_not_six_digits(
        self, api_client: AsyncClient
    ) -> None:
        response = await send_code(api_client, "12ab56")

        assert response.status_code == 422


class TestLink:
    async def test_check_accepts_a_live_link(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)
        await ask(api_client)

        response = await api_client.post(
            "/auth/password-reset/check", json={"token": link_token_of(outbox[0])}
        )

        assert response.status_code == 204

    async def test_check_refuses_a_made_up_token(self, api_client: AsyncClient) -> None:
        response = await api_client.post(
            "/auth/password-reset/check", json={"token": "made-up"}
        )

        assert response.json()["detail"] == "RESET_INVALID"

    async def test_link_works_only_once(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)
        await ask(api_client)
        token = link_token_of(outbox[0])
        await confirm(api_client, token)

        response = await confirm(api_client, token, "another-long-passphrase")

        assert response.json()["detail"] == "RESET_INVALID"

    async def test_expired_link_is_refused(
        self,
        api_client: AsyncClient,
        outbox: list[EmailMessage],
        db_session: AsyncSession,
    ) -> None:
        await register(api_client)
        await ask(api_client)
        await db_session.execute(update(PasswordReset).values(expires_at=FIXED_NOW))

        response = await confirm(api_client, link_token_of(outbox[0]))

        assert response.json()["detail"] == "RESET_INVALID"

    async def test_lasts_thirty_minutes(
        self,
        api_client: AsyncClient,
        outbox: list[EmailMessage],
        db_session: AsyncSession,
    ) -> None:
        await register(api_client)
        await ask(api_client)

        reset = await db_session.scalar(select(PasswordReset))

        assert reset is not None
        assert reset.expires_at == FIXED_NOW + timedelta(minutes=30)


class TestConfirm:
    async def test_weak_password_is_refused_and_the_reset_kept(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)
        await ask(api_client)
        token = link_token_of(outbox[0])

        weak = await confirm(api_client, token, "short")
        strong = await confirm(api_client, token)

        assert (weak.json()["detail"]["code"], strong.status_code) == (
            "RESET_PASSWORD_INVALID",
            204,
        )

    async def test_signs_out_every_session(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)
        access = (await login(api_client, PASSWORD)).json()["access_token"]
        await ask(api_client)

        await confirm(api_client, link_token_of(outbox[0]))

        me = await api_client.get(
            "/users/me", headers={"Authorization": f"Bearer {access}"}
        )
        assert me.status_code == 401

    async def test_lifts_the_password_check_pause(
        self,
        api_client: AsyncClient,
        outbox: list[EmailMessage],
        db_session: AsyncSession,
    ) -> None:
        await register(api_client)
        await db_session.execute(
            update(User).values(
                password_check_locked_until=utc_now() + timedelta(hours=24)
            )
        )
        await ask(api_client)

        await confirm(api_client, link_token_of(outbox[0]))

        user = await db_session.scalar(select(User))
        assert user is not None
        assert user.password_check_locked_until is None


@pytest.fixture
async def production_client(settings: Settings) -> AsyncIterator[AsyncClient]:
    """A client for an app with emails off, as production is until a provider."""
    app = create_app(settings.model_copy(update={"email_backend": "none"}))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="https://test") as client:
        yield client


class TestWithoutEmails:
    @pytest.mark.parametrize("path", ["request", "code", "check", "confirm"])
    async def test_reset_routes_are_unavailable(
        self, production_client: AsyncClient, path: str
    ) -> None:
        body = {"email": EMAIL, "code": "123456", "token": "t", "password": "p"}

        response = await production_client.post(
            f"/auth/password-reset/{path}", json=body
        )

        assert response.status_code == 404

    async def test_is_not_offered(self, production_client: AsyncClient) -> None:
        response = await production_client.get("/auth/password-reset")

        assert response.json() == {"available": False}


class TestDailyBudget:
    """Asking again must not buy endless guesses or flood the inbox."""

    async def test_sends_at_most_five_emails_a_day(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)

        statuses = [(await ask(api_client)).status_code for _ in range(7)]

        assert (statuses, len(outbox)) == ([202] * 7, 5)

    async def test_email_budget_refills_after_a_day(
        self,
        api_client: AsyncClient,
        outbox: list[EmailMessage],
        db_session: AsyncSession,
    ) -> None:
        await register(api_client)
        for _ in range(5):
            await ask(api_client)
        await db_session.execute(
            update(PasswordReset).values(
                window_started_at=FIXED_NOW - timedelta(hours=24)
            )
        )

        await ask(api_client)

        assert len(outbox) == 6

    async def test_wrong_codes_count_across_new_emails(
        self, api_client: AsyncClient, outbox: list[EmailMessage]
    ) -> None:
        await register(api_client)
        for _ in range(2):
            await ask(api_client)
            for _ in range(4):
                await send_code(api_client, wrong(code_of(outbox[-1])))
        await ask(api_client)
        for _ in range(2):
            await send_code(api_client, wrong(code_of(outbox[-1])))
        await ask(api_client)

        response = await send_code(api_client, code_of(outbox[-1]))

        assert response.json()["detail"] == "RESET_INVALID"

    async def test_a_finished_reset_clears_the_day(
        self,
        api_client: AsyncClient,
        outbox: list[EmailMessage],
        db_session: AsyncSession,
    ) -> None:
        await register(api_client)
        await ask(api_client)

        await confirm(api_client, link_token_of(outbox[0]))

        assert await db_session.scalar(select(PasswordReset)) is None
