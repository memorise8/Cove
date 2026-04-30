from pathlib import Path
import getpass

from pydantic import model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # JWT
    jwt_secret: str = "CHANGE-ME-in-production-use-openssl-rand-hex-32"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440  # 24 hours
    auth_cookie_name: str = "nas_session"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"

    # Paths
    base_dir: Path = Path(__file__).resolve().parent.parent
    storage_dir: Path = Path("/nas")
    shared_dir: Path | None = None
    users_dir: Path | None = None
    thumbnails_dir: Path | None = None
    db_path: Path | None = None

    # Share
    share_port: int = 45610
    public_url: str = ""  # e.g. "http://1.2.3.4:45610" — set in .env

    # Samba
    samba_force_user: str = getpass.getuser()

    # Upload
    max_upload_size_mb: int = 4096

    # Admin bootstrap
    admin_username: str = "admin"
    admin_password: str = "admin"  # Change on first login

    # Tailscale identity passthrough
    # 헤더 기반 자동 로그인. 켜기 전에 백엔드 8000 포트가 호스트로 노출되지 않는지
    # 반드시 확인할 것 (Docker compose의 network_mode=service:tailscale 구성이 이 조건을 보장).
    tailscale_auth_enabled: bool = False
    tailscale_login_header: str = "Tailscale-User-Login"

    model_config = {"env_file": ".env", "env_prefix": "NAS_"}

    @model_validator(mode="after")
    def populate_derived_paths(self):
        if self.shared_dir is None:
            self.shared_dir = self.storage_dir / "shared"
        if self.users_dir is None:
            self.users_dir = self.storage_dir / "users"
        if self.thumbnails_dir is None:
            self.thumbnails_dir = self.base_dir / "thumbnails"
        if self.db_path is None:
            self.db_path = self.base_dir / "data" / "nas.db"
        return self


settings = Settings()
