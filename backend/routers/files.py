import mimetypes
import shutil

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from dependencies import get_current_user
from models import ActivityLog, User
from schemas import FileItem, FileListResponse, HiddenPathUpdate, MkdirRequest, MoveRequest, RenameRequest
from services.access_control import can_view_shared_child, ensure_shared_read_access
from services.file_index import move_index_entries, remove_index_entries, upsert_index_entry
from services.quota import adjust_user_storage_usage, ensure_user_storage_usage
from services.storage import (
    get_base_dir,
    normalized_relative_path_str,
    path_size_bytes,
    resolve_user_path,
    user_quota_bytes,
    validate_entry_name,
)
from services.visibility import (
    is_hidden_path,
    load_hidden_paths,
    move_hidden_entries,
    path_matches_hidden_paths,
    remove_hidden_entries,
    set_hidden_path,
)

router = APIRouter(prefix="/api/files", tags=["files"])


def _join_target_path(parent: str, name: str) -> str:
    clean_name = validate_entry_name(name)
    return f"{parent}/{clean_name}" if parent else clean_name


def _merge_relative_paths(*parts: str) -> str:
    return "/".join(part for part in (normalized_relative_path_str(part) for part in parts) if part)


def _parent_relative_path(username: str, path: str, shared: bool) -> str:
    normalized = normalized_relative_path_str(path)
    if not normalized:
        return ""
    parent = resolve_user_path(username, normalized, is_shared=shared).parent
    base_dir = get_base_dir(username, is_shared=shared).resolve()
    rel_parent = parent.relative_to(base_dir)
    return "" if str(rel_parent) == "." else rel_parent.as_posix()


def _ensure_not_storage_root(resolved, username: str, shared: bool) -> None:
    if resolved == get_base_dir(username, is_shared=shared).resolve():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Operation on storage root is not allowed")


def _ensure_write_access(user: User, shared: bool) -> None:
    if shared and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin required for shared storage changes")


@router.get("/list", response_model=FileListResponse)
def list_files(
    path: str = Query("", alias="path"),
    shared: bool = Query(False),
    include_hidden: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if shared:
        ensure_shared_read_access(db, user, path, leaf=False)
    resolved = resolve_user_path(user.username, path, is_shared=shared)
    if not resolved.is_dir():
        raise HTTPException(status_code=404, detail="Directory not found")

    items: list[FileItem] = []
    normalized_current = normalized_relative_path_str(path)
    show_hidden = (not shared and include_hidden) or (shared and user.is_admin)
    hidden_paths = set(load_hidden_paths(db, user.username, shared=shared)) if (not shared or user.is_admin) else set()
    for entry in sorted(resolved.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower())):
        if entry.name.startswith("."):
            continue
        child_path = f"{normalized_current}/{entry.name}" if normalized_current else entry.name
        if shared and not can_view_shared_child(db, user, child_path):
            continue
        if not shared and not include_hidden and path_matches_hidden_paths(child_path, hidden_paths):
            continue
        stat = entry.stat()
        mime = mimetypes.guess_type(entry.name)[0] if entry.is_file() else None
        items.append(
            FileItem(
                name=entry.name,
                is_dir=entry.is_dir(),
                size=stat.st_size if entry.is_file() else 0,
                mime_type=mime,
                modified=stat.st_mtime,
                hidden=show_hidden and child_path in hidden_paths,
            )
        )
    return FileListResponse(path=path, items=items)


@router.post("/upload")
async def upload_file(
    path: str = Query("", alias="path"),
    shared: bool = Query(False),
    relative_path: str = Form(""),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_write_access(user, shared)
    normalized_parent = normalized_relative_path_str(path)
    normalized_relative = normalized_relative_path_str(relative_path)
    nested_relative_parent = ""
    if normalized_relative:
        relative_parts = normalized_relative.split("/")
        file_name = validate_entry_name(relative_parts[-1])
        nested_relative_parent = "/".join(relative_parts[:-1])
    else:
        file_name = validate_entry_name((file.filename or "").replace("\\", "/").split("/")[-1])

    destination_dir_path = _merge_relative_paths(normalized_parent, nested_relative_parent)
    dir_path = resolve_user_path(user.username, destination_dir_path, is_shared=shared)
    if dir_path.exists() and not dir_path.is_dir():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Upload target must be a directory")
    dir_path.mkdir(parents=True, exist_ok=True)
    dest = dir_path / file_name
    if dest.exists():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="File already exists")

    max_upload_bytes = settings.max_upload_size_mb * 1024 * 1024
    written = 0
    current_usage = 0 if shared else ensure_user_storage_usage(db, user)
    quota_bytes = None if shared or user.is_admin else user_quota_bytes(user.storage_quota_mb)

    try:
        with open(dest, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                written += len(chunk)
                if written > max_upload_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Upload exceeds {settings.max_upload_size_mb} MB limit",
                    )
                if quota_bytes is not None and current_usage + written > quota_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="Storage quota exceeded",
                    )
                f.write(chunk)
    except Exception:
        if dest.exists():
            dest.unlink()
        raise

    if not shared:
        adjust_user_storage_usage(db, user, dest.stat().st_size)
    target_rel_path = _merge_relative_paths(destination_dir_path, file_name)
    upsert_index_entry(db, user.username, target_rel_path, dest, shared=shared)
    db.add(ActivityLog(user_id=user.id, action="upload", target_path=target_rel_path))
    db.commit()
    return {"detail": "Uploaded", "name": file_name, "size": dest.stat().st_size}


