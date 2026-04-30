from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

from auth import clear_auth_cookie, create_access_token, hash_password, set_auth_cookie, verify_password
from config import settings
from database import get_db
from dependencies import get_current_user
from models import ActivityLog, User
from schemas import LoginRequest, PasswordChange, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])
limiter = Limiter(key_func=get_remote_address)


@router.post("/login", response_model=UserOut)
@limiter.limit("5/minute")
def login(request: Request, body: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == body.username).first()
    if not user or not verify_password(body.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    db.add(ActivityLog(user_id=user.id, action="login"))
    db.commit()

    response = JSONResponse(
        content=UserOut.model_validate(user).model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )
    set_auth_cookie(response, create_access_token({"sub": user.username}))
    return response


@router.post("/tailscale", response_model=UserOut)
@limiter.limit("10/minute")
def tailscale_login(request: Request, db: Session = Depends(get_db)):
    """Tailscale Serve가 부착한 신원 헤더로 자동 로그인.

    헤더는 사이드카(tailscale 컨테이너)가 검증해서 부착하므로,
    백엔드 8000 포트가 호스트로 노출되지 않은 경우에만 안전하다
    (compose의 network_mode=service:tailscale 가 이 조건을 강제).
    """
    if not settings.tailscale_auth_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tailscale auth disabled")

    ts_login = request.headers.get(settings.tailscale_login_header)
    if not ts_login:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tailscale identity header missing")

    user = (
        db.query(User)
        .filter(User.tailscale_login == ts_login, User.is_active.is_(True))
        .first()
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tailscale 신원이 등록되어 있지 않습니다. 관리자에게 사용자 등록을 요청하세요.",
        )

    db.add(ActivityLog(user_id=user.id, action="login_tailscale"))
    db.commit()

    response = JSONResponse(
        content=UserOut.model_validate(user).model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )
    set_auth_cookie(response, create_access_token({"sub": user.username}))
    return response


@router.post("/logout")
def logout():
    response = JSONResponse(content={"detail": "Logged out"}, headers={"Cache-Control": "no-store"})
    clear_auth_cookie(response)
    return response


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.put("/password")
def change_password(
    body: PasswordChange,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(body.current_password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password incorrect")
    user.hashed_password = hash_password(body.new_password)
    db.add(ActivityLog(user_id=user.id, action="password_change"))
    db.commit()
    response = JSONResponse(content={"detail": "Password changed"}, headers={"Cache-Control": "no-store"})
    set_auth_cookie(response, create_access_token({"sub": user.username}))
    return response
