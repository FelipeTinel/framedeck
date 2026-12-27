from datetime import datetime, timezone
import json
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlmodel import Field, SQLModel

DEFAULT_WORKFLOW_STAGES: list[dict[str, str]] = [
    {"key": "draft", "label": "Rascunho", "color": "#94a3b8"},
    {"key": "line", "label": "Line / Estrutura", "color": "#38bdf8"},
    {"key": "final", "label": "Finalização", "color": "#f59e0b"},
    {"key": "approved", "label": "Aprovado", "color": "#22c55e"},
]

_DEFAULT_WORKFLOW_STAGES_JSON = json.dumps(DEFAULT_WORKFLOW_STAGES, ensure_ascii=False)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _default_workflow_stages() -> list[dict[str, str]]:
    return [dict(stage) for stage in DEFAULT_WORKFLOW_STAGES]


def _uuid_pk() -> Column:
    return Column(PG_UUID(as_uuid=True), primary_key=True, nullable=False)


def _timestamptz(nullable: bool = False, onupdate=None) -> Column:
    return Column(
        DateTime(timezone=True),
        nullable=nullable,
        server_default=None if nullable else text("now()"),
        onupdate=onupdate,
    )


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: UUID = Field(default_factory=uuid4, sa_column=_uuid_pk())
    email: str = Field(sa_column=Column(Text, unique=True, index=True, nullable=False))
    display_name: str = Field(sa_column=Column(Text, nullable=False))
    password_hash: str = Field(sa_column=Column(Text, nullable=False))
    is_system_admin: bool = Field(
        default=False,
        sa_column=Column(Boolean, nullable=False, server_default=text("false")),
    )
    failed_login_attempts: int = Field(
        default=0,
        sa_column=Column(Integer, nullable=False, server_default=text("0")),
    )
    locked_until: Optional[datetime] = Field(
        default=None, sa_column=_timestamptz(nullable=True)
    )
    created_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())


class RefreshToken(SQLModel, table=True):
    __tablename__ = "refresh_tokens"

    id: UUID = Field(default_factory=uuid4, sa_column=_uuid_pk())
    user_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("users.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )
    )
    family_id: UUID = Field(
        sa_column=Column(PG_UUID(as_uuid=True), index=True, nullable=False)
    )
    token_hash: str = Field(
        sa_column=Column(String(64), unique=True, index=True, nullable=False)
    )
    expires_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    revoked_at: Optional[datetime] = Field(
        default=None, sa_column=_timestamptz(nullable=True)
    )
    replaced_by_id: Optional[UUID] = Field(
        default=None,
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("refresh_tokens.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    user_agent: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    created_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())


class PasswordResetToken(SQLModel, table=True):
    __tablename__ = "password_reset_tokens"

    id: UUID = Field(default_factory=uuid4, sa_column=_uuid_pk())
    user_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("users.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )
    )
    token_hash: str = Field(
        sa_column=Column(String(64), unique=True, index=True, nullable=False)
    )
    created_by: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
        )
    )
    expires_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    used_at: Optional[datetime] = Field(
        default=None, sa_column=_timestamptz(nullable=True)
    )
    created_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())


class Project(SQLModel, table=True):
    __tablename__ = "projects"

    id: UUID = Field(default_factory=uuid4, sa_column=_uuid_pk())
    name: str = Field(sa_column=Column(Text, nullable=False))
    slug: str = Field(sa_column=Column(Text, unique=True, index=True, nullable=False))
    description: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    owner_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("users.id"),
            index=True,
            nullable=False,
        )
    )
    max_file_size_bytes: int = Field(
        default=157286400,
        sa_column=Column(BigInteger, nullable=False, server_default=text("157286400")),
    )
    workflow_stages: list[dict[str, str]] = Field(
        default_factory=_default_workflow_stages,
        sa_column=Column(
            JSONB,
            nullable=False,
            server_default=text(f"'{_DEFAULT_WORKFLOW_STAGES_JSON}'::jsonb"),
        ),
    )
    created_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())


class ProjectMember(SQLModel, table=True):
    __tablename__ = "project_members"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'member')", name="ck_project_members_role"),
    )

    project_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("projects.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        )
    )
    user_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        )
    )
    role: str = Field(
        default="member",
        sa_column=Column(Text, nullable=False, server_default=text("'member'")),
    )
    joined_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())


class ProjectInvite(SQLModel, table=True):
    __tablename__ = "project_invites"

    id: UUID = Field(default_factory=uuid4, sa_column=_uuid_pk())
    project_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("projects.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )
    )
    token: str = Field(sa_column=Column(Text, unique=True, index=True, nullable=False))
    created_by: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
        )
    )
    expires_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    max_uses: Optional[int] = Field(default=None, sa_column=Column(Integer, nullable=True))
    uses_count: int = Field(
        default=0,
        sa_column=Column(Integer, nullable=False, server_default=text("0")),
    )


class Collection(SQLModel, table=True):
    __tablename__ = "collections"

    id: UUID = Field(default_factory=uuid4, sa_column=_uuid_pk())
    project_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("projects.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )
    )
    name: str = Field(sa_column=Column(Text, nullable=False))
    sort_order: int = Field(
        default=0,
        sa_column=Column(Integer, nullable=False, server_default=text("0")),
    )
    created_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())


