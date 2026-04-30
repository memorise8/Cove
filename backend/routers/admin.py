from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from auth import hash_password
from database import get_db
from dependencies import require_admin
from models import ActivityLog, SharedFolderGrant, User
from schemas import (
    ActivityOut,
    FileIndexRebuildOut,
    SambaPasswordUpdate,
    SharedGrantCreate,
    SharedGrantOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from services.file_index import rebuild_scope_index
from services.quota import sync_user_storage_usage
from services import samba as samba_service
from services.storage import normalized_relative_path_str

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _admin_effective_quota_mb(is_admin: bool, storage_quota_mb: int) -> int:
    return 0 if is_admin else storage_quota_mb


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    users = db.query(User).order_by(User.id).all()
    updated = False
    for user in users:
        effective_quota = _admin_effective_quota_mb(user.is_admin, user.storage_quota_mb)
        if user.storage_quota_mb != effective_quota:
            user.storage_quota_mb = effective_quota
            updated = True
        if user.storage_used_bytes is None:
            sync_user_storage_usage(db, user)
            updated = True
    if updated:
        db.commit()
    return users


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=409, detail="Username already exists")

    tailscale_login = (body.tailscale_login or "").strip() or None
    if tailscale_login:
        existing_ts = db.query(User).filter(User.tailscale_login == tailscale_login).first()
        if existing_ts:
            raise HTTPException(status_code=409, detail="Tailscale login already mapped to another user")

    user = User(
        username=body.username,
        display_name=body.display_name,
        hashed_password=hash_password(body.password),
        is_admin=body.is_admin,
        storage_quota_mb=_admin_effective_quota_mb(body.is_admin, body.storage_quota_mb),
        storage_used_bytes=0,
        tailscale_login=tailscale_login,
    )
    db.add(user)
    db.flush()
    db.add(ActivityLog(user_id=admin.id, action="admin_create_user", target_path=body.username))
    db.commit()
    db.refresh(user)
    return user


