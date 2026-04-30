from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from config import settings
from database import Base, engine, run_startup_migrations
from models import User
from auth import hash_password
from database import SessionLocal

app = FastAPI(title="Family NAS", version="1.0.0")

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.method in UNSAFE_METHODS:
        requested_with = request.headers.get("X-Requested-With")
        authorization = request.headers.get("Authorization", "")
        if requested_with != "XMLHttpRequest" and not authorization.startswith("Bearer "):
            return JSONResponse(
                status_code=403,
                content={"detail": "Cross-site form submissions are not allowed"},
            )

    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
        "font-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'",
    )
    if request.url.path.startswith("/api/auth"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response

# Create tables / migrate schema
run_startup_migrations()

# Bootstrap admin user
def bootstrap_admin():
    db = SessionLocal()
    try:
        if not db.query(User).filter(User.username == settings.admin_username).first():
            admin = User(
                username=settings.admin_username,
                display_name="관리자",
                hashed_password=hash_password(settings.admin_password),
                is_admin=True,
                storage_quota_mb=0,
                storage_used_bytes=0,
            )
            db.add(admin)
            db.commit()
    finally:
        db.close()

bootstrap_admin()

# Ensure storage dirs exist
settings.shared_dir.mkdir(parents=True, exist_ok=True)
settings.users_dir.mkdir(parents=True, exist_ok=True)
settings.thumbnails_dir.mkdir(parents=True, exist_ok=True)

# Register routers
from routers import auth as auth_router
from routers import files as files_router
from routers import video as video_router
from routers import photos as photos_router
from routers import admin as admin_router
from routers import share as share_router
from routers import duplicates as duplicates_router

# Wire up rate limiter from auth router
app.state.limiter = auth_router.limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.include_router(auth_router.router)
app.include_router(files_router.router)
app.include_router(video_router.router)
app.include_router(photos_router.router)
app.include_router(admin_router.router)
app.include_router(share_router.router)
app.include_router(duplicates_router.router)

# Serve frontend static files in production
frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if frontend_dist.is_dir():
    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        # Serve index.html for all non-API routes (SPA routing)
        file_path = frontend_dist / full_path
        if file_path.is_file():
            return FileResponse(file_path)
        return FileResponse(frontend_dist / "index.html")
