import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

MODULE_NAMES = {"main", "config", "database", "models", "auth", "dependencies", "schemas"}
MODULE_PREFIXES = ("routers", "services")


def purge_backend_modules() -> None:
    for name in list(sys.modules):
        if name in MODULE_NAMES or name.startswith(MODULE_PREFIXES):
            sys.modules.pop(name, None)


class SambaAdminTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.env_updates = {
            "NAS_STORAGE_DIR": str(root / "storage"),
            "NAS_DB_PATH": str(root / "data" / "nas.db"),
            "NAS_THUMBNAILS_DIR": str(root / "thumbnails"),
            "NAS_JWT_SECRET": "test-secret",
            "NAS_ADMIN_USERNAME": "admin",
            "NAS_ADMIN_PASSWORD": "admin",
            "NAS_COOKIE_SECURE": "false",
        }
        self.previous_env = {key: os.environ.get(key) for key in self.env_updates}
        os.environ.update(self.env_updates)
        purge_backend_modules()
        self.main = importlib.import_module("main")
        self.client = TestClient(self.main.app)
        self.client.headers.update({"X-Requested-With": "XMLHttpRequest"})

    def tearDown(self) -> None:
        self.client.close()
        purge_backend_modules()
        for key, value in self.previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmpdir.cleanup()

    def login(self, username: str, password: str = "pw") -> None:
        response = self.client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(response.status_code, 200, response.text)

    def create_user(self, username: str, password: str = "pw") -> dict:
        self.login("admin", "admin")
        response = self.client.post(
            "/api/admin/users",
            json={
                "username": username,
                "display_name": username,
                "password": password,
                "is_admin": False,
                "storage_quota_mb": 10240,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_enable_samba_marks_user_enabled(self) -> None:
        user = self.create_user("alice")
        self.login("admin", "admin")

        with patch("routers.admin.samba_service.enable_samba_for_user") as enable_mock:
            response = self.client.post(f"/api/admin/users/{user['id']}/samba/enable", json={"password": "secret123"})

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertTrue(payload["samba_enabled"])
        self.assertEqual(payload["samba_username"], f"nasu{user['id']}_alice")
        enable_mock.assert_called_once()

    def test_reset_samba_password_requires_enabled_account(self) -> None:
        user = self.create_user("alice")
        self.login("admin", "admin")

        response = self.client.post(f"/api/admin/users/{user['id']}/samba/password", json={"password": "secret123"})
        self.assertEqual(response.status_code, 400, response.text)

    def test_disabling_user_turns_off_samba(self) -> None:
        user = self.create_user("alice")
        self.login("admin", "admin")

        with patch("routers.admin.samba_service.enable_samba_for_user"):
            enable_response = self.client.post(f"/api/admin/users/{user['id']}/samba/enable", json={"password": "secret123"})
        self.assertEqual(enable_response.status_code, 200, enable_response.text)

        with patch("routers.admin.samba_service.disable_samba_for_user") as disable_mock:
            response = self.client.put(f"/api/admin/users/{user['id']}", json={"is_active": False})

        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["samba_enabled"])
        self.assertFalse(response.json()["is_active"])
        disable_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
