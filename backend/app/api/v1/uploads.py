"""Presigned upload and immutable asset version routes (RF-12, RF-13)."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlmodel import Session, select

from app.api.deps import ensure_project_member, get_current_user, limiter
from app.core.config import get_settings
from app.core.security import utcnow
from app.db.session import get_session
from app.models import Asset, AssetVersion, Project, StorageObject, User
from app.schemas.auth import UserBriefOut
from app.schemas.uploads import (
    AssetVersionOut,
    CreateVersionRequest,
    PresignUploadRequest,
    PresignUploadResponse,
)
from app.services.storage import StorageService, build_object_key, get_storage_service

router = APIRouter(tags=["uploads"])


def _verify_uploaded_object(
    session: Session,
    storage: StorageService,
    sha256: str,
    label: str,
) -> StorageObject:
    obj = session.get(StorageObject, sha256)
    if obj is None or obj.status == "deleted":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{label} object not registered via presign",
        )
    if obj.status != "uploaded":
        meta = storage.head_object(obj.r2_key)
        if meta is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{label} object not found in storage",
            )
        actual_size = meta.get("ContentLength")
        if actual_size is not None and int(actual_size) != obj.size_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{label} object size mismatch",
            )
    return obj


@router.post("/uploads/presign", response_model=PresignUploadResponse)
@limiter.limit("30/minute")
def presign_upload(
    payload: PresignUploadRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    storage: StorageService = Depends(get_storage_service),
) -> PresignUploadResponse:
    ensure_project_member(payload.project_id, current_user, session)
    project = session.get(Project, payload.project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    if payload.size_bytes > project.max_file_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds project maximum size limit",
        )

    settings = get_settings()
    existing = session.get(StorageObject, payload.sha256)
    if existing is not None and existing.status == "uploaded":
        return PresignUploadResponse(
            already_exists=True,
            sha256=payload.sha256,
            expires_in_seconds=settings.presign_put_expire_seconds,
        )

    key = build_object_key(payload.sha256)
    if existing is None:
        session.add(
            StorageObject(
                sha256=payload.sha256,
                r2_key=key,
                size_bytes=payload.size_bytes,
                mime_type=payload.mime_type,
                status="pending",
            )
        )
    else:
        existing.size_bytes = payload.size_bytes
        existing.mime_type = payload.mime_type
        existing.status = "pending"
        session.add(existing)
    session.commit()

    put_url, required_headers = storage.generate_presigned_put(
        key,
        content_length=payload.size_bytes,
        content_type=payload.mime_type,
        sha256_hex=payload.sha256,
        expires_in=settings.presign_put_expire_seconds,
    )
    return PresignUploadResponse(
        already_exists=False,
        sha256=payload.sha256,
        put_url=put_url,
        required_headers=required_headers,
        expires_in_seconds=settings.presign_put_expire_seconds,
    )


@router.post(
    "/assets/{asset_id}/versions",
    response_model=AssetVersionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_asset_version(
    asset_id: UUID,
    payload: CreateVersionRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    storage: StorageService = Depends(get_storage_service),
) -> AssetVersionOut:
    asset = session.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")

    ensure_project_member(asset.project_id, current_user, session)

    # Verify uploaded objects via HEAD Object before acquiring write locks.
    preview_obj = _verify_uploaded_object(session, storage, payload.preview_sha256, "Preview")
    source_obj: StorageObject | None = None
    if payload.source_sha256 is not None:
        source_obj = _verify_uploaded_object(session, storage, payload.source_sha256, "Source")

    locked_asset = session.exec(
        select(Asset).where(Asset.id == asset_id).with_for_update()
    ).first()
    if locked_asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")

    if preview_obj.status != "uploaded":
        preview_obj.status = "uploaded"
        session.add(preview_obj)
    if source_obj is not None and source_obj.status != "uploaded":
        source_obj.status = "uploaded"
        session.add(source_obj)

    max_version = session.exec(
        select(func.coalesce(func.max(AssetVersion.version_number), 0)).where(
            AssetVersion.asset_id == asset_id
        )
    ).one()
    next_version_number = int(max_version) + 1

    version = AssetVersion(
        asset_id=asset_id,
        version_number=next_version_number,
        preview_sha256=preview_obj.sha256,
        preview_width=payload.preview_width,
        preview_height=payload.preview_height,
        source_sha256=source_obj.sha256 if source_obj is not None else None,
        source_filename=payload.source_filename if source_obj is not None else None,
        changelog=payload.changelog,
        created_by=current_user.id,
    )
    session.add(version)
    session.flush()

    locked_asset.current_version_id = version.id
    locked_asset.updated_at = utcnow()
    if payload.release_lock and locked_asset.locked_by_user_id == current_user.id:
        locked_asset.locked_by_user_id = None
        locked_asset.locked_at = None
        locked_asset.lock_note = None
    session.add(locked_asset)
    session.commit()
    session.refresh(version)

    return AssetVersionOut(
        id=version.id,
        asset_id=version.asset_id,
        version_number=version.version_number,
        preview_url=storage.generate_presigned_get(preview_obj.r2_key),
        preview_width=version.preview_width,
        preview_height=version.preview_height,
        has_source=source_obj is not None,
        source_filename=version.source_filename,
        source_size_bytes=source_obj.size_bytes if source_obj is not None else None,
        source_pruned_at=version.source_pruned_at,
        changelog=version.changelog,
        created_by=UserBriefOut.model_validate(current_user),
        created_at=version.created_at,
    )
