"""Project, invite, collection, asset, and tree routes (RF-05, RF-06, RF-07)."""

from datetime import timedelta
import re
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, col, select

from app.api.deps import (
    ensure_project_member,
    get_current_user,
    get_project_membership,
    require_project_member,
    require_project_owner,
)
from app.core.config import get_settings
from app.core.security import ensure_utc, utcnow
from app.db.session import get_session
from app.models import (
    Asset,
    AssetVersion,
    Collection,
    DEFAULT_WORKFLOW_STAGES,
    Project,
    ProjectInvite,
    ProjectMember,
    User,
)
from app.schemas.auth import UserBriefOut
from app.schemas.projects import (
    AcceptInviteResponse,
    AssetCreateRequest,
    AssetOut,
    CollectionCreateRequest,
    CollectionOut,
    InviteCreateRequest,
    InviteOut,
    ProjectCreateRequest,
    ProjectOut,
    ProjectSummaryOut,
    ProjectTreeOut,
    ProjectUpdateRequest,
    TreeAssetOut,
    TreeCollectionOut,
    TreeVersionOut,
    WorkflowStage,
)
from app.services.storage import StorageService, build_object_key, get_storage_service

router = APIRouter(tags=["projects"])

_SLUG_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _generate_unique_slug(session: Session, name: str) -> str:
    base = _SLUG_NON_ALNUM.sub("-", name.strip().lower()).strip("-")[:64] or "project"
    existing = session.exec(select(Project.id).where(Project.slug == base)).first()
    if existing is None:
        return base
    return f"{base[:56]}-{secrets.token_hex(3)}"


def _stages_to_dicts(stages: list[WorkflowStage] | None) -> list[dict]:
    if stages is None:
        return [dict(stage) for stage in DEFAULT_WORKFLOW_STAGES]
    return [stage.model_dump() for stage in stages]


