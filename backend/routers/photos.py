from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user
from models import User
from services.access_control import can_view_shared_child, ensure_shared_read_access
from services.storage import normalized_relative_path_str
from services.storage import resolve_user_path
from services.thumbnail import generate_thumbnail
from services.visibility import load_hidden_paths, path_matches_hidden_paths

router = APIRouter(prefix="/api/photos", tags=["photos"])

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".heif", ".tiff"}


def _collect_images(directory: Path, *, hidden_paths: set[str], normalized_current: str) -> list[dict]:
    images = []
    if not directory.is_dir():
        return images
    for f in sorted(directory.iterdir(), key=lambda e: e.name.lower()):
        child_path = f"{normalized_current}/{f.name}" if normalized_current else f.name
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS:
            stat = f.stat()
            images.append({"name": f.name, "size": stat.st_size, "modified": stat.st_mtime, "hidden": child_path in hidden_paths})
    return images


def _collect_folders(directory: Path, *, hidden_paths: set[str], normalized_current: str) -> list[dict]:
    folders = []
    if not directory.is_dir():
        return folders
    for f in sorted(directory.iterdir(), key=lambda e: e.name.lower()):
        if f.is_dir() and not f.name.startswith("."):
            # Count images inside
            count = sum(1 for c in f.iterdir() if c.is_file() and c.suffix.lower() in IMAGE_EXTENSIONS)
            child_path = f"{normalized_current}/{f.name}" if normalized_current else f.name
            folders.append({"name": f.name, "image_count": count, "hidden": child_path in hidden_paths})
    return folders


@router.get("/list")
def list_photos(
    path: str = Query("", alias="path"),
    shared: bool = Query(False),
    include_hidden: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if shared:
        ensure_shared_read_access(db, user, path, leaf=False)
    resolved = resolve_user_path(user.username, path, is_shared=shared)
    normalized_current = normalized_relative_path_str(path)
    show_hidden = (not shared and include_hidden) or (shared and user.is_admin)
    hidden_paths = set(load_hidden_paths(db, user.username, shared=shared)) if (not shared or user.is_admin) else set()
    folders = [
        folder
        for folder in _collect_folders(resolved, hidden_paths=hidden_paths, normalized_current=normalized_current)
        if not shared or can_view_shared_child(db, user, f"{normalized_current}/{folder['name']}" if normalized_current else folder["name"])
    ]
    images = [
        image
        for image in _collect_images(resolved, hidden_paths=hidden_paths, normalized_current=normalized_current)
        if not shared or can_view_shared_child(db, user, f"{normalized_current}/{image['name']}" if normalized_current else image["name"])
    ]
    if not shared and not include_hidden:
        folders = [
            folder
            for folder in folders
            if not path_matches_hidden_paths(
                f"{normalized_current}/{folder['name']}" if normalized_current else folder["name"],
                hidden_paths,
            )
        ]
        images = [
            image
            for image in images
            if not path_matches_hidden_paths(
                f"{normalized_current}/{image['name']}" if normalized_current else image["name"],
                hidden_paths,
            )
        ]
    if not show_hidden:
        for folder in folders:
            folder["hidden"] = False
        for image in images:
            image["hidden"] = False
    recalc_folder_counts = (not shared and bool(hidden_paths)) or (shared and not user.is_admin)
    if recalc_folder_counts:
        for folder in folders:
            folder_path = resolved / folder["name"]
            folder_rel_path = f"{normalized_current}/{folder['name']}" if normalized_current else folder["name"]
            folder["image_count"] = sum(
                1
                for child in folder_path.iterdir()
                if child.is_file()
                and child.suffix.lower() in IMAGE_EXTENSIONS
                and (
                    can_view_shared_child(db, user, f"{folder_rel_path}/{child.name}")
                    if shared and not user.is_admin
                    else include_hidden or not path_matches_hidden_paths(f"{folder_rel_path}/{child.name}", hidden_paths)
                )
            )
    return {
        "path": path,
        "folders": folders,
        "images": images,
    }


@router.get("/thumbnail")
def get_thumbnail(
    path: str = Query(...),
    shared: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if shared:
        ensure_shared_read_access(db, user, path, leaf=True)
    resolved = resolve_user_path(user.username, path, is_shared=shared)
    if not resolved.is_file() or resolved.suffix.lower() not in IMAGE_EXTENSIONS:
        raise HTTPException(status_code=404, detail="Image not found")

    thumb = generate_thumbnail(resolved)
    return FileResponse(thumb, media_type="image/webp")


@router.get("/view")
def view_photo(
    path: str = Query(...),
    shared: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if shared:
        ensure_shared_read_access(db, user, path, leaf=True)
    resolved = resolve_user_path(user.username, path, is_shared=shared)
    if not resolved.is_file() or resolved.suffix.lower() not in IMAGE_EXTENSIONS:
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(resolved)
