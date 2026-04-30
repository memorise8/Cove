from __future__ import annotations

from pathlib import PurePosixPath

from sqlalchemy.orm import Session

from models import HiddenPath
from services.file_index import scope_key_for
from services.storage import normalized_relative_path_str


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


def _scope(username: str, shared: bool) -> str:
    return scope_key_for(username, shared)


def path_matches_hidden_paths(rel_path: str, hidden_paths: list[str] | set[str]) -> bool:
    target = normalized_relative_path_str(rel_path)
    if not target:
        return False
    return any(_is_ancestor_or_same(hidden_path, target) for hidden_path in hidden_paths)


def load_hidden_paths(db: Session, username: str, *, shared: bool) -> list[str]:
    rows = (
        db.query(HiddenPath.rel_path)
        .filter(HiddenPath.scope_key == _scope(username, shared))
        .order_by(HiddenPath.rel_path.asc())
        .all()
    )
    return [row[0] for row in rows]


def is_hidden_path(db: Session, username: str, rel_path: str, *, shared: bool) -> bool:
    hidden_paths = load_hidden_paths(db, username, shared=shared)
    return path_matches_hidden_paths(rel_path, hidden_paths)


def is_exact_hidden_path(db: Session, username: str, rel_path: str, *, shared: bool) -> bool:
    target = normalized_relative_path_str(rel_path)
    if not target:
        return False
    return (
        db.query(HiddenPath.id)
        .filter(HiddenPath.scope_key == _scope(username, shared), HiddenPath.rel_path == target)
        .first()
        is not None
    )


def set_hidden_path(
    db: Session,
    username: str,
    rel_path: str,
    *,
    shared: bool,
    hidden: bool,
    actor_id: int | None = None,
) -> None:
    target = normalized_relative_path_str(rel_path)
    row = (
        db.query(HiddenPath)
        .filter(HiddenPath.scope_key == _scope(username, shared), HiddenPath.rel_path == target)
        .first()
    )
    if hidden:
        if row is None:
            db.add(HiddenPath(scope_key=_scope(username, shared), rel_path=target, hidden_by_user_id=actor_id))
        elif actor_id is not None:
            row.hidden_by_user_id = actor_id
        return

    if row is not None:
        db.delete(row)


def remove_hidden_entries(db: Session, username: str, rel_path: str, *, shared: bool) -> None:
    normalized = normalized_relative_path_str(rel_path)
    prefix = f"{normalized}/" if normalized else ""
    rows = db.query(HiddenPath).filter(HiddenPath.scope_key == _scope(username, shared)).all()
    for row in rows:
        if not normalized or row.rel_path == normalized or row.rel_path.startswith(prefix):
            db.delete(row)


def move_hidden_entries(
    db: Session,
    username: str,
    src_rel_path: str,
    dst_rel_path: str,
    *,
    shared: bool,
) -> None:
    src = normalized_relative_path_str(src_rel_path)
    dst = normalized_relative_path_str(dst_rel_path)
    src_prefix = f"{src}/" if src else ""
    rows = db.query(HiddenPath).filter(HiddenPath.scope_key == _scope(username, shared)).all()
    for row in rows:
        if row.rel_path == src:
            suffix = ""
        elif row.rel_path.startswith(src_prefix):
            suffix = row.rel_path[len(src_prefix):]
        else:
            continue
        row.rel_path = dst if not suffix else f"{dst}/{suffix}"
