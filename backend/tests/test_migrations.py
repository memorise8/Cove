import importlib
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

MODULE_NAMES = {"main", "config", "database", "models", "auth", "dependencies", "schemas", "migrate"}
MODULE_PREFIXES = ("routers", "services")


def purge_backend_modules() -> None:
    for name in list(sys.modules):
        if name in MODULE_NAMES or name.startswith(MODULE_PREFIXES):
            sys.modules.pop(name, None)


class MigrationTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.db_path = root / "data" / "nas.db"
        self.env_updates = {
            "NAS_STORAGE_DIR": str(root / "storage"),
            "NAS_DB_PATH": str(self.db_path),
            "NAS_THUMBNAILS_DIR": str(root / "thumbnails"),
            "NAS_JWT_SECRET": "test-secret",
            "NAS_ADMIN_USERNAME": "admin",
            "NAS_ADMIN_PASSWORD": "admin",
            "NAS_COOKIE_SECURE": "false",
        }
        self.previous_env = {key: os.environ.get(key) for key in self.env_updates}
        os.environ.update(self.env_updates)

    def tearDown(self) -> None:
        purge_backend_modules()
        for key, value in self.previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmpdir.cleanup()

    def test_run_startup_migrations_upgrades_legacy_schema(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        try:
            conn.executescript(
                """
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username VARCHAR NOT NULL UNIQUE,
                    display_name VARCHAR NOT NULL,
                    hashed_password VARCHAR NOT NULL,
                    is_admin BOOLEAN NOT NULL DEFAULT 0,
                    is_active BOOLEAN NOT NULL DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    storage_quota_mb INTEGER NOT NULL DEFAULT 10240
                );

                CREATE TABLE file_index (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id INTEGER NOT NULL,
                    rel_path TEXT NOT NULL,
                    name TEXT NOT NULL,
                    size_bytes INTEGER,
                    mime_type VARCHAR,
                    is_shared BOOLEAN NOT NULL DEFAULT 0
                );
                """
            )
            conn.commit()
        finally:
            conn.close()

        purge_backend_modules()
        importlib.import_module("models")
        database = importlib.import_module("database")
        actions = database.run_startup_migrations()

        self.assertIn("added users.storage_used_bytes", actions)
        self.assertIn("rebuilt file_index cache table", actions)
        self.assertIn("added users.samba_enabled", actions)

        conn = sqlite3.connect(self.db_path)
        try:
            users_columns = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
            file_index_columns = {row[1] for row in conn.execute("PRAGMA table_info(file_index)").fetchall()}
            shared_grants_columns = {row[1] for row in conn.execute("PRAGMA table_info(shared_folder_grants)").fetchall()}
            hidden_paths_columns = {row[1] for row in conn.execute("PRAGMA table_info(hidden_paths)").fetchall()}
        finally:
            conn.close()

        self.assertIn("storage_used_bytes", users_columns)
        self.assertIn("samba_enabled", users_columns)
        self.assertEqual(
            file_index_columns,
            {"id", "scope_key", "rel_path", "name", "size_bytes", "mime_type", "media_kind", "modified_ns", "sha256", "is_shared"},
        )
        self.assertEqual(shared_grants_columns, {"id", "user_id", "path_prefix", "created_at"})
        self.assertEqual(hidden_paths_columns, {"id", "scope_key", "rel_path", "hidden_by_user_id", "created_at"})


if __name__ == "__main__":
    unittest.main()
