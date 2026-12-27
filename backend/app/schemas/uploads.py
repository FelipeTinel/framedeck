"""Pydantic schemas for presigned uploads and asset versions."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.auth import UserBriefOut

ALLOWED_MIME_TYPES = frozenset(
    {
        "image/webp",
        "image/png",
        "image/jpeg",
        "image/vnd.adobe.photoshop",
    }
)


class PresignUploadRequest(BaseModel):
    project_id: UUID
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    size_bytes: Annotated[int, Field(gt=0)]
    mime_type: str

    @field_validator("mime_type")
    @classmethod
    def validate_mime_type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ALLOWED_MIME_TYPES:
            raise ValueError(f"Unsupported mime_type: {value}")
        return normalized


class PresignUploadResponse(BaseModel):
    already_exists: bool
    sha256: str
    put_url: str | None = None
    required_headers: dict[str, str] = Field(default_factory=dict)
    expires_in_seconds: int = 900


class CreateVersionRequest(BaseModel):
    preview_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    preview_width: Annotated[int, Field(gt=0)]
    preview_height: Annotated[int, Field(gt=0)]
    source_sha256: Annotated[str | None, Field(default=None, pattern=r"^[a-f0-9]{64}$")] = None
    source_filename: Annotated[str | None, Field(default=None, max_length=255)] = None
    changelog: Annotated[str, Field(max_length=2000)] = ""
    release_lock: bool = True


class AssetVersionOut(BaseModel):
    id: UUID
    asset_id: UUID
    version_number: int
    preview_url: str
    preview_width: int
    preview_height: int
    has_source: bool
    source_filename: str | None
    source_size_bytes: int | None
    source_pruned_at: datetime | None
    changelog: str
    created_by: UserBriefOut
    created_at: datetime
