"""Path resolution with traversal-attack prevention."""

import os
from pathlib import Path, PurePosixPath

from fastapi import HTTPException, status

from config import settings


def validate_entry_name(name: str) -> str:
    if not name or not name.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid name")
    if name in {".", ".."}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid name")
    if name.startswith("."):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Hidden names are not allowed")
    if "/" in name or "\\" in name or "\x00" in name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid name")
    if any(ord(ch) < 32 for ch in name):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid name")
    return name


def normalize_relative_path(rel_path: str) -> Path:
    normalized = (rel_path or "").replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Absolute paths are not allowed")

    safe_parts: list[str] = []
    for part in pure.parts:
        if part in {"", "."}:
            continue
        if part == "..":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid path")
        if "\x00" in part:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid path")
        if part.startswith("."):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Hidden paths are not allowed")
        safe_parts.append(part)
    return Path(*safe_parts)


def resolve_user_path(username: str, rel_path: str, is_shared: bool = False) -> Path:
    """Resolve a user-relative path to an absolute path, preventing traversal attacks.

    Returns the resolved absolute path guaranteed to be inside the allowed base directory.
    """
    if is_shared:
        base = settings.shared_dir
    else:
        base = settings.users_dir / username

    base.mkdir(parents=True, exist_ok=True)
    base_resolved = base.resolve()
    resolved = (base_resolved / normalize_relative_path(rel_path)).resolve()

    # Ensure resolved path is still within base
    try:
        resolved.relative_to(base_resolved)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Path traversal detected")

    return resolved


def get_base_dir(username: str, is_shared: bool = False) -> Path:
    if is_shared:
        base = settings.shared_dir
    else:
        base = settings.users_dir / username
    base.mkdir(parents=True, exist_ok=True)
    return base


def calculate_directory_usage_bytes(base: Path) -> int:
    """Calculate the total size of regular files below a directory without following symlinks."""
    if not base.exists():
        return 0

    total = 0
    stack = [base]
    while stack:
        current = stack.pop()
        with os.scandir(current) as entries:
            for entry in entries:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(Path(entry.path))
                    elif entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size
                except FileNotFoundError:
                    continue
    return total


def path_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_symlink():
        return 0
    if path.is_file():
        return path.stat().st_size
    if path.is_dir():
        return calculate_directory_usage_bytes(path)
    return 0


def user_quota_bytes(storage_quota_mb: int) -> int | None:
    if storage_quota_mb <= 0:
        return None
    return storage_quota_mb * 1024 * 1024


def normalized_relative_path_str(rel_path: str) -> str:
    normalized = normalize_relative_path(rel_path)
    return normalized.as_posix() if normalized.parts else ""
