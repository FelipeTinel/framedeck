"""Minimal unit tests for security helpers, storage helpers, and Sprint 1 schemas.

Note: DB integration tests (refresh rotation, reuse detection, lockout, IDOR, dedup)
run after merging with the DB branch providing app.db.session and app.models.
"""

import base64
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import Response
import jwt
from pydantic import ValidationError
import pytest

from app.core.config import Settings
from app.core.security import (
    clear_refresh_cookie,
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    normalize_email,
    set_refresh_cookie,
    verify_dummy_password,
    verify_password,
)
from app.schemas.auth import BootstrapRequest, RegisterWithInviteRequest, ResetPasswordRequest
from app.schemas.projects import ProjectCreateRequest, WorkflowStage
from app.schemas.uploads import CreateVersionRequest, PresignUploadRequest
from app.services.storage import build_object_key, sha256_hex_to_base64

SAMPLE_SHA256 = "a" * 64


def _test_settings(**overrides) -> Settings:
    defaults = {
        "jwt_secret_key": "test-secret-key-at-least-32-bytes-long",
        "access_token_expire_minutes": 15,
        "refresh_token_expire_days": 14,
        "cookie_secure": True,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_normalize_email() -> None:
    assert normalize_email("  Alice.Artist@Example.COM ") == "alice.artist@example.com"


def test_password_hashing_and_dummy_verify() -> None:
    hashed = hash_password("correct-horse-battery")
    assert hashed.startswith("$argon2id$")
    assert verify_password("correct-horse-battery", hashed) is True
    assert verify_password("wrong-password", hashed) is False
    verify_dummy_password("any-password")


def test_access_jwt_claims_and_validation() -> None:
    settings = _test_settings()
    user_id = uuid4()
    token, expires_in = create_access_token(user_id, True, settings)
    assert expires_in == 900

    claims = decode_access_token(token, settings)
    assert claims["sub"] == str(user_id)
    assert claims["adm"] is True
    assert claims["type"] == "access"
    assert claims["exp"] - claims["iat"] == 900
    assert claims["jti"]

    with pytest.raises(ValueError):
        decode_access_token(token, _test_settings(jwt_secret_key="different-secret-key-32-bytes-long"))

    wrong_type = jwt.encode(
        {
            "sub": str(user_id),
            "type": "refresh",
            "jti": str(uuid4()),
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm="HS256",
    )
    with pytest.raises(ValueError):
        decode_access_token(wrong_type, settings)

    expired = jwt.encode(
        {
            "sub": str(user_id),
            "type": "access",
            "jti": str(uuid4()),
            "iat": int((datetime.now(timezone.utc) - timedelta(minutes=20)).timestamp()),
            "exp": int((datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm="HS256",
    )
    with pytest.raises(ValueError):
        decode_access_token(expired, settings)


def test_opaque_token_and_sha256_hash() -> None:
    t1 = generate_opaque_token()
    t2 = generate_opaque_token()
    assert t1 != t2
    assert len(t1) >= 40
    digest = hash_token(t1)
    assert len(digest) == 64
    assert digest == hash_token(t1)


def test_refresh_cookie_attributes() -> None:
    settings = _test_settings(cookie_secure=True)
    resp = Response()
    set_refresh_cookie(resp, "opaque-rt-value", settings)
    cookie = resp.headers["set-cookie"].lower()
    assert "rt=opaque-rt-value" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/api/v1/auth" in cookie
    assert "secure" in cookie

    clear_resp = Response()
    clear_refresh_cookie(clear_resp, settings)
    clear_cookie = clear_resp.headers["set-cookie"].lower()
    assert "path=/api/v1/auth" in clear_cookie
    assert "max-age=0" in clear_cookie


def test_storage_helpers() -> None:
    assert build_object_key(SAMPLE_SHA256) == f"objects/{SAMPLE_SHA256}"
    b64 = sha256_hex_to_base64(SAMPLE_SHA256)
    assert base64.b64decode(b64).hex() == SAMPLE_SHA256


def test_auth_schema_password_min_length() -> None:
    with pytest.raises(ValidationError):
        BootstrapRequest(email="a@b.com", display_name="Admin", password="short")
    with pytest.raises(ValidationError):
        RegisterWithInviteRequest(
            invite_token="tok", email="a@b.com", display_name="User", password="short"
        )
    with pytest.raises(ValidationError):
        ResetPasswordRequest(token="tok", new_password="short")


def test_presign_and_version_schemas() -> None:
    pid = uuid4()
    req = PresignUploadRequest(
        project_id=pid,
        sha256=SAMPLE_SHA256,
        size_bytes=1024,
        mime_type="image/vnd.adobe.photoshop",
    )
    assert req.mime_type == "image/vnd.adobe.photoshop"

    with pytest.raises(ValidationError):
        PresignUploadRequest(
            project_id=pid,
            sha256="not-a-hash",
            size_bytes=1024,
            mime_type="image/png",
        )
    with pytest.raises(ValidationError):
        PresignUploadRequest(
            project_id=pid,
            sha256=SAMPLE_SHA256,
            size_bytes=1024,
            mime_type="image/svg+xml",
        )
    with pytest.raises(ValidationError):
        CreateVersionRequest(
            preview_sha256=SAMPLE_SHA256,
            preview_width=0,
            preview_height=100,
        )


def test_workflow_stage_validation() -> None:
    stage = WorkflowStage(key="draft", label="Rascunho", color="#94a3b8")
    proj = ProjectCreateRequest(name="HQ Cap 1", workflow_stages=[stage])
    assert proj.workflow_stages is not None and len(proj.workflow_stages) == 1

    with pytest.raises(ValidationError):
        ProjectCreateRequest(name="Bad", workflow_stages=[stage, stage])
    with pytest.raises(ValidationError):
        ProjectCreateRequest(name="Bad", workflow_stages=[])
    with pytest.raises(ValidationError):
        WorkflowStage(key="Bad Key!", label="Bad", color="red")
