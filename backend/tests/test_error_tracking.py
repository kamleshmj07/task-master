"""Unit tests for error tracking: off without a DSN, and nothing personal sent."""

from typing import Any, cast

import pytest
from pydantic import SecretStr
from sentry_sdk.types import Event

from task_master import error_tracking
from task_master.config import Settings
from task_master.error_tracking import (
    configure_error_tracking,
    redact,
    scrub_breadcrumb,
    scrub_event,
)


def settings(**fields: Any) -> Settings:
    return Settings(
        environment="test",
        database_url=SecretStr("postgresql+asyncpg://unused@localhost/unused"),
        auth_secret=SecretStr("test-auth-secret"),
        **fields,
    )


def event(**fields: object) -> Event:
    return cast(Event, fields)


class TestConfigure:
    def test_off_without_a_dsn(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[dict[str, Any]] = []
        monkeypatch.setattr(error_tracking.sentry_sdk, "init", calls.append)

        assert configure_error_tracking(settings()) is False
        assert calls == []

    def test_starts_without_personal_data(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[dict[str, Any]] = []

        def fake_init(**kwargs: Any) -> None:
            calls.append(kwargs)

        monkeypatch.setattr(error_tracking.sentry_sdk, "init", fake_init)
        configured = settings(
            sentry_dsn=SecretStr("https://key@o1.ingest.sentry.io/1"),
            TASK_MASTER_RELEASE="abc123",
        )

        assert configure_error_tracking(configured) is True
        options = calls[0]
        assert options["dsn"] == "https://key@o1.ingest.sentry.io/1"
        assert options["release"] == "abc123"
        assert options["environment"] == "test"
        assert options["send_default_pii"] is False
        assert options["include_local_variables"] is False
        assert options["max_request_body_size"] == "never"
        assert options["traces_sample_rate"] == 0

    def test_reads_the_release_from_vercel(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "def456")

        assert settings().release == "def456"


class TestScrubEvent:
    def test_drops_the_user_and_the_server_name(self) -> None:
        scrubbed = scrub_event(
            event(user={"ip_address": "1.2.3.4"}, server_name="host-1"), {}
        )

        assert "user" not in scrubbed
        assert "server_name" not in scrubbed

    def test_keeps_only_the_method_and_the_address_without_its_query(self) -> None:
        scrubbed = scrub_event(
            event(
                request={
                    "method": "POST",
                    "url": "https://app.example/api/tasks?token=secret",
                    "headers": {"Authorization": "Bearer secret"},
                    "cookies": {"refresh": "secret"},
                    "query_string": "token=secret",
                    "data": {"password": "secret"},
                    "env": {"REMOTE_ADDR": "1.2.3.4"},
                }
            ),
            {},
        )

        assert scrubbed.get("request") == {
            "method": "POST",
            "url": "https://app.example/api/tasks",
        }

    def test_blanks_emails_in_error_messages(self) -> None:
        scrubbed = scrub_event(
            event(
                exception={
                    "values": [
                        {"value": "duplicate key (email)=(ada@example.com) exists"}
                    ]
                },
                logentry={"message": "Login for bob.smith+x@mail.co.uk failed"},
            ),
            {},
        )

        exception = scrubbed.get("exception") or {}
        values = exception.get("values") or []
        assert values[0].get("value") == "duplicate key (email)=([redacted]) exists"
        assert (scrubbed.get("logentry") or {}).get("message") == (
            "Login for [redacted] failed"
        )

    def test_leaves_an_event_without_request_alone(self) -> None:
        scrubbed = scrub_event(event(level="error"), {})

        assert scrubbed == {"level": "error"}


class TestScrubBreadcrumb:
    def test_drops_outgoing_requests(self) -> None:
        assert scrub_breadcrumb({"category": "httplib", "data": {}}, {}) is None

    def test_keeps_log_lines_without_data_or_emails(self) -> None:
        crumb = scrub_breadcrumb(
            {"category": "task_master", "message": "Sent to a@b.io", "data": {"x": 1}},
            {},
        )

        assert crumb == {"category": "task_master", "message": "Sent to [redacted]"}


def test_redact_leaves_text_without_emails_alone() -> None:
    assert redact("Push failed with 500") == "Push failed with 500"
