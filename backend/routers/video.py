from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user
from models import User
from services.access_control import can_view_shared_child, ensure_shared_read_access
from services.file_index import list_indexed_video_browser
from services.storage import resolve_user_path
from services.streaming import ffmpeg_transcode_response, ranged_file_response
from services.visibility import load_hidden_paths

router = APIRouter(prefix="/api/video", tags=["video"])
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".webm", ".mov", ".m4v", ".wmv"}
TRANSCODE_EXTENSIONS = {".mkv", ".wmv", ".avi"}


@router.get("/list")
def list_videos(
    path: str = Query("", alias="path"),
    shared: bool = Query(False),
    include_hidden: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if shared:
        ensure_shared_read_access(db, user, path, leaf=False)
    hidden_paths = set(load_hidden_paths(db, user.username, shared=shared)) if (not shared or user.is_admin) else set()
    payload, changed = list_indexed_video_browser(
        db,
        user.username,
        path,
        shared=shared,
        hidden_paths=hidden_paths,
        include_hidden=include_hidden or shared,
    )
    if changed:
        db.commit()
    if shared:
        payload["folders"] = [folder for folder in payload["folders"] if can_view_shared_child(db, user, folder["path"])]
        payload["videos"] = [video for video in payload["videos"] if can_view_shared_child(db, user, video["path"])]
    return {**payload, "shared": shared}


@router.get("/stream")
def stream_video(
    request: Request,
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
    if resolved.suffix.lower() not in VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Not a video file")

    return ranged_file_response(resolved, request)


@router.get("/transcode")
def transcode_video(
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
    if resolved.suffix.lower() not in VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Not a video file")
    if resolved.suffix.lower() not in TRANSCODE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Transcoding is only used for unsupported browser formats")

    return ffmpeg_transcode_response(resolved)
