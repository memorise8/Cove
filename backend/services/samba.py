from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi import HTTPException

from config import settings
from models import User
from samba_utils import build_samba_username

SAMBA_HELPER_PATH = Path("/usr/local/sbin/family-nas-samba-admin")


def samba_username_for_user(user: User) -> str:
    return build_samba_username(user.id, user.username)


def samba_home_for_user(user: User) -> Path:
    return settings.users_dir / user.username


def _run_helper(*args: str) -> None:
    try:
        result = subprocess.run(
            ["sudo", "-n", str(SAMBA_HELPER_PATH), *args],
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail="Samba helper is not installed") from exc
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.strip() or exc.stdout.strip() or "Samba helper command failed"
        raise HTTPException(status_code=500, detail=detail) from exc

    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "Samba helper command failed"
        raise HTTPException(status_code=500, detail=detail)


def ensure_samba_config() -> None:
    _run_helper("install-config", settings.samba_force_user, str(settings.users_dir))


def enable_samba_for_user(user: User, password: str) -> None:
    if not password:
        raise HTTPException(status_code=400, detail="Samba password cannot be empty")

    ensure_samba_config()
    _run_helper(
        "enable-user",
        samba_username_for_user(user),
        str(samba_home_for_user(user)),
        f"Family NAS Samba for {user.username}",
        password,
        settings.samba_force_user,
    )


def disable_samba_for_user(user: User) -> None:
    ensure_samba_config()
    _run_helper("disable-user", samba_username_for_user(user))


def set_samba_password(user: User, password: str) -> None:
    if not password:
        raise HTTPException(status_code=400, detail="Samba password cannot be empty")

    ensure_samba_config()
    _run_helper("set-password", samba_username_for_user(user), password)