@router.put("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    body: UserUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if user_id == admin.id and body.is_admin is False:
        raise HTTPException(status_code=400, detail="Cannot remove your own admin role")
    if user_id == admin.id and body.is_active is False:
        raise HTTPException(status_code=400, detail="Cannot deactivate yourself")

    if body.display_name is not None:
        user.display_name = body.display_name
    if body.is_admin is not None:
        user.is_admin = body.is_admin
    if body.is_active is not None:
        if body.is_active is False and user.samba_enabled:
            samba_service.disable_samba_for_user(user)
            user.samba_enabled = False
            db.add(ActivityLog(user_id=admin.id, action="admin_disable_samba", target_path=user.samba_username))
        user.is_active = body.is_active
    effective_is_admin = user.is_admin
    if body.storage_quota_mb is not None:
        user.storage_quota_mb = body.storage_quota_mb
    if body.password is not None:
        user.hashed_password = hash_password(body.password)
    if body.tailscale_login is not None:
        new_ts = body.tailscale_login.strip() or None
        if new_ts and new_ts != user.tailscale_login:
            existing_ts = db.query(User).filter(User.tailscale_login == new_ts, User.id != user.id).first()
            if existing_ts:
                raise HTTPException(status_code=409, detail="Tailscale login already mapped to another user")
        user.tailscale_login = new_ts
    user.storage_quota_mb = _admin_effective_quota_mb(effective_is_admin, user.storage_quota_mb)

    db.add(ActivityLog(user_id=admin.id, action="admin_update_user", target_path=user.username))
    db.commit()
    db.refresh(user)
    return user


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    username = user.username
    if user.samba_enabled:
        samba_service.disable_samba_for_user(user)
    db.delete(user)
    db.add(ActivityLog(user_id=admin.id, action="admin_delete_user", target_path=username))
    db.commit()
    return {"detail": "Deleted"}


@router.post("/users/{user_id}/samba/enable", response_model=UserOut)
def enable_samba(
    user_id: int,
    body: SambaPasswordUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive users cannot use Samba")

    samba_service.enable_samba_for_user(user, body.password)
    user.samba_enabled = True
    db.add(ActivityLog(user_id=admin.id, action="admin_enable_samba", target_path=user.samba_username))
    db.commit()
    db.refresh(user)
    return user


@router.post("/users/{user_id}/samba/password")
def reset_samba_password(
    user_id: int,
    body: SambaPasswordUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.samba_enabled:
        raise HTTPException(status_code=400, detail="Samba is not enabled for this user")

    samba_service.set_samba_password(user, body.password)
    db.add(ActivityLog(user_id=admin.id, action="admin_reset_samba_password", target_path=user.samba_username))
    db.commit()
    return {"detail": "Samba password updated"}


@router.post("/users/{user_id}/samba/disable", response_model=UserOut)
def disable_samba(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.samba_enabled:
        return user

    samba_service.disable_samba_for_user(user)
    user.samba_enabled = False
    db.add(ActivityLog(user_id=admin.id, action="admin_disable_samba", target_path=user.samba_username))
    db.commit()
    db.refresh(user)
    return user


@router.get("/activities", response_model=list[ActivityOut])
def list_activities(
    limit: int = Query(100, ge=1, le=500),
    username: str | None = Query(None),
    action: str | None = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    query = db.query(ActivityLog, User.username).join(User, User.id == ActivityLog.user_id).order_by(ActivityLog.id.desc())
    if username:
        query = query.filter(User.username == username)
    if action:
        query = query.filter(ActivityLog.action == action)

    rows = query.limit(limit).all()
    return [
        ActivityOut(
            id=activity.id,
            username=actor_username,
            action=activity.action,
            target_path=activity.target_path,
            timestamp=activity.timestamp,
        )
        for activity, actor_username in rows
    ]


@router.get("/shared-grants", response_model=list[SharedGrantOut])
def list_shared_grants(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    rows = (
        db.query(SharedFolderGrant, User.username)
        .join(User, User.id == SharedFolderGrant.user_id)
        .order_by(User.username.asc(), SharedFolderGrant.path_prefix.asc())
        .all()
    )
    return [
        SharedGrantOut(
            id=grant.id,
            user_id=grant.user_id,
            username=username,
            path_prefix=grant.path_prefix,
            created_at=grant.created_at,
        )
        for grant, username in rows
    ]


@router.post("/shared-grants", response_model=SharedGrantOut, status_code=status.HTTP_201_CREATED)
def create_shared_grant(
    body: SharedGrantCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == body.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.is_admin:
        raise HTTPException(status_code=400, detail="Admins already have full shared access")

    path_prefix = normalized_relative_path_str(body.path_prefix)
    if not path_prefix:
        raise HTTPException(status_code=400, detail="Shared grant path cannot be empty")

    existing = (
        db.query(SharedFolderGrant)
        .filter(SharedFolderGrant.user_id == user.id, SharedFolderGrant.path_prefix == path_prefix)
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Shared grant already exists")

    grant = SharedFolderGrant(user_id=user.id, path_prefix=path_prefix)
    db.add(grant)
    db.flush()
    db.add(ActivityLog(user_id=admin.id, action="admin_create_shared_grant", target_path=f"{user.username}:{path_prefix}"))
    db.commit()
    db.refresh(grant)
    return SharedGrantOut(
        id=grant.id,
        user_id=grant.user_id,
        username=user.username,
        path_prefix=grant.path_prefix,
        created_at=grant.created_at,
    )


@router.delete("/shared-grants/{grant_id}")
def delete_shared_grant(
    grant_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    row = (
        db.query(SharedFolderGrant, User.username)
        .join(User, User.id == SharedFolderGrant.user_id)
        .filter(SharedFolderGrant.id == grant_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Shared grant not found")

    grant, username = row
    target = f"{username}:{grant.path_prefix}"
    db.delete(grant)
    db.add(ActivityLog(user_id=admin.id, action="admin_delete_shared_grant", target_path=target))
    db.commit()
    return {"detail": "Deleted"}


@router.post("/file-index/rebuild", response_model=FileIndexRebuildOut)
def rebuild_file_index(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    scopes_rebuilt = 0
    files_indexed = 0

    files_indexed += rebuild_scope_index(db, admin.username, shared=True)
    scopes_rebuilt += 1

    for user in db.query(User).order_by(User.id.asc()).all():
        files_indexed += rebuild_scope_index(db, user.username, shared=False)
        scopes_rebuilt += 1

    db.add(ActivityLog(user_id=admin.id, action="admin_rebuild_file_index", target_path="all"))
    db.commit()
    return FileIndexRebuildOut(scopes_rebuilt=scopes_rebuilt, files_indexed=files_indexed)
