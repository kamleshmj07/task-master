"""Unit tests for the Web Push sender, its endpoint allowlist and the keys."""

import base64
from typing import Any

import pytest
from pydantic import SecretStr
from pywebpush import WebPushException  # pyright: ignore[reportMissingTypeStubs]

from task_master import push
from task_master.config import Settings
from task_master.models import PushSubscription
from task_master.push import (
    PushMessage,
    PushResult,
    WebPushSender,
    create_push_sender,
    generate_vapid_keys,
    is_allowed_endpoint,
)

pytestmark = pytest.mark.anyio

MESSAGE = PushMessage(title="Your three for today", body="Start with: Write.")


def settings(**fields: Any) -> Settings:
    return Settings(
        environment="test",
        database_url=SecretStr("postgresql+asyncpg://unused@localhost/unused"),
        auth_secret=SecretStr("test-auth-secret"),
        **fields,
    )


def subscription() -> PushSubscription:
    return PushSubscription(
        endpoint="https://fcm.googleapis.com/fcm/send/abc", p256dh="key", auth="auth"
    )


class _Response:
    def __init__(self, status: int) -> None:
        self.status = status


class TestAllowedEndpoint:
    @pytest.mark.parametrize(
        "endpoint",
        [
            "https://fcm.googleapis.com/fcm/send/abc",
            "https://updates.push.services.mozilla.com/wpush/v2/abc",
            "https://web.push.apple.com/QGx",
            "https://api.push.apple.com/3/device/abc",
            "https://wns2-par02p.notify.windows.com/w/?token=abc",
            "https://FCM.googleapis.com:443/fcm/send/abc",
        ],
    )
    def test_accepts_the_browser_push_services(self, endpoint: str) -> None:
        assert is_allowed_endpoint(endpoint)

    @pytest.mark.parametrize(
        "endpoint",
        [
            "http://fcm.googleapis.com/fcm/send/abc",
            "https://fcm.googleapis.com:8443/fcm/send/abc",
            "https://user:pw@fcm.googleapis.com/fcm/send/abc",
            "https://evil.example/fcm.googleapis.com",
            "https://fcm.googleapis.com.evil.example/abc",
            "https://notpush.apple.com/abc",
            "https://169.254.169.254/latest/meta-data",
            "https://localhost/abc",
            "https://[::1/abc",
            "not a url",
        ],
    )
    def test_refuses_anything_else(self, endpoint: str) -> None:
        assert not is_allowed_endpoint(endpoint)


class TestWebPushSender:
    async def test_signs_and_sends_the_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[dict[str, Any]] = []

        async def fake_webpush(info: dict[str, Any], **kwargs: Any) -> _Response:
            calls.append({"info": info, **kwargs})
            return _Response(201)

        monkeypatch.setattr(push, "webpush_async", fake_webpush)
        sender = WebPushSender("private-key", "https://app.example")

        result = await sender.send(subscription(), MESSAGE)

        assert result is PushResult.SENT
        assert calls[0]["info"]["keys"] == {"p256dh": "key", "auth": "auth"}
        assert calls[0]["vapid_claims"] == {"sub": "https://app.example"}
        assert '"title": "Your three for today"' in calls[0]["data"]

    @pytest.mark.parametrize(
        ("status", "expected"),
        [(410, PushResult.GONE), (404, PushResult.GONE), (500, PushResult.FAILED)],
    )
    async def test_reports_what_the_push_service_answered(
        self, monkeypatch: pytest.MonkeyPatch, status: int, expected: PushResult
    ) -> None:
        async def fake_webpush(*_: Any, **__: Any) -> _Response:
            raise WebPushException("Push failed", response=_Response(status))

        monkeypatch.setattr(push, "webpush_async", fake_webpush)

        result = await WebPushSender("key", "https://app.example").send(
            subscription(), MESSAGE
        )

        assert result is expected

    async def test_a_network_error_is_a_failed_push(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def fake_webpush(*_: Any, **__: Any) -> _Response:
            raise OSError("connection refused")

        monkeypatch.setattr(push, "webpush_async", fake_webpush)

        result = await WebPushSender("key", "https://app.example").send(
            subscription(), MESSAGE
        )

        assert result is PushResult.FAILED


class TestCreatePushSender:
    def test_none_without_vapid_keys(self) -> None:
        assert create_push_sender(settings()) is None

    def test_none_with_only_one_key(self) -> None:
        assert create_push_sender(settings(vapid_public_key="public")) is None

    def test_a_sender_with_both_keys(self) -> None:
        configured = settings(
            vapid_public_key="public", vapid_private_key=SecretStr("private")
        )

        assert isinstance(create_push_sender(configured), WebPushSender)


def test_generates_a_p256_key_pair_in_browser_format() -> None:
    public, private = generate_vapid_keys()

    raw_public = base64.urlsafe_b64decode(public + "=" * (-len(public) % 4))
    raw_private = base64.urlsafe_b64decode(private + "=" * (-len(private) % 4))
    assert len(raw_public) == 65
    assert raw_public[0] == 4  # uncompressed point
    assert len(raw_private) == 32
