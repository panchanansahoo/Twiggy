from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Request
from sqlalchemy import select, update

from app.api.dependencies import Authenticated, Session, protected
from app.core.security import sign, unauthorized
from app.models.identity import AuthSession, User
from app.schemas.identity import (
    AddressCreate,
    AddressPatch,
    AddressView,
    EmailVerifyConfirm,
    EvalProfile,
    EvalToken,
    Identity,
    Login,
    PasswordResetConfirm,
    PasswordResetRequest,
    Profile,
    ProfilePatch,
    Refresh,
    Signup,
    Tokens,
)
from app.schemas.preferences import Meal, PreferencePatch, Preferences
from app.services import account_tokens, addresses, auth, memories, preferences, profiles

public = APIRouter(prefix="/api", tags=["Authentication"])
private = APIRouter(prefix="/api", dependencies=protected, tags=["Account"])


@public.post("/eval/token", responses={429: {"description": "Rate limit exceeded"}})
async def evaluation_token(data: EvalProfile, request: Request, db: Session) -> EvalToken:
    """Create an isolated synthetic identity with a city-based delivery location."""
    config = request.app.state.settings
    user = await profiles.create_user(db, data, request.app.state.passwords)
    family = await auth.open_session(db, config, user)
    result = EvalToken(token=sign(config, family, "access", evaluation=True))
    await db.commit()
    return result


@public.post("/auth/signup", status_code=201)
async def signup(data: Signup, request: Request, db: Session) -> Tokens:
    """Register a password account and start a new login session."""
    config = request.app.state.settings
    user = await profiles.create_user(db, data, request.app.state.passwords)
    family = await auth.open_session(db, config, user)
    pair = auth.token_pair(config, family)
    await db.commit()
    return pair


@public.post("/auth/login")
async def login(data: Login, request: Request, db: Session) -> Tokens:
    result = (
        await db.execute(
            select(User, User.password_hash).where(
                User.email == data.email, User.is_evaluation.is_(False)
            )
        )
    ).one_or_none()
    valid = await request.app.state.passwords.matches(data.password, result[1] if result else None)
    if result is None or not valid:
        raise unauthorized()
    config = request.app.state.settings
    family = await auth.open_session(db, config, result[0])
    pair = auth.token_pair(config, family)
    await db.commit()
    return pair


@public.post("/auth/refresh")
async def refresh(data: Refresh, request: Request, db: Session) -> Tokens:
    """Rotate a refresh token once. Replaying an old token revokes this login."""
    return await auth.rotate(db, request.app.state.settings, data.refresh_token.get_secret_value())


@private.post("/auth/verify-email/request", status_code=202)
async def request_verify_email(principal: Authenticated, request: Request, db: Session) -> None:
    """Issue a single-use verification token via EMAIL_WEBHOOK_URL."""
    await account_tokens.request_email_verification(db, request.app.state.settings, principal)


@public.post("/auth/verify-email/confirm", status_code=204)
async def confirm_verify_email(data: EmailVerifyConfirm, db: Session) -> None:
    """Consume a single-use email verification token."""
    await account_tokens.confirm_email_verification(db, data.token.get_secret_value())


@public.post("/auth/password-reset/request", status_code=202)
async def request_password_reset(
    data: PasswordResetRequest,
    request: Request,
    db: Session,
    background_tasks: BackgroundTasks,
) -> None:
    """Send a reset token via EMAIL_WEBHOOK_URL without revealing account existence."""
    queued = await account_tokens.request_password_reset(db, request.app.state.settings, data.email)
    if queued is not None:
        url, to_email, raw, expires_at = queued
        background_tasks.add_task(
            account_tokens.deliver_password_reset_background,
            url,
            to_email=to_email,
            token=raw,
            expires_at=expires_at,
        )


@public.post("/auth/password-reset/confirm", status_code=204)
async def confirm_password_reset(data: PasswordResetConfirm, request: Request, db: Session) -> None:
    """Consume a reset token, update the password, and revoke active sessions."""
    await account_tokens.confirm_password_reset(
        db, request.app.state.passwords, data.token.get_secret_value(), data.new_password
    )


@private.post("/auth/logout", status_code=204)
async def logout(principal: Authenticated, db: Session) -> None:
    """Revoke this session, including refresh capability."""
    await db.execute(
        update(AuthSession)
        .where(AuthSession.id == principal.session_id, AuthSession.user_id == principal.user_id)
        .values(revoked_at=datetime.now(UTC), refresh_digest=None)
    )
    await db.commit()


@private.get("/auth/me")
async def me(principal: Authenticated, db: Session) -> Identity:
    return await profiles.identity(db, principal)


@private.get("/profile")
async def get_profile(principal: Authenticated, db: Session) -> Profile:
    return await profiles.profile(db, principal)


@private.patch("/profile")
async def update_profile(
    data: ProfilePatch, principal: Authenticated, db: Session, request: Request
) -> Profile:
    """Edit preferences or the default address. Email changes require current_password."""
    return await profiles.patch_profile(db, principal, data, request.app.state.passwords)


@private.post("/addresses", status_code=201)
async def create_address(data: AddressCreate, principal: Authenticated, db: Session) -> AddressView:
    return await addresses.save_address(db, principal, data)


@private.get("/addresses")
async def get_addresses(principal: Authenticated, db: Session) -> list[AddressView]:
    return await addresses.list_addresses(db, principal.user_id)


@private.patch("/addresses/{id}")
async def update_address(
    id: UUID, data: AddressPatch, principal: Authenticated, db: Session
) -> AddressView:
    return await addresses.save_address(db, principal, data, id)


@private.delete("/addresses/{id}", status_code=204)
async def remove_address(id: UUID, principal: Authenticated, db: Session) -> None:
    await addresses.delete_address(db, principal.user_id, id)


@private.get("/preferences")
async def preference_summary(
    principal: Authenticated, db: Session, meal: Meal | None = None
) -> Preferences:
    return await preferences.preferences(db, principal.user_id, meal)


@private.patch("/preferences")
async def set_preferences(
    data: PreferencePatch, principal: Authenticated, db: Session
) -> Preferences:
    return await preferences.save(db, principal.user_id, data)


@private.delete("/preferences/inferred")
async def clear_inference(principal: Authenticated, db: Session, request: Request) -> Preferences:
    vector_ids = await memories.delete_inferred_memories(db, principal.user_id)
    result = await preferences.save(db, principal.user_id, None)
    store = request.app.state.memory_vectors
    if vector_ids and store is not None and store.enabled:
        await store.delete_ids(principal.user_id, vector_ids)
    return result