@router.get("/download")
def download_file(
    path: str = Query(...),
    shared: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if shared:
        ensure_shared_read_access(db, user, path, leaf=True)
    resolved = resolve_user_path(user.username, path, is_shared=shared)
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    db.add(ActivityLog(user_id=user.id, action="download", target_path=path))
    db.commit()
    return FileResponse(resolved, filename=resolved.name)


@router.delete("/delete")
def delete_file(
    path: str = Query(...),
    shared: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_write_access(user, shared)
    resolved = resolve_user_path(user.username, path, is_shared=shared)
    _ensure_not_storage_root(resolved, user.username, shared)
    if not resolved.exists():
        raise HTTPException(status_code=404, detail="Not found")
    removed_size = 0 if shared else path_size_bytes(resolved)

    if resolved.is_dir():
        shutil.rmtree(resolved)
    else:
        resolved.unlink()

    if not shared:
        adjust_user_storage_usage(db, user, -removed_size)
    remove_hidden_entries(db, user.username, path, shared=shared)
    remove_index_entries(db, user.username, path, shared=shared)
    db.add(ActivityLog(user_id=user.id, action="delete", target_path=path))
    db.commit()
    return {"detail": "Deleted"}


@router.put("/rename")
def rename_file(
    body: RenameRequest,
    shared: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_write_access(user, shared)
    resolved = resolve_user_path(user.username, body.path, is_shared=shared)
    _ensure_not_storage_root(resolved, user.username, shared)
    if not resolved.exists():
        raise HTTPException(status_code=404, detail="Not found")

    new_path = resolved.parent / validate_entry_name(body.new_name)
    if new_path.exists():
        raise HTTPException(status_code=409, detail="Name already exists")
    resolved.rename(new_path)
    target_rel_path = _join_target_path(_parent_relative_path(user.username, body.path, shared), body.new_name)
    move_hidden_entries(db, user.username, body.path, target_rel_path, shared=shared)
    move_index_entries(db, user.username, body.path, target_rel_path, shared=shared)
    db.add(ActivityLog(user_id=user.id, action="rename", target_path=body.path))
    db.commit()
    return {"detail": "Renamed"}


@router.post("/move")
def move_file(
    body: MoveRequest,
    shared: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_write_access(user, shared)
    src = resolve_user_path(user.username, body.src, is_shared=shared)
    dst_dir = resolve_user_path(user.username, body.dst, is_shared=shared)
    _ensure_not_storage_root(src, user.username, shared)

    if not src.exists():
        raise HTTPException(status_code=404, detail="Source not found")
    if dst_dir.exists() and not dst_dir.is_dir():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Destination must be a directory")
    dst_dir.mkdir(parents=True, exist_ok=True)
    target = dst_dir / validate_entry_name(src.name)
    if target.exists():
        raise HTTPException(status_code=409, detail="Destination already exists")
    shutil.move(str(src), str(target))
    destination_rel_path = normalized_relative_path_str(body.dst)
    target_rel_path = f"{destination_rel_path}/{target.name}" if destination_rel_path else target.name
    move_hidden_entries(db, user.username, body.src, target_rel_path, shared=shared)
    move_index_entries(db, user.username, body.src, target_rel_path, shared=shared)
    db.add(ActivityLog(user_id=user.id, action="move", target_path=body.src))
    db.commit()
    return {"detail": "Moved"}


@router.post("/mkdir")
def mkdir(
    body: MkdirRequest,
    shared: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_write_access(user, shared)
    resolved = resolve_user_path(user.username, body.path, is_shared=shared)
    if resolved.exists():
        raise HTTPException(status_code=409, detail="Already exists")
    resolved.mkdir(parents=True, exist_ok=True)
    db.add(ActivityLog(user_id=user.id, action="mkdir", target_path=body.path))
    db.commit()
    return {"detail": "Created"}


@router.post("/hidden")
def update_hidden_path(
    body: HiddenPathUpdate,
    shared: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if shared and not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin required for shared file visibility changes")

    target_path = normalized_relative_path_str(body.path)
    resolved = resolve_user_path(user.username, target_path, is_shared=shared)
    _ensure_not_storage_root(resolved, user.username, shared)
    if not resolved.exists():
        raise HTTPException(status_code=404, detail="Not found")

    set_hidden_path(db, user.username, target_path, shared=shared, hidden=body.hidden, actor_id=user.id)
    db.add(ActivityLog(user_id=user.id, action="hide" if body.hidden else "unhide", target_path=target_path))
    db.commit()
    return {"detail": "Updated", "hidden": body.hidden}
