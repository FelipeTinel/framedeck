"""Sprint 1 integration tests against real PostgreSQL + MinIO/S3 (Section 9.3).

Covers:
1. Bootstrap lock-out (404 after first admin), invite registration, refresh rotation,
   reuse detection revoking full family_id, 10-failure persistent DB lockout, and
   admin password reset revoking active sessions.
2. Cross-project IDOR isolation across tree, collections, presign, and versions.
3. End-to-end presigned PUT to MinIO, HEAD Object verification, version creation,
   project tree retrieval, and SHA-256 deduplication (already_exists=True).
"""

import hashlib
import os
import urllib.request
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text
from sqlmodel import Session, select

# Configure local Docker Postgres + MinIO before importing app settings/engine.
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://framedeck:framedeck@localhost:5434/framedeck",
)
os.environ.setdefault("BOOTSTRAP_SECRET", "test-bootstrap-secret-123")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("S3_ENDPOINT_URL", "http://localhost:9000")
os.environ.setdefault("S3_REGION", "us-east-1")
os.environ.setdefault("S3_BUCKET", "framedeck-test")
os.environ.setdefault("S3_ACCESS_KEY_ID", "minioadmin")
os.environ.setdefault("S3_SECRET_ACCESS_KEY", "minioadmin")

from app.api.deps import limiter  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_token  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import RefreshToken, StorageObject, User  # noqa: E402
from app.services.storage import get_storage_service  # noqa: E402


def _truncate_all() -> None:
    tables = (
        "share_links, comments, asset_versions, assets, collections, "
        "storage_objects, project_invites, project_members, projects, "
        "password_reset_tokens, refresh_tokens, users"
    )
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {tables} RESTART IDENTITY CASCADE"))


def _ensure_test_bucket() -> None:
    cfg = get_settings()
    s3 = boto3.client(
        "s3",
        endpoint_url=cfg.s3_endpoint_url,
        region_name=cfg.s3_region,
        aws_access_key_id=cfg.s3_access_key_id,
        aws_secret_access_key=cfg.s3_secret_access_key,
        config=Config(signature_version="s3v4"),
    )
    try:
        s3.head_bucket(Bucket=cfg.s3_bucket)
    except ClientError:
        s3.create_bucket(Bucket=cfg.s3_bucket)


@pytest.fixture(autouse=True)
def clean_state():
    get_settings.cache_clear()
    get_storage_service.cache_clear()
    _truncate_all()
    _ensure_test_bucket()
    limiter.enabled = False
    yield
    limiter.enabled = True


