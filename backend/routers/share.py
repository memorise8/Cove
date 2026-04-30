import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from dependencies import get_current_user
from models import ActivityLog, ShareLink, User
from schemas import ShareLinkCreate, ShareLinkOut
from services.access_control import ensure_shared_read_access
from services.storage import resolve_user_path
from services.visibility import is_hidden_path

router = APIRouter(prefix="/api/share", tags=["share"])


@router.get("/public-url")
def get_public_url(user: User = Depends(get_current_user)):
    return {"public_url": settings.public_url}


@router.post("", response_model=ShareLinkOut)
def create_share_link(
    body: ShareLinkCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.expires_minutes is not None and body.expires_minutes <= 0:
        raise HTTPException(status_code=400, detail="Share expiry must be greater than zero")
    if body.shared and not user.is_admin:
        ensure_shared_read_access(db, user, body.path, leaf=True)
        raise HTTPException(status_code=403, detail="Admin required to share files from shared storage")
    if body.shared and is_hidden_path(db, user.username, body.path, shared=True):
        raise HTTPException(status_code=400, detail="Hidden shared files cannot be shared")

    # Verify file exists
    resolved = resolve_user_path(user.username, body.path, is_shared=body.shared)
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    expires_at = None
    if body.expires_minutes:
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=body.expires_minutes)

    link = ShareLink(
        token=secrets.token_urlsafe(32),
        owner_id=user.id,
        file_path=body.path,
        is_shared=body.shared,
        expires_at=expires_at,
    )
    db.add(link)
    db.add(ActivityLog(user_id=user.id, action="share_create", target_path=body.path))
    db.commit()
    db.refresh(link)
    return link


@router.get("/my", response_model=list[ShareLinkOut])
def list_my_links(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(ShareLink).filter(ShareLink.owner_id == user.id).order_by(ShareLink.id.desc()).all()


@router.delete("/{link_id}")
def delete_share_link(
    link_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    link = db.query(ShareLink).filter(ShareLink.id == link_id, ShareLink.owner_id == user.id).first()
    if not link:
        raise HTTPException(status_code=404, detail="Link not found")
    db.delete(link)
    db.add(ActivityLog(user_id=user.id, action="share_delete", target_path=link.file_path))
    db.commit()
    return {"detail": "Deleted"}


# Public endpoint — no auth required
@router.get("/d/{token}")
def download_shared(
    token: str,
    db: Session = Depends(get_db),
):
    link = db.query(ShareLink).filter(ShareLink.token == token).first()
    if not link:
        raise HTTPException(status_code=404, detail="Link not found or expired")

    # Check expiry
    if link.expires_at:
        now = datetime.now(timezone.utc)
        expires = link.expires_at.replace(tzinfo=timezone.utc) if link.expires_at.tzinfo is None else link.expires_at
        if now > expires:
            raise HTTPException(status_code=410, detail="Link expired")

    # Resolve file path using owner's username
    owner = link.owner
    resolved = resolve_user_path(owner.username, link.file_path, is_shared=link.is_shared)
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="File no longer exists")
    if link.is_shared and is_hidden_path(db, owner.username, link.file_path, shared=True):
        raise HTTPException(status_code=404, detail="File no longer exists")

    link.download_count += 1
    db.commit()

    return FileResponse(resolved, filename=resolved.name)
