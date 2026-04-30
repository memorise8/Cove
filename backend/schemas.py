from datetime import datetime
from pydantic import BaseModel


# ── Auth ──
class LoginRequest(BaseModel):
    username: str
    password: str


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    is_admin: bool
    is_active: bool
    created_at: datetime
    storage_quota_mb: int
    storage_used_bytes: int | None = None
    samba_enabled: bool
    samba_username: str
    tailscale_login: str | None = None

    model_config = {"from_attributes": True}


# ── Files ──
class FileItem(BaseModel):
    name: str
    is_dir: bool
    size: int = 0
    mime_type: str | None = None
    modified: float = 0
    hidden: bool = False


class FileListResponse(BaseModel):
    path: str
    items: list[FileItem]


class RenameRequest(BaseModel):
    path: str
    new_name: str


class MoveRequest(BaseModel):
    src: str
    dst: str


class MkdirRequest(BaseModel):
    path: str


class HiddenPathUpdate(BaseModel):
    path: str
    hidden: bool


# ── Admin ──
class UserCreate(BaseModel):
    username: str
    display_name: str
    password: str
    is_admin: bool = False
    storage_quota_mb: int = 10240
    tailscale_login: str | None = None


# ── Share Links ──
class ShareLinkCreate(BaseModel):
    path: str
    shared: bool = False
    expires_minutes: int | None = None  # None = no expiry


class ShareLinkOut(BaseModel):
    id: int
    token: str
    file_path: str
    is_shared: bool
    expires_at: datetime | None
    download_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


class UserUpdate(BaseModel):
    display_name: str | None = None
    is_admin: bool | None = None
    is_active: bool | None = None
    storage_quota_mb: int | None = None
    password: str | None = None
    # 빈 문자열은 "tailscale 매핑 해제"로 처리. None(=요청에 미포함)은 변경 없음.
    tailscale_login: str | None = None


class ActivityOut(BaseModel):
    id: int
    username: str
    action: str
    target_path: str | None
    timestamp: datetime


class SharedGrantCreate(BaseModel):
    user_id: int
    path_prefix: str


class SharedGrantOut(BaseModel):
    id: int
    user_id: int
    username: str
    path_prefix: str
    created_at: datetime


class FileIndexRebuildOut(BaseModel):
    scopes_rebuilt: int
    files_indexed: int


class SambaPasswordUpdate(BaseModel):
    password: str
