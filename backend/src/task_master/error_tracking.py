"""Error tracking with Sentry: unhandled API errors reach a dashboard.

Off unless `TASK_MASTER_SENTRY_DSN` is set. Nothing personal is sent: no
user, no IP address, no headers, cookies, query strings or request bodies,
no local variables, and email addresses are blanked from error messages
(a database error can quote the values it refused). Performance tracing is
off, so only errors are sent, which keeps within Sentry's free plan.
"""

import re
from typing import Any

import sentry_sdk
from sentry_sdk.types import Event, Hint

from task_master.config import Settings

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
REDACTED = "[redacted]"
# Request details kept: what was called, never who called or what was sent.
KEPT_REQUEST_KEYS = frozenset({"method", "url"})


def configure_error_tracking(settings: Settings) -> bool:
    """Start Sentry when a DSN is configured; return whether it started."""
    if settings.sentry_dsn is None:
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn.get_secret_value(),
        environment=settings.environment,
        release=settings.release,
        send_default_pii=False,
        include_local_variables=False,
        max_request_body_size="never",
        traces_sample_rate=0,
        before_send=scrub_event,
        before_breadcrumb=scrub_breadcrumb,
    )
    return True


def redact(text: str) -> str:
    """`text` with every email address blanked."""
    return EMAIL.sub(REDACTED, text)


def scrub_event(event: Event, _: Hint) -> Event:
    """Strip anything that could identify a person from an error report."""
    event.pop("user", None)
    event.pop("server_name", None)
    request: dict[str, Any] = dict(event.get("request") or {})
    if request:
        kept = {key: request[key] for key in KEPT_REQUEST_KEYS if key in request}
        # The address without its query string (reset tokens, filters).
        if isinstance(kept.get("url"), str):
            kept["url"] = kept["url"].split("?", 1)[0]
        event["request"] = kept
    for exception in (event.get("exception") or {}).get("values") or []:
        if isinstance(exception.get("value"), str):
            exception["value"] = redact(exception["value"])
    logentry: dict[str, Any] = dict(event.get("logentry") or {})
    for key in ("message", "formatted"):
        value = logentry.get(key)
        if isinstance(value, str):
            logentry[key] = redact(value)
    if logentry:
        event["logentry"] = logentry
    return event


def scrub_breadcrumb(crumb: dict[str, Any], _: Hint) -> dict[str, Any] | None:
    """Keep log breadcrumbs only, with emails blanked; drop the rest."""
    if crumb.get("category") in {"httplib", "subprocess"}:
        return None
    if isinstance(crumb.get("message"), str):
        crumb["message"] = redact(crumb["message"])
    crumb.pop("data", None)
    return crumb
