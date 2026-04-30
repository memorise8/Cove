"""Duplicate file detection by cached SHA256 hash."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user
from models import ActivityLog, User
from services.file_index import remove_index_entries, scan_duplicates_from_index
from services.quota import adjust_user_storage_usage
from services.storage import path_size_bytes, resolve_user_path

router = APIRouter(prefix="/api/duplicates", tags=["duplicates"])


@router.get("/scan")
def scan_duplicates(
    shared: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if shared and not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin required for shared duplicate scans")
    duplicates, changed = scan_duplicates_from_index(db, user.username, shared=shared)
    if changed:
        db.commit()
    return {"duplicates": duplicates, "total_groups": len(duplicates)}


@router.post("/delete")
def delete_duplicate(
    path: str = Query(...),
    shared: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if shared and not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin required for shared storage changes")
    resolved = resolve_user_path(user.username, path, is_shared=shared)
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    removed_size = 0 if shared else path_size_bytes(resolved)
    resolved.unlink()
    if not shared:
        adjust_user_storage_usage(db, user, -removed_size)
    remove_index_entries(db, user.username, path, shared=shared)
    db.add(ActivityLog(user_id=user.id, action="duplicate_delete", target_path=path))
    db.commit()
    return {"detail": "Deleted"}