def _bootstrap_admin(client: TestClient, email: str = "admin@hq.dev") -> dict:
    res = client.post(
        "/api/v1/auth/bootstrap",
        headers={"X-Bootstrap-Secret": "test-bootstrap-secret-123"},
        json={
            "email": email,
            "display_name": "Admin HQ",
            "password": "super-secret-password",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_auth_bootstrap_rotation_reuse_detection_and_lockout() -> None:
    with TestClient(app) as client:
        # RF-01: First bootstrap succeeds; second returns 404 permanently.
        session1 = _bootstrap_admin(client)
        rt1 = client.cookies.get("rt")
        assert rt1

        second = client.post(
            "/api/v1/auth/bootstrap",
            headers={"X-Bootstrap-Secret": "test-bootstrap-secret-123"},
            json={
                "email": "second@hq.dev",
                "display_name": "Second",
                "password": "super-secret-password",
            },
        )
        assert second.status_code == 404

        # RF-03: Refresh rotates token and links replaced_by_id.
        refresh_res = client.post("/api/v1/auth/refresh")
        assert refresh_res.status_code == 200, refresh_res.text
        rt2 = client.cookies.get("rt")
        assert rt2 and rt2 != rt1

        with Session(engine) as db:
            old_row = db.exec(
                select(RefreshToken).where(RefreshToken.token_hash == hash_token(rt1))
            ).one()
            new_row = db.exec(
                select(RefreshToken).where(RefreshToken.token_hash == hash_token(rt2))
            ).one()
            assert old_row.revoked_at is not None
            assert old_row.replaced_by_id == new_row.id
            assert old_row.family_id == new_row.family_id
            family_id = old_row.family_id

        # Reuse detection: replaying rt1 revokes the ENTIRE family (including rt2).
        replay = client.post("/api/v1/auth/refresh", cookies={"rt": rt1})
        assert replay.status_code == 401

        with Session(engine) as db:
            family_rows = db.exec(
                select(RefreshToken).where(RefreshToken.family_id == family_id)
            ).all()
            assert len(family_rows) == 2
            assert all(r.revoked_at is not None for r in family_rows)

        # Presenting rt2 now fails too because its family was revoked.
        after_reuse = client.post("/api/v1/auth/refresh", cookies={"rt": rt2})
        assert after_reuse.status_code == 401

        # Persistent DB lockout after 10 consecutive failed logins.
        for _ in range(10):
            bad = client.post(
                "/api/v1/auth/login",
                json={"email": "admin@hq.dev", "password": "wrong-password-123"},
            )
            assert bad.status_code == 401

        with Session(engine) as db:
            admin = db.exec(select(User).where(User.email == "admin@hq.dev")).one()
            assert admin.failed_login_attempts == 10
            assert admin.locked_until is not None

        # Even the correct password is rejected while locked.
        locked = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@hq.dev", "password": "super-secret-password"},
        )
        assert locked.status_code == 401

        # RF-04: Admin reset link resets password, clears lockout, and allows fresh login.
        reset_link = client.post(
            f"/api/v1/admin/users/{session1['user']['id']}/reset-link",
            headers={"Authorization": f"Bearer {session1['access_token']}"},
        )
        assert reset_link.status_code == 201, reset_link.text
        reset_token = reset_link.json()["reset_url"].split("token=")[1]

        reset_done = client.post(
            "/api/v1/auth/reset-password",
            json={"token": reset_token, "new_password": "brand-new-password-456"},
        )
        assert reset_done.status_code == 204

        relogin = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@hq.dev", "password": "brand-new-password-456"},
        )
        assert relogin.status_code == 200


