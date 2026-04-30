from pathlib import PurePosixPath

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from models import SharedFolderGrant, User
from services.storage import normalized_relative_path_str
from services.visibility import is_hidden_path


def _parts(path: str) -> tuple[str, ...]:
    normalized = normalized_relative_path_str(path)
    if not normalized:
        return ()
    return PurePosixPath(normalized).parts


def _is_ancestor_or_same(ancestor: str, descendant: str) -> bool:
    ancestor_parts = _parts(ancestor)
    descendant_parts = _parts(descendant)
    if len(ancestor_parts) > len(descendant_parts):
        return False
    return descendant_parts[: len(ancestor_parts)] == ancestor_parts


def _paths_intersect(path_a: str, path_b: str) -> bool:
    return _is_ancestor_or_same(path_a, path_b) or _is_ancestor_or_same(path_b, path_a)


def _load_shared_grants(db: Session, user: User) -> list[str]:
    rows = (
        db.query(SharedFolderGrant.path_prefix)
        .filter(SharedFolderGrant.user_id == user.id)
        .order_by(SharedFolderGrant.path_prefix.asc())
        .all()
    )
    return [row[0] for row in rows]


def shared_acl_enabled(db: Session) -> bool:
    return db.query(SharedFolderGrant.id).first() is not None


def ensure_shared_read_access(db: Session, user: User, rel_path: str, *, leaf: bool) -> None:
    if not rel_path or user.is_admin:
        return
    if not shared_acl_enabled(db):
        if is_hidden_path(db, user.username, rel_path, shared=True):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
        return

    target = normalized_relative_path_str(rel_path)
    grants = _load_shared_grants(db, user)
    if not grants:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No shared folder access grant")

    if leaf:
        allowed = any(_is_ancestor_or_same(grant, target) for grant in grants)
    else:
        allowed = any(_paths_intersect(grant, target) for grant in grants)

    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Shared folder access denied")
    if is_hidden_path(db, user.username, rel_path, shared=True):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")


def can_view_shared_child(db: Session, user: User, child_path: str) -> bool:
    if user.is_admin:
        return True
    if is_hidden_path(db, user.username, child_path, shared=True):
        return False
    if not shared_acl_enabled(db):
        return True

    target = normalized_relative_path_str(child_path)
    grants = _load_shared_grants(db, user)
    if not grants:
        return False
    return any(_paths_intersect(grant, target) for grant in grants)