@router.post("/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ProjectOut:
    settings = get_settings()
    project = Project(
        name=payload.name.strip(),
        slug=_generate_unique_slug(session, payload.name),
        description=payload.description,
        owner_id=current_user.id,
        max_file_size_bytes=settings.max_file_size_bytes,
        workflow_stages=_stages_to_dicts(payload.workflow_stages),
    )
    session.add(project)
    session.flush()

    session.add(
        ProjectMember(
            project_id=project.id,
            user_id=current_user.id,
            role="owner",
        )
    )
    session.commit()
    session.refresh(project)
    return ProjectOut.model_validate(project)


@router.get("/projects", response_model=list[ProjectSummaryOut])
def list_projects(
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[ProjectSummaryOut]:
    rows = session.exec(
        select(Project, ProjectMember.role)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(ProjectMember.user_id == current_user.id)
        .order_by(Project.created_at.desc())
    ).all()
    return [
        ProjectSummaryOut(
            id=project.id,
            name=project.name,
            slug=project.slug,
            description=project.description,
            role=role,
            max_file_size_bytes=project.max_file_size_bytes,
            workflow_stages=[WorkflowStage.model_validate(s) for s in project.workflow_stages],
            created_at=project.created_at,
        )
        for project, role in rows
    ]


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: UUID,
    payload: ProjectUpdateRequest,
    _owner: ProjectMember = Depends(require_project_owner),
    session: Session = Depends(get_session),
) -> ProjectOut:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    if payload.name is not None:
        project.name = payload.name.strip()
    if payload.description is not None:
        project.description = payload.description
    if payload.workflow_stages is not None:
        project.workflow_stages = _stages_to_dicts(payload.workflow_stages)

    session.add(project)
    session.commit()
    session.refresh(project)
    return ProjectOut.model_validate(project)


@router.post(
    "/projects/{project_id}/invites",
    response_model=InviteOut,
    status_code=status.HTTP_201_CREATED,
)
def create_project_invite(
    project_id: UUID,
    payload: InviteCreateRequest,
    current_user: User = Depends(get_current_user),
    _owner: ProjectMember = Depends(require_project_owner),
    session: Session = Depends(get_session),
) -> InviteOut:
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    expires_at = utcnow() + timedelta(hours=payload.expires_in_hours)

    invite = ProjectInvite(
        project_id=project_id,
        token=token,
        created_by=current_user.id,
        expires_at=expires_at,
        max_uses=payload.max_uses,
    )
    session.add(invite)
    session.commit()

    invite_url = f"{settings.public_app_url.rstrip('/')}/register?invite={token}"
    return InviteOut(invite_url=invite_url, token=token, expires_at=expires_at)


@router.post("/invites/{token}/accept", response_model=AcceptInviteResponse)
def accept_invite(
    token: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> AcceptInviteResponse:
    now = utcnow()
    invite = session.exec(
        select(ProjectInvite).where(ProjectInvite.token == token).with_for_update()
    ).first()
    if invite is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite not found")

    expires_at = ensure_utc(invite.expires_at)
    if expires_at is None or expires_at <= now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invite token expired")

    existing = get_project_membership(invite.project_id, current_user.id, session)
    if existing is not None:
        return AcceptInviteResponse(project_id=invite.project_id, role=existing.role)

    if invite.max_uses is not None and invite.uses_count >= invite.max_uses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invite token usage limit reached",
        )

    session.add(
        ProjectMember(
            project_id=invite.project_id,
            user_id=current_user.id,
            role="member",
        )
    )
    invite.uses_count += 1
    session.add(invite)
    session.commit()
    return AcceptInviteResponse(project_id=invite.project_id, role="member")


@router.get("/projects/{project_id}/tree", response_model=ProjectTreeOut)
def get_project_tree(
    project_id: UUID,
    _member: ProjectMember = Depends(require_project_member),
    session: Session = Depends(get_session),
    storage: StorageService = Depends(get_storage_service),
) -> ProjectTreeOut:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    collections = session.exec(
        select(Collection)
        .where(Collection.project_id == project_id)
        .order_by(Collection.sort_order, Collection.created_at)
    ).all()
    assets = session.exec(
        select(Asset)
        .where(Asset.project_id == project_id)
        .order_by(Asset.sort_order, Asset.created_at)
    ).all()

    current_version_ids = [a.current_version_id for a in assets if a.current_version_id is not None]
    current_versions: dict[UUID, AssetVersion] = {}
    if current_version_ids:
        ver_rows = session.exec(
            select(AssetVersion).where(col(AssetVersion.id).in_(current_version_ids))
        ).all()
        current_versions = {v.id: v for v in ver_rows}

    author_ids = {v.created_by for v in current_versions.values()}
    users_by_id: dict[UUID, UserBriefOut] = {}
    if author_ids:
        user_rows = session.exec(select(User).where(col(User.id).in_(author_ids))).all()
        users_by_id = {u.id: UserBriefOut.model_validate(u) for u in user_rows}

    assets_by_collection: dict[UUID, list[TreeAssetOut]] = {c.id: [] for c in collections}
    for asset in assets:
        if asset.collection_id not in assets_by_collection:
            continue

        cur_ver_out: TreeVersionOut | None = None
        if asset.current_version_id is not None and asset.current_version_id in current_versions:
            ver = current_versions[asset.current_version_id]
            cur_ver_out = TreeVersionOut(
                id=ver.id,
                version_number=ver.version_number,
                preview_url=storage.generate_presigned_get(build_object_key(ver.preview_sha256)),
                preview_width=ver.preview_width,
                preview_height=ver.preview_height,
                has_source=ver.source_sha256 is not None and ver.source_pruned_at is None,
                source_filename=ver.source_filename,
                changelog=ver.changelog,
                created_by=users_by_id[ver.created_by],
                created_at=ver.created_at,
            )

        assets_by_collection[asset.collection_id].append(
            TreeAssetOut(
                id=asset.id,
                name=asset.name,
                sort_order=asset.sort_order,
                status=asset.status,
                current_version=cur_ver_out,
            )
        )

    return ProjectTreeOut(
        project_id=project.id,
        name=project.name,
        slug=project.slug,
        max_file_size_bytes=project.max_file_size_bytes,
        workflow_stages=[WorkflowStage.model_validate(s) for s in project.workflow_stages],
        collections=[
            TreeCollectionOut(
                id=c.id,
                name=c.name,
                sort_order=c.sort_order,
                assets=assets_by_collection[c.id],
            )
            for c in collections
        ],
    )


@router.post(
    "/projects/{project_id}/collections",
    response_model=CollectionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_collection(
    project_id: UUID,
    payload: CollectionCreateRequest,
    _member: ProjectMember = Depends(require_project_member),
    session: Session = Depends(get_session),
) -> CollectionOut:
    collection = Collection(
        project_id=project_id,
        name=payload.name.strip(),
        sort_order=payload.sort_order,
    )
    session.add(collection)
    session.commit()
    session.refresh(collection)
    return CollectionOut.model_validate(collection)


@router.post(
    "/collections/{collection_id}/assets",
    response_model=AssetOut,
    status_code=status.HTTP_201_CREATED,
)
def create_asset(
    collection_id: UUID,
    payload: AssetCreateRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> AssetOut:
    collection = session.get(Collection, collection_id)
    if collection is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Collection not found")

    ensure_project_member(collection.project_id, current_user, session)
    project = session.get(Project, collection.project_id)
    initial_stage = "draft"
    if project is not None and project.workflow_stages:
        initial_stage = str(project.workflow_stages[0]["key"])

    asset = Asset(
        project_id=collection.project_id,
        collection_id=collection.id,
        name=payload.name.strip(),
        sort_order=payload.sort_order,
        status=initial_stage,
    )
    session.add(asset)
    session.commit()
    session.refresh(asset)
    return AssetOut.model_validate(asset)
