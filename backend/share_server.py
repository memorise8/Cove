"""Minimal public server — only serves share download links on port 45610."""

from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from models import ShareLink
from services.storage import resolve_user_path

app = FastAPI(title="Family NAS Share", docs_url=None, redoc_url=None)


@app.get("/api/share/d/{token}")
def download_shared(token: str, db: Session = Depends(get_db)):
    link = db.query(ShareLink).filter(ShareLink.token == token).first()
    if not link:
        raise HTTPException(status_code=404, detail="Link not found or expired")

    if link.expires_at:
        now = datetime.now(timezone.utc)
        expires = link.expires_at.replace(tzinfo=timezone.utc) if link.expires_at.tzinfo is None else link.expires_at
        if now > expires:
            raise HTTPException(status_code=410, detail="Link expired")

    owner = link.owner
    resolved = resolve_user_path(owner.username, link.file_path, is_shared=link.is_shared)
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="File no longer exists")

    link.download_count += 1
    db.commit()

    return FileResponse(resolved, filename=resolved.name)


# Block everything else
@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def catch_all(full_path: str):
    raise HTTPException(status_code=403, detail="Access denied")
