"""Sending reminders to phones and browsers (Web Push), behind one interface.

A browser that allows notifications hands the web app a subscription: a push
service address (`endpoint`) and two keys that encrypt what we send. We sign
each request with our VAPID key pair so the push service knows it is us.

The endpoint comes from the client, and the server sends requests to it, so
only the big browser push services are accepted (`is_allowed_endpoint`):
anything else could point the server at an internal address.

Run `uv run python -m task_master.push keys` to make a VAPID key pair.
"""

import base64
import json
import logging
import sys
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pywebpush import (  # pyright: ignore[reportMissingTypeStubs]
    WebPushException,
    webpush_async,
)

from task_master.config import Settings
from task_master.models import PushSubscription

logger = logging.getLogger(__name__)

# Push services of Chrome and Android, Firefox, Safari and iOS, and Edge.
ALLOWED_PUSH_HOSTS = frozenset(
    {"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"}
)
ALLOWED_PUSH_HOST_SUFFIXES = (".push.apple.com", ".notify.windows.com")
# A reminder not delivered within this long is no longer worth showing.
PUSH_TTL_SECONDS = 4 * 60 * 60
PUSH_TIMEOUT_SECONDS = 10
# The push service answers these once a subscription is gone for good.
GONE_STATUSES = frozenset({404, 410})


def is_allowed_endpoint(endpoint: str) -> bool:
    """Whether `endpoint` is an HTTPS address of a known push service."""
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and port in (None, 443)
        and parts.username is None
        and parts.password is None
        and (host in ALLOWED_PUSH_HOSTS or host.endswith(ALLOWED_PUSH_HOST_SUFFIXES))
    )


@dataclass(frozen=True)
class PushMessage:
    """One notification: what it says, and the page it opens when tapped."""

    title: str
    body: str
    url: str = "/"
    # Notifications with the same tag replace each other on the device.
    tag: str = "task-master"


class PushResult(StrEnum):
    """What happened to one push."""

    SENT = "sent"
    # The device unsubscribed or reinstalled: drop the subscription.
    GONE = "gone"
    FAILED = "failed"


class PushSender(Protocol):
    """Something that delivers a push message to one subscription."""

    async def send(
        self, subscription: PushSubscription, message: PushMessage
    ) -> PushResult:
        """Deliver `message` to `subscription`."""
        ...


class WebPushSender:
    """Sends through the browser's push service, signed with our VAPID key."""

    def __init__(self, private_key: str, subject: str) -> None:
        self._private_key = private_key
        self._claims: dict[str, str | int] = {"sub": subject}

    async def send(
        self, subscription: PushSubscription, message: PushMessage
    ) -> PushResult:
        """Encrypt and deliver `message`; never raises for a failed push."""
        info: dict[str, str | bytes | dict[str, str | bytes]] = {
            "endpoint": subscription.endpoint,
            "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
        }
        payload = json.dumps(
            {
                "title": message.title,
                "body": message.body,
                "url": message.url,
                "tag": message.tag,
            }
        )
        try:
            await webpush_async(
                info,
                data=payload,
                vapid_private_key=self._private_key,
                # Copied: pywebpush adds an expiry to the claims it is given.
                vapid_claims=dict(self._claims),
                ttl=PUSH_TTL_SECONDS,
                timeout=PUSH_TIMEOUT_SECONDS,
            )
        except WebPushException as error:
            if error.status_code in GONE_STATUSES:
                return PushResult.GONE
            logger.warning(
                "Push failed",
                extra={"event": "push_failed", "status": error.status_code},
            )
            return PushResult.FAILED
        except OSError, TimeoutError, ValueError:
            logger.warning("Push failed", extra={"event": "push_failed"})
            return PushResult.FAILED
        return PushResult.SENT


def create_push_sender(settings: Settings) -> PushSender | None:
    """The configured sender, or None when reminders are off (no VAPID keys)."""
    if not settings.push_enabled or settings.vapid_private_key is None:
        return None
    # The push services need a contact: the app's address will do.
    return WebPushSender(
        settings.vapid_private_key.get_secret_value(), settings.app_url
    )


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def generate_vapid_keys() -> tuple[str, str]:
    """A new VAPID key pair as (public, private), base64url without padding.

    The public key is the uncompressed P-256 point browsers expect as
    `applicationServerKey`; the private key is its raw 32-byte scalar.
    """
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(
        Encoding.X962, PublicFormat.UncompressedPoint
    )
    private = key.private_numbers().private_value.to_bytes(32, "big")
    return _b64url(public), _b64url(private)


if __name__ == "__main__":  # pragma: no cover - a one-off helper for setup
    if sys.argv[1:] != ["keys"]:
        sys.exit("Usage: python -m task_master.push keys")
    public_key, private_key = generate_vapid_keys()
    print(f"TASK_MASTER_VAPID_PUBLIC_KEY={public_key}")
    print(f"TASK_MASTER_VAPID_PRIVATE_KEY={private_key}")