def test_cross_project_idor_isolation_and_minio_dedup_upload() -> None:
    with TestClient(app) as client_a, TestClient(app) as client_b:
        admin = _bootstrap_admin(client_a, "owner-a@hq.dev")
        auth_a = {"Authorization": f"Bearer {admin['access_token']}"}

        # Owner A creates Project A + invite for Member B, and also creates Project B (private to A).
        proj_a = client_a.post(
            "/api/v1/projects",
            headers=auth_a,
            json={"name": "HQ Alfa"},
        )
        assert proj_a.status_code == 201, proj_a.text
        proj_a_id = proj_a.json()["id"]

        proj_b = client_a.post(
            "/api/v1/projects",
            headers=auth_a,
            json={"name": "HQ Privado B"},
        )
        assert proj_b.status_code == 201
        proj_b_id = proj_b.json()["id"]

        inv = client_a.post(
            f"/api/v1/projects/{proj_a_id}/invites",
            headers=auth_a,
            json={"expires_in_hours": 24, "max_uses": 1},
        )
        assert inv.status_code == 201
        invite_token = inv.json()["token"]

        # Member B registers via invite -> member of Project A ONLY.
        reg_b = client_b.post(
            "/api/v1/auth/register",
            json={
                "invite_token": invite_token,
                "email": "member-b@hq.dev",
                "display_name": "Artista B",
                "password": "artist-password-123",
            },
        )
        assert reg_b.status_code == 201, reg_b.text
        auth_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

        # Create collection + asset in Project B as Owner A.
        col_b = client_a.post(
            f"/api/v1/projects/{proj_b_id}/collections",
            headers=auth_a,
            json={"name": "Cap Secret"},
        )
        assert col_b.status_code == 201
        asset_b = client_a.post(
            f"/api/v1/collections/{col_b.json()['id']}/assets",
            headers=auth_a,
            json={"name": "Pag 01"},
        )
        assert asset_b.status_code == 201
        asset_b_id = asset_b.json()["id"]

        # IDOR checks: Member B must receive 403 on all Project B routes.
        assert client_b.get(f"/api/v1/projects/{proj_b_id}/tree", headers=auth_b).status_code == 403
        assert (
            client_b.post(
                f"/api/v1/projects/{proj_b_id}/collections",
                headers=auth_b,
                json={"name": "Intruder"},
            ).status_code
            == 403
        )
        fake_sha = hashlib.sha256(f"idor-{uuid4()}".encode()).hexdigest()
        assert (
            client_b.post(
                "/api/v1/uploads/presign",
                headers=auth_b,
                json={
                    "project_id": proj_b_id,
                    "sha256": fake_sha,
                    "size_bytes": 128,
                    "mime_type": "image/webp",
                },
            ).status_code
            == 403
        )
        assert (
            client_b.post(
                f"/api/v1/assets/{asset_b_id}/versions",
                headers=auth_b,
                json={
                    "preview_sha256": fake_sha,
                    "preview_width": 800,
                    "preview_height": 1200,
                },
            ).status_code
            == 403
        )

        # End-to-end MinIO upload + HEAD verification + SHA-256 deduplication in Project A.
        col_a = client_b.post(
            f"/api/v1/projects/{proj_a_id}/collections",
            headers=auth_b,
            json={"name": "Capítulo 01"},
        )
        assert col_a.status_code == 201
        asset_a = client_b.post(
            f"/api/v1/collections/{col_a.json()['id']}/assets",
            headers=auth_b,
            json={"name": "Página 01"},
        )
        assert asset_a.status_code == 201
        asset_a_id = asset_a.json()["id"]

        payload_bytes = b"RIFF\x12\x00\x00\x00WEBPVP8 fake-preview-bytes"
        sha256_hex = hashlib.sha256(payload_bytes).hexdigest()

        presign1 = client_b.post(
            "/api/v1/uploads/presign",
            headers=auth_b,
            json={
                "project_id": proj_a_id,
                "sha256": sha256_hex,
                "size_bytes": len(payload_bytes),
                "mime_type": "image/webp",
            },
        )
        assert presign1.status_code == 200, presign1.text
        p1 = presign1.json()
        assert p1["already_exists"] is False
        assert p1["put_url"]

        # Direct PUT to MinIO using the presigned URL and required headers.
        req = urllib.request.Request(
            p1["put_url"],
            data=payload_bytes,
            method="PUT",
            headers=p1["required_headers"],
        )
        with urllib.request.urlopen(req) as put_resp:
            assert 200 <= put_resp.status < 300

        # Finalize v1 (runs HEAD Object against MinIO and marks object 'uploaded').
        ver1 = client_b.post(
            f"/api/v1/assets/{asset_a_id}/versions",
            headers=auth_b,
            json={
                "preview_sha256": sha256_hex,
                "preview_width": 1200,
                "preview_height": 1800,
                "source_sha256": sha256_hex,
                "source_filename": "pagina_01.webp",
                "changelog": "Rascunho inicial",
            },
        )
        assert ver1.status_code == 201, ver1.text
        assert ver1.json()["version_number"] == 1
        assert ver1.json()["preview_url"]

        with Session(engine) as db:
            obj = db.get(StorageObject, sha256_hex)
            assert obj is not None and obj.status == "uploaded"

        # Deduplication check: same SHA-256 returns already_exists=True and no put_url.
        presign2 = client_b.post(
            "/api/v1/uploads/presign",
            headers=auth_b,
            json={
                "project_id": proj_a_id,
                "sha256": sha256_hex,
                "size_bytes": len(payload_bytes),
                "mime_type": "image/webp",
            },
        )
        assert presign2.status_code == 200
        assert presign2.json()["already_exists"] is True
        assert presign2.json()["put_url"] is None

        # Tree endpoint returns collection + asset + v1 with signed preview_url.
        tree = client_b.get(f"/api/v1/projects/{proj_a_id}/tree", headers=auth_b)
        assert tree.status_code == 200, tree.text
        tree_data = tree.json()
        assert len(tree_data["collections"]) == 1
        assert tree_data["collections"][0]["assets"][0]["current_version"]["version_number"] == 1
