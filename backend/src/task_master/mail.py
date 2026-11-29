"""Sending emails, behind one small interface so the provider can change.

Only a console sender exists so far: it writes each email to the log, for
development. Production refuses it (`config.py`), because a log holding
working reset links or codes would let anyone who reads it take accounts
over; there, password reset stays off until a real provider is added here.
"""

import logging
from dataclasses import dataclass
from typing import Protocol

from task_master.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailMessage:
    """A plain-text email to one recipient."""

    to: str
    subject: str
    text: str


class EmailSender(Protocol):
    """Something that delivers emails."""

    async def send(self, message: EmailMessage) -> None:
        """Deliver `message`."""
        ...


class ConsoleEmailSender:
    """Development only: write the whole email to the log instead of sending.

    The one place emails and secrets reach a log, which is why production
    refuses this sender.
    """

    async def send(self, message: EmailMessage) -> None:
        """Log the email, recipient and body included."""
        logger.info(
            "Email (not sent; development)\nTo: %s\nSubject: %s\n\n%s",
            message.to,
            message.subject,
            message.text,
            extra={"event": "email_printed"},
        )


def create_email_sender(settings: Settings) -> EmailSender | None:
    """The configured sender, or None when emails are off."""
    if settings.email_backend == "console":
        return ConsoleEmailSender()
    return None
