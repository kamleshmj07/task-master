"""Password reset by email: a link and a 6-digit code, both single-use.

Asking for a reset replaces any earlier one and emails a link (carrying a
long random token) and a code. A right code is swapped for a fresh token, so
both ways end at the same step: choosing a new password with a token. The
reset ends once used, and after `MAX_WRONG_CODES` wrong codes.

Asking again must not buy endless guesses, so each account also has a daily
budget, counted over `WINDOW` from its first email: at most
`MAX_EMAILS_PER_WINDOW` reset emails (which also stops anyone flooding the
owner's inbox) and `MAX_WRONG_CODES_PER_WINDOW` wrong codes. That keeps the
chance of guessing a code at 10 in a million a day per account.

Only keyed hashes (HMAC with the auth secret) are stored, so neither the
token nor the code can be read back, or guessed offline, from the database.
The account's one row is locked while it changes, so parallel requests are
counted one by one.
"""

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from task_master.models import PasswordReset

CODE_DIGITS = 6
MAX_WRONG_CODES = 5
WINDOW = timedelta(hours=24)
MAX_EMAILS_PER_WINDOW = 5
MAX_WRONG_CODES_PER_WINDOW = 10


class ResetInvalidError(Exception):
    """The reset expired, was used, or had too many wrong codes."""


class WrongCodeError(Exception):
    """The code was wrong; the reset still works."""


class TooManyResetsError(Exception):
    """The account had its reset emails for today; none is sent."""


def _digest(secret: str, purpose: str, value: str) -> str:
    message = f"{purpose}:{value}".encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def _new_token(secret: str) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, _digest(secret, "token", token)


async def _locked_row(
    session: AsyncSession, user_id: uuid.UUID, now: datetime, secret: str
) -> PasswordReset:
    """The account's row, created (already expired) if missing, and locked."""
    await session.execute(
        insert(PasswordReset)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            token_hash=_new_token(secret)[1],
            code_hash="",
            wrong_codes=0,
            created_at=now,
            expires_at=now,
            window_started_at=now,
            emails_in_window=0,
            wrong_codes_in_window=0,
        )
        .on_conflict_do_nothing(index_elements=[PasswordReset.user_id])
    )
    row = await session.scalar(
        select(PasswordReset)
        .where(PasswordReset.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:  # pragma: no cover - inserted just above
        raise RuntimeError("Password reset row vanished")
    return row


def _end(reset: PasswordReset, now: datetime) -> None:
    """Stop the reset working, keeping the account's daily counts."""
    reset.expires_at = now


async def start_reset(
    session: AsyncSession,
    user_id: uuid.UUID,
    now: datetime,
    lifetime: timedelta,
    secret: str,
) -> tuple[str, str]:
    """Replace the user's reset with a new one; return its token and code.

    Raises `TooManyResetsError` once the account had its emails for today.
    """
    reset = await _locked_row(session, user_id, now, secret)
    if now - reset.window_started_at >= WINDOW:
        reset.window_started_at = now
        reset.emails_in_window = 0
        reset.wrong_codes_in_window = 0
    if reset.emails_in_window >= MAX_EMAILS_PER_WINDOW:
        await session.commit()
        raise TooManyResetsError
    token, reset.token_hash = _new_token(secret)
    code = f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"
    reset.code_hash = _digest(secret, f"code:{user_id}", code)
    reset.wrong_codes = 0
    reset.emails_in_window += 1
    reset.created_at = now
    reset.expires_at = now + lifetime
    await session.commit()
    return token, code


async def exchange_code(
    session: AsyncSession,
    user_id: uuid.UUID,
    code: str,
    now: datetime,
    secret: str,
) -> str:
    """Swap a right code for a fresh token (the emailed link stops working).

    Raises `WrongCodeError` for a wrong code and `ResetInvalidError` once the
    reset is gone, expired, or out of tries for itself or for the day.
    """
    reset = await session.scalar(
        select(PasswordReset)
        .where(PasswordReset.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        reset is None
        or reset.expires_at <= now
        or reset.wrong_codes_in_window >= MAX_WRONG_CODES_PER_WINDOW
    ):
        await session.rollback()
        raise ResetInvalidError
    expected = _digest(secret, f"code:{user_id}", code)
    if not hmac.compare_digest(reset.code_hash, expected):
        reset.wrong_codes += 1
        reset.wrong_codes_in_window += 1
        exhausted = (
            reset.wrong_codes >= MAX_WRONG_CODES
            or reset.wrong_codes_in_window >= MAX_WRONG_CODES_PER_WINDOW
        )
        if exhausted:
            _end(reset, now)
        await session.commit()
        raise ResetInvalidError if exhausted else WrongCodeError
    token, reset.token_hash = _new_token(secret)
    await session.commit()
    return token


async def find_reset(
    session: AsyncSession, token: str, now: datetime, secret: str
) -> PasswordReset:
    """The live reset for `token`; raises `ResetInvalidError` otherwise."""
    reset = await session.scalar(
        select(PasswordReset).where(
            PasswordReset.token_hash == _digest(secret, "token", token)
        )
    )
    if reset is None or reset.expires_at <= now:
        raise ResetInvalidError
    return reset


async def finish_reset(session: AsyncSession, user_id: uuid.UUID) -> None:
    """The password was reset: forget the reset and the day's counts."""
    await session.execute(delete(PasswordReset).where(PasswordReset.user_id == user_id))
