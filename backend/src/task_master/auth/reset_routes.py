"""Password reset routes: ask for an email, use its code or link, set a password.

Every answer is the same whether or not the email has an account. When no
email provider is configured (always so in production until one is added),
the routes say reset is unavailable and send nothing.
"""

import logging
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi_users import InvalidPasswordException

from task_master.auth.password_reset import (
    ResetInvalidError,
    TooManyResetsError,
    WrongCodeError,
    exchange_code,
    find_reset,
    finish_reset,
    start_reset,
)
from task_master.auth.rate_limit import enforce_auth_rate_limit
from task_master.auth.reauth import clear_password_check_lock
from task_master.auth.schemas import (
    ResetAvailability,
    ResetCodeRequest,
    ResetConfirmRequest,
    ResetRequest,
    ResetToken,
)
from task_master.auth.tokens import revoke_user_sessions
from task_master.auth.users import UserManagerDep
from task_master.config import Settings
from task_master.dependencies import NowDep, SettingsDep
from task_master.mail import EmailMessage, EmailSender

logger = logging.getLogger(__name__)

RESET_INVALID = "RESET_INVALID"
RESET_CODE_WRONG = "RESET_CODE_WRONG"
RESET_PASSWORD_INVALID = "RESET_PASSWORD_INVALID"  # noqa: S105 - an error code


def _sender(request: Request) -> EmailSender | None:
    return request.app.state.email_sender


def require_sender(request: Request) -> EmailSender:
    """The email sender; 404 while password reset is unavailable."""
    sender = _sender(request)
    if sender is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Password reset is not available",
        )
    return sender


SenderDep = Annotated[EmailSender, Depends(require_sender)]
router = APIRouter(prefix="/auth/password-reset", tags=["auth: password reset"])
limited = APIRouter(dependencies=[Depends(enforce_auth_rate_limit)])


def _invalid() -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=RESET_INVALID)


def _secret(settings: Settings) -> str:
    return settings.auth_secret.get_secret_value()


@router.get("")
async def handle_availability(request: Request) -> ResetAvailability:
    """Whether the web app should offer "Forgot password?"."""
    return ResetAvailability(available=_sender(request) is not None)


@limited.post("/request", status_code=status.HTTP_202_ACCEPTED)
async def handle_request(
    body: ResetRequest,
    users: UserManagerDep,
    sender: SenderDep,
    settings: SettingsDep,
    now: NowDep,
) -> None:
    """Email a reset link and code, if an active account uses the email."""
    user = await users.user_db.get_by_email(body.email.strip())
    if user is None or not user.is_active:
        return
    lifetime = timedelta(minutes=settings.password_reset_lifetime_minutes)
    try:
        token, code = await start_reset(
            users.session, user.id, now, lifetime, _secret(settings)
        )
    except TooManyResetsError:
        # Same answer as ever, so this reveals nothing; no email is sent.
        logger.warning(
            "Password reset emails capped for today",
            extra={"event": "reset_capped"},
        )
        return
    greeting = f"Hi {user.display_name}," if user.display_name else "Hi,"
    minutes = settings.password_reset_lifetime_minutes
    await sender.send(
        EmailMessage(
            to=user.email,
            subject="Reset your Task Master password",
            text=(
                f"{greeting}\n\n"
                "Someone asked to reset the password for your Task Master "
                "account. If it was you, type this code in Task Master:\n\n"
                f"    {code[:3]} {code[3:]}\n\n"
                "Or choose a new password straight away:\n"
                f"{settings.app_url.rstrip('/')}/#reset={token}\n\n"
                f"The code and the link work once, for {minutes} minutes. "
                "Choosing a new password signs you out on every device.\n\n"
                "If you didn't ask for this, you can ignore this email. Your "
                "password stays as it is.\n"
            ),
        )
    )
    logger.info("Password reset requested", extra={"event": "reset_requested"})


@limited.post("/code")
async def handle_code(
    body: ResetCodeRequest,
    users: UserManagerDep,
    _: SenderDep,
    settings: SettingsDep,
    now: NowDep,
) -> ResetToken:
    """Swap the emailed code for a token to set the new password with."""
    user = await users.user_db.get_by_email(body.email.strip())
    try:
        if user is None:
            raise WrongCodeError
        token = await exchange_code(
            users.session, user.id, body.code, now, _secret(settings)
        )
    except WrongCodeError:
        logger.warning("Wrong password reset code", extra={"event": "reset_code"})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=RESET_CODE_WRONG
        ) from None
    except ResetInvalidError:
        raise _invalid() from None
    return ResetToken(token=token)


@limited.post("/check", status_code=status.HTTP_204_NO_CONTENT)
async def handle_check(
    body: ResetToken,
    users: UserManagerDep,
    _: SenderDep,
    settings: SettingsDep,
    now: NowDep,
) -> None:
    """204 while the token can still set a password, so the page can say so."""
    try:
        await find_reset(users.session, body.token, now, _secret(settings))
    except ResetInvalidError:
        raise _invalid() from None


@limited.post("/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def handle_confirm(
    body: ResetConfirmRequest,
    users: UserManagerDep,
    _: SenderDep,
    settings: SettingsDep,
    now: NowDep,
) -> None:
    """Set the new password, end the reset, and sign out every session."""
    session = users.session
    try:
        reset = await find_reset(session, body.token, now, _secret(settings))
    except ResetInvalidError:
        raise _invalid() from None
    user = await users.get(reset.user_id)
    try:
        await users.validate_password(body.password, user)
    except InvalidPasswordException as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": RESET_PASSWORD_INVALID, "reason": error.reason},
        ) from None
    user.hashed_password = users.password_helper.hash(body.password)
    await finish_reset(session, user.id)
    await session.commit()
    await revoke_user_sessions(session, user.id)
    await clear_password_check_lock(session, user)
    logger.info("Password reset", extra={"event": "password_reset"})


router.include_router(limited)
