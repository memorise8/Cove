from __future__ import annotations

import shutil
from datetime import UTC, datetime

from config import settings
import models  # noqa: F401
from database import SessionLocal, run_startup_migrations
from models import User
from services.quota import sync_user_storage_usage


def backup_database() -> str | None:
    if not settings.db_path.exists():
        return None
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    backup_path = settings.db_path.with_name(f"{settings.db_path.stem}.bak-{timestamp}{settings.db_path.suffix}")
    shutil.copy2(settings.db_path, backup_path)
    return str(backup_path)


def main() -> int:
    backup_path = backup_database()
    actions = run_startup_migrations()
    usage_synced = 0

    db = SessionLocal()
    try:
        users = db.query(User).order_by(User.id.asc()).all()
        for user in users:
            sync_user_storage_usage(db, user)
            usage_synced += 1
        db.commit()
    finally:
        db.close()

    print(f"database={settings.db_path}")
    if backup_path:
        print(f"backup={backup_path}")
    else:
        print("backup=skipped (database did not exist)")

    if actions:
        print("actions:")
        for action in actions:
            print(f"- {action}")
    else:
        print("actions:\n- no schema changes required")
    print(f"usage_synced={usage_synced}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
