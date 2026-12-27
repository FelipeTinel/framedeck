"""Pydantic schemas for projects, invites, collections, assets, and project tree."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.auth import UserBriefOut


class WorkflowStage(BaseModel):
    key: Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_-]+$")]
    label: Annotated[str, Field(min_length=1, max_length=60)]
    color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


def _validate_unique_stages(stages: list[WorkflowStage] | None) -> list[WorkflowStage] | None:
    if stages is None:
        return None
    if not stages:
        raise ValueError("workflow_stages must not be empty")
    keys = [stage.key for stage in stages]
    if len(keys) != len(set(keys)):
        raise ValueError("workflow_stages keys must be unique")
    return stages


class ProjectCreateRequest(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: Annotated[str | None, Field(default=None, max_length=500)] = None
    workflow_stages: list[WorkflowStage] | None = None

    @field_validator("workflow_stages")
    @classmethod
    def check_stages(cls, value: list[WorkflowStage] | None) -> list[WorkflowStage] | None:
        return _validate_unique_stages(value)


class ProjectUpdateRequest(BaseModel):
    name: Annotated[str | None, Field(default=None, min_length=1, max_length=120)] = None
    description: Annotated[str | None, Field(default=None, max_length=500)] = None
    workflow_stages: list[WorkflowStage] | None = None

    @field_validator("workflow_stages")
    @classmethod
    def check_stages(cls, value: list[WorkflowStage] | None) -> list[WorkflowStage] | None:
        return _validate_unique_stages(value)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    description: str | None
    owner_id: UUID
    max_file_size_bytes: int
    workflow_stages: list[WorkflowStage]
    created_at: datetime


class ProjectSummaryOut(BaseModel):
    id: UUID
    name: str
    slug: str
    description: str | None
    role: Literal["owner", "member"]
    max_file_size_bytes: int
    workflow_stages: list[WorkflowStage]
    created_at: datetime


class InviteCreateRequest(BaseModel):
    expires_in_hours: Annotated[int, Field(default=72, ge=1, le=720)] = 72
    max_uses: Annotated[int | None, Field(default=None, ge=1)] = None


class InviteOut(BaseModel):
    invite_url: str
    token: str
    expires_at: datetime


class AcceptInviteResponse(BaseModel):
    project_id: UUID
    role: Literal["owner", "member"] = "member"


class CollectionCreateRequest(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    sort_order: int = 0


class CollectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    sort_order: int
    created_at: datetime


class AssetCreateRequest(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=160)]
    sort_order: int = 0


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    collection_id: UUID
    name: str
    sort_order: int
    status: str
    current_version_id: UUID | None
    locked_by_user_id: UUID | None
    locked_at: datetime | None
    lock_note: str | None
    created_at: datetime
    updated_at: datetime


class TreeVersionOut(BaseModel):
    id: UUID
    version_number: int
    preview_url: str
    preview_width: int
    preview_height: int
    has_source: bool
    source_filename: str | None
    changelog: str
    created_by: UserBriefOut
    created_at: datetime


class TreeAssetOut(BaseModel):
    id: UUID
    name: str
    sort_order: int
    status: str
    current_version: TreeVersionOut | None


class TreeCollectionOut(BaseModel):
    id: UUID
    name: str
    sort_order: int
    assets: list[TreeAssetOut]


class ProjectTreeOut(BaseModel):
    project_id: UUID
    name: str
    slug: str
    max_file_size_bytes: int
    workflow_stages: list[WorkflowStage]
    collections: list[TreeCollectionOut]
