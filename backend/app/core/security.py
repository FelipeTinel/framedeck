"""Security helpers: Argon2id hashing, access JWT, opaque tokens, cookies."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, Response, status
import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import Settings, get_settings

password_hasher = PasswordHash((Argon2Hasher(),))
_DUMMY_HASH: str | None = None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return password_hasher.verify(plain_password, hashed_password)


def verify_dummy_password(plain_password: str) -> None:
    """Perform an Argon2id verification to keep unknown/locked login timing consistent."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = password_hasher.hash("framedeck-timing-safe-dummy-password")
    password_hasher.verify(plain_password, _DUMMY_HASH)


def create_access_token(
    user_id: UUID | str,
    is_system_admin: bool,
    settings: Settings | None = None,
) -> tuple[str, int]:
    """Create a short-lived HS256 access JWT and return (token, expires_in_seconds)."""
    cfg = settings or get_settings()
    now = utcnow()
    expires_in = cfg.access_token_expire_minutes * 60
    iat = int(now.timestamp())
    payload = {
        "sub": str(user_id),
        "adm": bool(is_system_admin),
        "type": "access",
        "jti": str(uuid4()),
        "iat": iat,
        "exp": iat + expires_in,
    }
    token = jwt.encode(payload, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm)
    return token, expires_in


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    """Decode and validate an access JWT. Raises ValueError on any validation failure."""
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(
            token,
            cfg.jwt_secret_key,
            algorithms=[cfg.jwt_algorithm],
            options={"require": ["sub", "exp", "iat", "jti"]},
        )
    except jwt.PyJWTError as exc:
        raise ValueError("Invalid or expired access token") from exc

    if payload.get("type") != "access":
        raise ValueError("Invalid token type")
    return payload


def generate_opaque_token() -> str:
    """Generate a URL-safe 256-bit opaque token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Hash an opaque token with SHA-256 hex for safe database storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def set_refresh_cookie(
    response: Response,
    token: str,
    settings: Settings | None = None,
) -> None:
    cfg = settings or get_settings()
    response.set_cookie(
        key=cfg.cookie_name,
        value=token,
        max_age=cfg.refresh_token_expire_days * 86400,
        path=cfg.cookie_path,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="lax",
    )


def clear_refresh_cookie(response: Response, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    response.delete_cookie(
        key=cfg.cookie_name,
        path=cfg.cookie_path,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="lax",
    )


def verify_request_origin(request: Request, settings: Settings | None = None) -> None:
    """Reject cross-origin browser requests to cookie-based auth routes."""
    origin = request.headers.get("origin")
    if not origin:
        return
    cfg = settings or get_settings()
    allowed = set(cfg.allowed_origins_list)
    if origin.rstrip("/") not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origin not allowed",
        )


def expires_in_from_now(delta: timedelta) -> datetime:
    return utcnow() + delta
