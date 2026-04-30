from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from config import settings

settings.db_path.parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    f"sqlite:///{settings.db_path}",
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def run_startup_migrations() -> list[str]:
    """Apply lightweight SQLite schema migrations for fields added after initial deployment."""
    actions: list[str] = []

    Base.metadata.create_all(bind=engine)

    with engine.begin() as conn:
        table_info = conn.exec_driver_sql("PRAGMA table_info(users)").fetchall()
        if not table_info:
            return actions

        existing_columns = {row[1] for row in table_info}
        if "storage_used_bytes" not in existing_columns:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN storage_used_bytes INTEGER")
            actions.append("added users.storage_used_bytes")
        if "samba_enabled" not in existing_columns:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN samba_enabled BOOLEAN NOT NULL DEFAULT 0")
            actions.append("added users.samba_enabled")
        if "tailscale_login" not in existing_columns:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN tailscale_login VARCHAR")
            conn.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_tailscale_login ON users(tailscale_login)"
            )
            actions.append("added users.tailscale_login")

        file_index_info = conn.exec_driver_sql("PRAGMA table_info(file_index)").fetchall()
        if file_index_info:
            file_index_columns = {row[1] for row in file_index_info}
            required_columns = {
                "id",
                "scope_key",
                "rel_path",
                "name",
                "size_bytes",
                "mime_type",
                "media_kind",
                "modified_ns",
                "sha256",
                "is_shared",
            }
            if not required_columns.issubset(file_index_columns):
                conn.exec_driver_sql("DROP TABLE file_index")
                Base.metadata.tables["file_index"].create(conn, checkfirst=True)
                actions.append("rebuilt file_index cache table")

        shared_grants_info = conn.exec_driver_sql("PRAGMA table_info(shared_folder_grants)").fetchall()
        if not shared_grants_info:
            Base.metadata.tables["shared_folder_grants"].create(conn, checkfirst=True)
            actions.append("created shared_folder_grants table")

        hidden_paths_info = conn.exec_driver_sql("PRAGMA table_info(hidden_paths)").fetchall()
        if not hidden_paths_info:
            Base.metadata.tables["hidden_paths"].create(conn, checkfirst=True)
            actions.append("created hidden_paths table")

    Base.metadata.create_all(bind=engine)
    return actions


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
