from fastapi import Cookie, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from config import settings
from auth import decode_access_token
from database import get_db
from models import User

bearer_scheme = HTTPBearer(auto_error=False)


def _user_from_tailscale_header(request: Request, db: Session) -> User | None:
    """Tailscale Serve가 부착한 신원 헤더로 사용자 조회. 켜져 있을 때만 동작."""
    if not settings.tailscale_auth_enabled:
        return None
    ts_login = request.headers.get(settings.tailscale_login_header)
    if not ts_login:
        return None
    return (
        db.query(User)
        .filter(User.tailscale_login == ts_login, User.is_active.is_(True))
        .first()
    )


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session_token: str | None = Cookie(None, alias=settings.auth_cookie_name),
    db: Session = Depends(get_db),
) -> User:
    """JWT(쿠키/Bearer) 우선, 없으면 Tailscale 신원 헤더로 폴백."""
    raw_token: str | None = None
    if credentials:
        raw_token = credentials.credentials
    elif session_token:
        raw_token = session_token

    if raw_token:
        payload = decode_access_token(raw_token)
        if not payload or "sub" not in payload:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
        user = db.query(User).filter(User.username == payload["sub"]).first()
        if not user or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
        return user

    user = _user_from_tailscale_header(request, db)
    if user:
        return user

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin required")
    return user
