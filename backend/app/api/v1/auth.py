"""Authentication and session management routes (RF-01..RF-04)."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.api.deps import get_current_user, limiter, require_system_admin
from app.core.config import get_settings
from app.core.security import (
    clear_refresh_cookie,
    constant_time_equals,
    create_access_token,
    ensure_utc,
    generate_opaque_token,
    hash_password,
    hash_token,
    normalize_email,
    set_refresh_cookie,
    utcnow,
    verify_dummy_password,
    verify_password,
    verify_request_origin,
)
from app.db.session import get_session
from app.models import PasswordResetToken, ProjectInvite, ProjectMember, RefreshToken, User
from app.schemas.auth import (
    AuthSessionResponse,
    BootstrapRequest,
    LoginRequest,
    RegisterWithInviteRequest,
    ResetLinkResponse,
    ResetPasswordRequest,
    UserOut,
)

router = APIRouter(tags=["auth"])


def _revoke_family(session: Session, family_id: UUID, now: datetime) -> None:
    session.exec(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def _revoke_all_user_tokens(session: Session, user_id: UUID, now: datetime) -> None:
    session.exec(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def _create_refresh_row(
    session: Session,
    user_id: UUID,
    user_agent: str | None,
    *,
    family_id: UUID | None = None,
    now: datetime | None = None,
) -> tuple[RefreshToken, str]:
    settings = get_settings()
    ts = now or utcnow()
    raw_token = generate_opaque_token()
    row = RefreshToken(
        user_id=user_id,
        family_id=family_id or uuid4(),
        token_hash=hash_token(raw_token),
        expires_at=ts + timedelta(days=settings.refresh_token_expire_days),
        user_agent=user_agent,
    )
    session.add(row)
    return row, raw_token


def _build_session_response(
    response: Response,
    user: User,
    raw_refresh_token: str,
) -> AuthSessionResponse:
    settings = get_settings()
    set_refresh_cookie(response, raw_refresh_token, settings)
    access_token, expires_in = create_access_token(user.id, user.is_system_admin, settings)
    return AuthSessionResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserOut.model_validate(user),
    )


@router.post(
    "/auth/bootstrap",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def bootstrap_admin(
    payload: BootstrapRequest,
    request: Request,
    response: Response,
    x_bootstrap_secret: str | None = Header(default=None, alias="X-Bootstrap-Secret"),
    session: Session = Depends(get_session),
) -> AuthSessionResponse:
    verify_request_origin(request)
    settings = get_settings()

    user_count = session.exec(select(func.count(User.id))).one()
    if user_count > 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    if not settings.bootstrap_secret or not x_bootstrap_secret:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid bootstrap secret",
        )
    if not constant_time_equals(x_bootstrap_secret, settings.bootstrap_secret):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid bootstrap secret",
        )

    user = User(
        email=normalize_email(payload.email),
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        is_system_admin=True,
    )
    session.add(user)
    try:
        session.flush()
        _, raw_rt = _create_refresh_row(session, user.id, request.headers.get("user-agent"))
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    session.refresh(user)
    return _build_session_response(response, user, raw_rt)


@router.post(
    "/auth/register",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("10/minute")
def register_with_invite(
    payload: RegisterWithInviteRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> AuthSessionResponse:
    verify_request_origin(request)
    now = utcnow()
    email = normalize_email(payload.email)

    invite = session.exec(
        select(ProjectInvite)
        .where(ProjectInvite.token == payload.invite_token)
        .with_for_update()
    ).first()
    if invite is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid invite token")

    expires_at = ensure_utc(invite.expires_at)
    if expires_at is None or expires_at <= now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invite token expired")

    if invite.max_uses is not None and invite.uses_count >= invite.max_uses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invite token usage limit reached",
        )

    existing = session.exec(select(User).where(User.email == email)).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        email=email,
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        is_system_admin=False,
    )
    session.add(user)
    try:
        session.flush()
        membership = ProjectMember(
            project_id=invite.project_id,
            user_id=user.id,
            role="member",
        )
        session.add(membership)
        invite.uses_count += 1
        session.add(invite)
        _, raw_rt = _create_refresh_row(
            session,
            user.id,
            request.headers.get("user-agent"),
            now=now,
        )
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    session.refresh(user)
    return _build_session_response(response, user, raw_rt)


@router.post("/auth/login", response_model=AuthSessionResponse)
@limiter.limit("10/minute")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> AuthSessionResponse:
    verify_request_origin(request)
    settings = get_settings()
    now = utcnow()
    email = normalize_email(payload.email)
    generic_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password",
    )

    user = session.exec(select(User).where(User.email == email).with_for_update()).first()
    if user is None:
        verify_dummy_password(payload.password)
        raise generic_error

    locked_until = ensure_utc(user.locked_until)
    if locked_until is not None and locked_until > now:
        verify_dummy_password(payload.password)
        raise generic_error

    if not user.password_hash or not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.login_max_failures:
            user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
        session.add(user)
        session.commit()
        raise generic_error

    user.failed_login_attempts = 0
    user.locked_until = None
    session.add(user)
    _, raw_rt = _create_refresh_row(
        session,
        user.id,
        request.headers.get("user-agent"),
        now=now,
    )
    session.commit()
    session.refresh(user)
    return _build_session_response(response, user, raw_rt)


@router.post("/auth/refresh", response_model=AuthSessionResponse)
def refresh_session(
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> AuthSessionResponse:
    verify_request_origin(request)
    settings = get_settings()
    raw_token = request.cookies.get(settings.cookie_name)
    if not raw_token:
        clear_refresh_cookie(response, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token",
        )

    now = utcnow()
    token_row = session.exec(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_token(raw_token))
        .with_for_update()
    ).first()
    if token_row is None:
        clear_refresh_cookie(response, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    # Reuse detection: presenting an already rotated/revoked token revokes the full family.
    if token_row.revoked_at is not None or token_row.replaced_by_id is not None:
        _revoke_family(session, token_row.family_id, now)
        session.commit()
        clear_refresh_cookie(response, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session compromised",
        )

    expires_at = ensure_utc(token_row.expires_at)
    if expires_at is None or expires_at <= now:
        token_row.revoked_at = now
        session.add(token_row)
        session.commit()
        clear_refresh_cookie(response, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired",
        )

    user = session.get(User, token_row.user_id)
    if user is None:
        _revoke_family(session, token_row.family_id, now)
        session.commit()
        clear_refresh_cookie(response, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    new_row, new_raw_token = _create_refresh_row(
        session,
        user.id,
        request.headers.get("user-agent"),
        family_id=token_row.family_id,
        now=now,
    )
    session.flush()
    token_row.revoked_at = now
    token_row.replaced_by_id = new_row.id
    session.add(token_row)
    session.commit()
    return _build_session_response(response, user, new_raw_token)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> Response:
    verify_request_origin(request)
    settings = get_settings()
    raw_token = request.cookies.get(settings.cookie_name)
    if raw_token:
        token_row = session.exec(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token))
        ).first()
        if token_row is not None:
            _revoke_family(session, token_row.family_id, utcnow())
            session.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    clear_refresh_cookie(response, settings)
    return response


@router.post("/auth/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    _revoke_all_user_tokens(session, current_user.id, utcnow())
    session.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    clear_refresh_cookie(response, get_settings())
    return response


@router.get("/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(current_user)


@router.post(
    "/admin/users/{user_id}/reset-link",
    response_model=ResetLinkResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_password_reset_link(
    user_id: UUID,
    admin_user: User = Depends(require_system_admin),
    session: Session = Depends(get_session),
) -> ResetLinkResponse:
    target = session.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    settings = get_settings()
    now = utcnow()
    expires_at = now + timedelta(minutes=settings.reset_token_expire_minutes)
    raw_token = generate_opaque_token()

    reset_row = PasswordResetToken(
        user_id=target.id,
        token_hash=hash_token(raw_token),
        created_by=admin_user.id,
        expires_at=expires_at,
    )
    session.add(reset_row)
    session.commit()

    reset_url = f"{settings.public_app_url.rstrip('/')}/reset-password?token={raw_token}"
    return ResetLinkResponse(reset_url=reset_url, expires_at=expires_at)


@router.post("/auth/reset-password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("10/minute")
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> Response:
    verify_request_origin(request)
    now = utcnow()
    reset_row = session.exec(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == hash_token(payload.token))
        .with_for_update()
    ).first()
    if reset_row is None or reset_row.used_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reset token")

    expires_at = ensure_utc(reset_row.expires_at)
    if expires_at is None or expires_at <= now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token expired")

    user = session.get(User, reset_row.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.password_hash = hash_password(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    reset_row.used_at = now
    session.add(user)
    session.add(reset_row)
    _revoke_all_user_tokens(session, user.id, now)
    session.commit()

    response.status_code = status.HTTP_204_NO_CONTENT
    clear_refresh_cookie(response, get_settings())
    return response