class Asset(SQLModel, table=True):
    __tablename__ = "assets"

    id: UUID = Field(default_factory=uuid4, sa_column=_uuid_pk())
    project_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("projects.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )
    )
    collection_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("collections.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )
    )
    name: str = Field(sa_column=Column(Text, nullable=False))
    sort_order: int = Field(
        default=0,
        sa_column=Column(Integer, nullable=False, server_default=text("0")),
    )
    status: str = Field(
        default="draft",
        sa_column=Column(Text, nullable=False, server_default=text("'draft'")),
    )
    current_version_id: Optional[UUID] = Field(
        default=None,
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey(
                "asset_versions.id",
                name="fk_assets_current_version_id",
                use_alter=True,
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
    )
    locked_by_user_id: Optional[UUID] = Field(
        default=None,
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    locked_at: Optional[datetime] = Field(
        default=None, sa_column=_timestamptz(nullable=True)
    )
    lock_note: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    created_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())
    updated_at: datetime = Field(
        default_factory=_utcnow, sa_column=_timestamptz(onupdate=_utcnow)
    )


class StorageObject(SQLModel, table=True):
    __tablename__ = "storage_objects"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'uploaded', 'deleted')",
            name="ck_storage_objects_status",
        ),
    )

    sha256: str = Field(sa_column=Column(String(64), primary_key=True, nullable=False))
    r2_key: str = Field(sa_column=Column(Text, unique=True, nullable=False))
    size_bytes: int = Field(sa_column=Column(BigInteger, nullable=False))
    mime_type: str = Field(sa_column=Column(Text, nullable=False))
    status: str = Field(
        default="pending",
        sa_column=Column(Text, nullable=False, server_default=text("'pending'")),
    )
    created_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())


class AssetVersion(SQLModel, table=True):
    __tablename__ = "asset_versions"
    __table_args__ = (
        UniqueConstraint(
            "asset_id", "version_number", name="uq_asset_versions_asset_version"
        ),
    )

    id: UUID = Field(default_factory=uuid4, sa_column=_uuid_pk())
    asset_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("assets.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )
    )
    version_number: int = Field(sa_column=Column(Integer, nullable=False))
    preview_sha256: str = Field(
        sa_column=Column(
            String(64),
            ForeignKey("storage_objects.sha256"),
            index=True,
            nullable=False,
        )
    )
    preview_width: int = Field(sa_column=Column(Integer, nullable=False))
    preview_height: int = Field(sa_column=Column(Integer, nullable=False))
    source_sha256: Optional[str] = Field(
        default=None,
        sa_column=Column(
            String(64),
            ForeignKey("storage_objects.sha256"),
            index=True,
            nullable=True,
        ),
    )
    source_filename: Optional[str] = Field(
        default=None, sa_column=Column(Text, nullable=True)
    )
    source_pruned_at: Optional[datetime] = Field(
        default=None, sa_column=_timestamptz(nullable=True)
    )
    changelog: str = Field(
        default="",
        sa_column=Column(Text, nullable=False, server_default=text("''")),
    )
    created_by: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
        )
    )
    created_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())


class Comment(SQLModel, table=True):
    __tablename__ = "comments"
    __table_args__ = (
        CheckConstraint(
            "pos_x IS NULL OR (pos_x >= 0.0 AND pos_x <= 1.0)",
            name="ck_comments_pos_x_range",
        ),
        CheckConstraint(
            "pos_y IS NULL OR (pos_y >= 0.0 AND pos_y <= 1.0)",
            name="ck_comments_pos_y_range",
        ),
    )

    id: UUID = Field(default_factory=uuid4, sa_column=_uuid_pk())
    version_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("asset_versions.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )
    )
    parent_id: Optional[UUID] = Field(
        default=None,
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("comments.id", ondelete="CASCADE"),
            index=True,
            nullable=True,
        ),
    )
    author_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
        )
    )
    body: str = Field(sa_column=Column(Text, nullable=False))
    pos_x: Optional[float] = Field(default=None, sa_column=Column(Float, nullable=True))
    pos_y: Optional[float] = Field(default=None, sa_column=Column(Float, nullable=True))
    is_resolved: bool = Field(
        default=False,
        sa_column=Column(Boolean, nullable=False, server_default=text("false")),
    )
    created_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())


class ShareLink(SQLModel, table=True):
    __tablename__ = "share_links"

    id: UUID = Field(default_factory=uuid4, sa_column=_uuid_pk())
    token: str = Field(sa_column=Column(Text, unique=True, index=True, nullable=False))
    project_id: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("projects.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        )
    )
    collection_id: Optional[UUID] = Field(
        default=None,
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("collections.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    asset_id: Optional[UUID] = Field(
        default=None,
        sa_column=Column(
            PG_UUID(as_uuid=True),
            ForeignKey("assets.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    created_by: UUID = Field(
        sa_column=Column(
            PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
        )
    )
    expires_at: Optional[datetime] = Field(
        default=None, sa_column=_timestamptz(nullable=True)
    )
    is_active: bool = Field(
        default=True,
        sa_column=Column(Boolean, nullable=False, server_default=text("true")),
    )
    created_at: datetime = Field(default_factory=_utcnow, sa_column=_timestamptz())
