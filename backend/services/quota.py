from sqlalchemy.orm import Session

from models import User
from services.storage import calculate_directory_usage_bytes, get_base_dir


def sync_user_storage_usage(db: Session, user: User) -> int:
    usage = calculate_directory_usage_bytes(get_base_dir(user.username, is_shared=False))
    user.storage_used_bytes = usage
    db.flush()
    return usage


def ensure_user_storage_usage(db: Session, user: User) -> int:
    if user.storage_used_bytes is None:
        return sync_user_storage_usage(db, user)
    return user.storage_used_bytes


def adjust_user_storage_usage(db: Session, user: User, delta: int) -> int:
    current = ensure_user_storage_usage(db, user)
    user.storage_used_bytes = max(0, current + delta)
    db.flush()
    return user.storage_used_bytes
