import importlib
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from fastapi.responses import Response

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

MODULE_NAMES = {"main", "config", "database", "models", "auth", "dependencies", "schemas"}
MODULE_PREFIXES = ("routers", "services")


def purge_backend_modules() -> None:
    for name in list(sys.modules):
        if name in MODULE_NAMES or name.startswith(MODULE_PREFIXES):
            sys.modules.pop(name, None)


class SecurityTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.storage_root = root / "storage"
        self.env_updates = {
            "NAS_STORAGE_DIR": str(self.storage_root),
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

    def create_user(self, username: str, password: str = "pw", quota_mb: int = 10, is_admin: bool = False) -> dict:
        self.login("admin", "admin")
        response = self.client.post(
            "/api/admin/users",
            json={
                "username": username,
                "display_name": username,
                "password": password,
                "is_admin": is_admin,
                "storage_quota_mb": quota_mb,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_rejects_path_traversal(self) -> None:
        self.login("admin", "admin")
        response = self.client.post("/api/files/mkdir", params={"shared": False}, json={"path": "../escape"})
        self.assertEqual(response.status_code, 400)

    def test_private_quota_blocks_large_upload(self) -> None:
        self.create_user("alice", quota_mb=1)
        self.login("alice")

        file_name = f"big-{uuid.uuid4().hex}.bin"
        payload = b"x" * (1024 * 1024 + 1)
        response = self.client.post("/api/files/upload", files={"file": (file_name, payload, "application/octet-stream")})
        self.assertEqual(response.status_code, 413, response.text)
        self.assertIn("quota", response.json()["detail"].lower())

        listing = self.client.get("/api/files/list")
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertNotIn(file_name, [item["name"] for item in listing.json()["items"]])

    def test_upload_accepts_relative_folder_paths(self) -> None:
        self.create_user("alice", quota_mb=10)
        self.login("alice")

        response = self.client.post(
            "/api/files/upload",
            data={"relative_path": "albums/trip/photo.jpg"},
            files={"file": ("photo.jpg", b"jpeg-data", "image/jpeg")},
        )
        self.assertEqual(response.status_code, 200, response.text)

        root_listing = self.client.get("/api/files/list")
        self.assertEqual(root_listing.status_code, 200, root_listing.text)
        self.assertEqual([item["name"] for item in root_listing.json()["items"]], ["albums"])

        nested_listing = self.client.get("/api/files/list", params={"path": "albums/trip"})
        self.assertEqual(nested_listing.status_code, 200, nested_listing.text)
        self.assertEqual([item["name"] for item in nested_listing.json()["items"]], ["photo.jpg"])

    def test_upload_rejects_relative_path_traversal(self) -> None:
        self.create_user("alice", quota_mb=10)
        self.login("alice")

        response = self.client.post(
            "/api/files/upload",
            data={"relative_path": "../escape.txt"},
            files={"file": ("escape.txt", b"oops", "text/plain")},
        )
        self.assertEqual(response.status_code, 400, response.text)

    def test_admin_private_upload_ignores_quota(self) -> None:
        created = self.create_user("alice", quota_mb=1, is_admin=True)
        self.assertEqual(created["storage_quota_mb"], 0)

        self.login("alice")

        payload = b"x" * (1024 * 1024 + 1)
        response = self.client.post("/api/files/upload", files={"file": ("big.bin", payload, "application/octet-stream")})
        self.assertEqual(response.status_code, 200, response.text)

        self.login("admin", "admin")
        users_response = self.client.get("/api/admin/users")
        self.assertEqual(users_response.status_code, 200, users_response.text)
        alice = next(user for user in users_response.json() if user["username"] == "alice")
        self.assertTrue(alice["is_admin"])
        self.assertEqual(alice["storage_quota_mb"], 0)

    def test_shared_storage_write_requires_admin(self) -> None:
        self.create_user("alice")
        self.login("alice")

        response = self.client.post("/api/files/mkdir", params={"shared": True}, json={"path": "team"})
        self.assertEqual(response.status_code, 403, response.text)

    def test_storage_usage_cache_tracks_private_file_changes(self) -> None:
        self.create_user("alice")
        self.login("alice")

        response = self.client.post(
            "/api/files/upload",
            files={"file": ("note.txt", b"hello", "text/plain")},
        )
        self.assertEqual(response.status_code, 200, response.text)

        self.login("admin", "admin")
        users_response = self.client.get("/api/admin/users")
        self.assertEqual(users_response.status_code, 200, users_response.text)
        alice = next(user for user in users_response.json() if user["username"] == "alice")
        self.assertEqual(alice["storage_used_bytes"], 5)

        self.login("alice")
        delete_response = self.client.delete("/api/files/delete", params={"path": "note.txt"})
        self.assertEqual(delete_response.status_code, 200, delete_response.text)

        self.login("admin", "admin")
        users_response = self.client.get("/api/admin/users")
        self.assertEqual(users_response.status_code, 200, users_response.text)
        alice = next(user for user in users_response.json() if user["username"] == "alice")
        self.assertEqual(alice["storage_used_bytes"], 0)

    def test_shared_storage_read_allowed_but_public_share_requires_admin(self) -> None:
        self.create_user("alice")
        folder_name = f"team-{uuid.uuid4().hex[:8]}"
        self.login("admin", "admin")
        response = self.client.post("/api/files/mkdir", params={"shared": True}, json={"path": folder_name})
        self.assertEqual(response.status_code, 200, response.text)
        response = self.client.post(
            "/api/files/upload",
            params={"shared": True, "path": folder_name},
            files={"file": ("hello.txt", b"hello", "text/plain")},
        )
        self.assertEqual(response.status_code, 200, response.text)

        self.login("alice")
        listing = self.client.get("/api/files/list", params={"shared": True, "path": folder_name})
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertEqual([item["name"] for item in listing.json()["items"]], ["hello.txt"])

        share_response = self.client.post(
            "/api/share",
            json={"path": f"{folder_name}/hello.txt", "shared": True, "expires_minutes": 5},
        )
        self.assertEqual(share_response.status_code, 403, share_response.text)

    def test_duplicate_scan_tracks_move_and_extension_changes(self) -> None:
        self.create_user("alice")
        self.login("alice")

        first = self.client.post("/api/files/upload", files={"file": ("one.jpg", b"same-data", "image/jpeg")})
        second = self.client.post("/api/files/upload", files={"file": ("two.jpg", b"same-data", "image/jpeg")})
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)

        scan_response = self.client.get("/api/duplicates/scan")
        self.assertEqual(scan_response.status_code, 200, scan_response.text)
        self.assertEqual(scan_response.json()["total_groups"], 1)
        self.assertCountEqual(
            [row["path"] for row in scan_response.json()["duplicates"][0]["files"]],
            ["one.jpg", "two.jpg"],
        )

        mkdir_response = self.client.post("/api/files/mkdir", json={"path": "album"})
        self.assertEqual(mkdir_response.status_code, 200, mkdir_response.text)
        move_response = self.client.post("/api/files/move", json={"src": "two.jpg", "dst": "album"})
        self.assertEqual(move_response.status_code, 200, move_response.text)

        scan_after_move = self.client.get("/api/duplicates/scan")
        self.assertEqual(scan_after_move.status_code, 200, scan_after_move.text)
        self.assertEqual(scan_after_move.json()["total_groups"], 1)
        self.assertCountEqual(
            [row["path"] for row in scan_after_move.json()["duplicates"][0]["files"]],
            ["one.jpg", "album/two.jpg"],
        )

        rename_response = self.client.put("/api/files/rename", json={"path": "one.jpg", "new_name": "one.txt"})
        self.assertEqual(rename_response.status_code, 200, rename_response.text)

        final_scan = self.client.get("/api/duplicates/scan")
        self.assertEqual(final_scan.status_code, 200, final_scan.text)
        self.assertEqual(final_scan.json()["total_groups"], 0)

    def test_shared_grants_limit_visibility_when_acl_exists(self) -> None:
        self.create_user("alice")
        self.create_user("bob")
        visible_folder = f"alpha-{uuid.uuid4().hex[:6]}"
        hidden_folder = f"beta-{uuid.uuid4().hex[:6]}"

        self.login("admin", "admin")
        self.client.post("/api/files/mkdir", params={"shared": True}, json={"path": visible_folder})
        self.client.post("/api/files/mkdir", params={"shared": True}, json={"path": hidden_folder})
        self.client.post(
            "/api/files/upload",
            params={"shared": True, "path": visible_folder},
            files={"file": ("allowed.txt", b"ok", "text/plain")},
        )
        self.client.post(
            "/api/files/upload",
            params={"shared": True, "path": hidden_folder},
            files={"file": ("blocked.txt", b"no", "text/plain")},
        )
        users_response = self.client.get("/api/admin/users")
        alice_id = next(user["id"] for user in users_response.json() if user["username"] == "alice")
        grant_response = self.client.post("/api/admin/shared-grants", json={"user_id": alice_id, "path_prefix": visible_folder})
        self.assertEqual(grant_response.status_code, 201, grant_response.text)

        self.login("alice")
        root_listing = self.client.get("/api/files/list", params={"shared": True})
        self.assertEqual(root_listing.status_code, 200, root_listing.text)
        self.assertEqual([item["name"] for item in root_listing.json()["items"]], [visible_folder])

        allowed = self.client.get("/api/files/download", params={"shared": True, "path": f"{visible_folder}/allowed.txt"})
        self.assertEqual(allowed.status_code, 200, allowed.text)

        denied = self.client.get("/api/files/download", params={"shared": True, "path": f"{hidden_folder}/blocked.txt"})
        self.assertEqual(denied.status_code, 403, denied.text)

        self.login("bob")
        empty_listing = self.client.get("/api/files/list", params={"shared": True})
        self.assertEqual(empty_listing.status_code, 200, empty_listing.text)
        self.assertEqual(empty_listing.json()["items"], [])

    def test_admin_can_hide_shared_file_from_non_admins(self) -> None:
        self.create_user("alice")
        folder_name = f"hidden-{uuid.uuid4().hex[:8]}"

        self.login("admin", "admin")
        mkdir_response = self.client.post("/api/files/mkdir", params={"shared": True}, json={"path": folder_name})
        self.assertEqual(mkdir_response.status_code, 200, mkdir_response.text)
        upload_response = self.client.post(
            "/api/files/upload",
            params={"shared": True, "path": folder_name},
            files={"file": ("secret.txt", b"secret", "text/plain")},
        )
        self.assertEqual(upload_response.status_code, 200, upload_response.text)

        hide_response = self.client.post(
            "/api/files/hidden",
            params={"shared": True},
            json={"path": f"{folder_name}/secret.txt", "hidden": True},
        )
        self.assertEqual(hide_response.status_code, 200, hide_response.text)

        admin_listing = self.client.get("/api/files/list", params={"shared": True, "path": folder_name})
        self.assertEqual(admin_listing.status_code, 200, admin_listing.text)
        self.assertEqual(admin_listing.json()["items"][0]["hidden"], True)

        share_response = self.client.post(
            "/api/share",
            json={"path": f"{folder_name}/secret.txt", "shared": True, "expires_minutes": 5},
        )
        self.assertEqual(share_response.status_code, 400, share_response.text)

        self.login("alice")
        listing = self.client.get("/api/files/list", params={"shared": True, "path": folder_name})
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertEqual(listing.json()["items"], [])

        download_response = self.client.get(
            "/api/files/download",
            params={"shared": True, "path": f"{folder_name}/secret.txt"},
        )
        self.assertEqual(download_response.status_code, 404, download_response.text)

        self.login("admin", "admin")
        unhide_response = self.client.post(
            "/api/files/hidden",
            params={"shared": True},
            json={"path": f"{folder_name}/secret.txt", "hidden": False},
        )
        self.assertEqual(unhide_response.status_code, 200, unhide_response.text)

        self.login("alice")
        listing = self.client.get("/api/files/list", params={"shared": True, "path": folder_name})
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertEqual([item["name"] for item in listing.json()["items"]], ["secret.txt"])

    def test_private_hidden_items_are_filtered_until_requested(self) -> None:
        self.create_user("alice")
        self.login("alice")

        self.assertEqual(
            self.client.post("/api/files/upload", files={"file": ("note.txt", b"secret", "text/plain")}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/api/files/upload", files={"file": ("photo.jpg", b"jpeg-data", "image/jpeg")}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/api/files/upload", files={"file": ("clip.mp4", b"video-data", "video/mp4")}).status_code,
            200,
        )

        hide_note = self.client.post("/api/files/hidden", json={"path": "note.txt", "hidden": True})
        hide_photo = self.client.post("/api/files/hidden", json={"path": "photo.jpg", "hidden": True})
        hide_video = self.client.post("/api/files/hidden", json={"path": "clip.mp4", "hidden": True})
        self.assertEqual(hide_note.status_code, 200, hide_note.text)
        self.assertEqual(hide_photo.status_code, 200, hide_photo.text)
        self.assertEqual(hide_video.status_code, 200, hide_video.text)

        files_listing = self.client.get("/api/files/list")
        self.assertEqual(files_listing.status_code, 200, files_listing.text)
        self.assertEqual(files_listing.json()["items"], [])

        files_with_hidden = self.client.get("/api/files/list", params={"include_hidden": True})
        self.assertEqual(files_with_hidden.status_code, 200, files_with_hidden.text)
        self.assertCountEqual(
            [item["name"] for item in files_with_hidden.json()["items"]],
            ["clip.mp4", "note.txt", "photo.jpg"],
        )
        self.assertTrue(all(item["hidden"] for item in files_with_hidden.json()["items"]))

        download_response = self.client.get("/api/files/download", params={"path": "note.txt"})
        self.assertEqual(download_response.status_code, 200, download_response.text)

        photos_listing = self.client.get("/api/photos/list")
        self.assertEqual(photos_listing.status_code, 200, photos_listing.text)
        self.assertEqual(photos_listing.json()["images"], [])

        photos_with_hidden = self.client.get("/api/photos/list", params={"include_hidden": True})
        self.assertEqual(photos_with_hidden.status_code, 200, photos_with_hidden.text)
        self.assertEqual([item["name"] for item in photos_with_hidden.json()["images"]], ["photo.jpg"])
        self.assertTrue(photos_with_hidden.json()["images"][0]["hidden"])

        videos_listing = self.client.get("/api/video/list")
        self.assertEqual(videos_listing.status_code, 200, videos_listing.text)
        self.assertEqual(videos_listing.json()["videos"], [])

        videos_with_hidden = self.client.get("/api/video/list", params={"include_hidden": True})
        self.assertEqual(videos_with_hidden.status_code, 200, videos_with_hidden.text)
        self.assertEqual([item["path"] for item in videos_with_hidden.json()["videos"]], ["clip.mp4"])
        self.assertTrue(videos_with_hidden.json()["videos"][0]["hidden"])

    def test_admin_rebuild_file_index_picks_up_out_of_band_video_files(self) -> None:
        self.create_user("alice")
        self.login("alice")

        upload_response = self.client.post(
            "/api/files/upload",
            files={"file": ("clip.mp4", b"video-data", "video/mp4")},
        )
        self.assertEqual(upload_response.status_code, 200, upload_response.text)

        initial_videos = self.client.get("/api/video/list")
        self.assertEqual(initial_videos.status_code, 200, initial_videos.text)
        self.assertEqual([item["path"] for item in initial_videos.json()["videos"]], ["clip.mp4"])

        out_of_band = self.storage_root / "users" / "alice" / "later.mp4"
        out_of_band.parent.mkdir(parents=True, exist_ok=True)
        out_of_band.write_bytes(b"later-video")

        stale_videos = self.client.get("/api/video/list")
        self.assertEqual(stale_videos.status_code, 200, stale_videos.text)
        self.assertEqual([item["path"] for item in stale_videos.json()["videos"]], ["clip.mp4"])

        self.login("admin", "admin")
        rebuild_response = self.client.post("/api/admin/file-index/rebuild")
        self.assertEqual(rebuild_response.status_code, 200, rebuild_response.text)
        self.assertGreaterEqual(rebuild_response.json()["scopes_rebuilt"], 2)
        self.assertGreaterEqual(rebuild_response.json()["files_indexed"], 2)

        self.login("alice")
        rebuilt_videos = self.client.get("/api/video/list")
        self.assertEqual(rebuilt_videos.status_code, 200, rebuilt_videos.text)
        self.assertCountEqual(
            [item["path"] for item in rebuilt_videos.json()["videos"]],
            ["clip.mp4", "later.mp4"],
        )

    def test_wmv_files_are_listed_as_videos_and_streamable(self) -> None:
        self.create_user("alice")
        self.login("alice")

        upload_response = self.client.post(
            "/api/files/upload",
            files={"file": ("clip.wmv", b"wmv-data", "video/x-ms-wmv")},
        )
        self.assertEqual(upload_response.status_code, 200, upload_response.text)

        videos_response = self.client.get("/api/video/list")
        self.assertEqual(videos_response.status_code, 200, videos_response.text)
        self.assertEqual([item["path"] for item in videos_response.json()["videos"]], ["clip.wmv"])

        stream_response = self.client.get("/api/video/stream", params={"path": "clip.wmv"})
        self.assertEqual(stream_response.status_code, 200, stream_response.text)
        self.assertEqual(stream_response.headers["content-type"], "video/x-ms-wmv")

    def test_mkv_files_can_use_transcode_endpoint(self) -> None:
        self.create_user("alice")
        self.login("alice")

        upload_response = self.client.post(
            "/api/files/upload",
            files={"file": ("clip.mkv", b"mkv-data", "video/x-matroska")},
        )
        self.assertEqual(upload_response.status_code, 200, upload_response.text)

        with patch("routers.video.ffmpeg_transcode_response", return_value=Response(content=b"ok", media_type="video/mp4")) as mock_transcode:
            transcode_response = self.client.get("/api/video/transcode", params={"path": "clip.mkv"})

        self.assertEqual(transcode_response.status_code, 200, transcode_response.text)
        self.assertEqual(transcode_response.headers["content-type"], "video/mp4")
        mock_transcode.assert_called_once()

    def test_video_browser_separates_folders_and_files(self) -> None:
        self.create_user("alice")
        self.login("alice")

        root_upload = self.client.post(
            "/api/files/upload",
            files={"file": ("root.mp4", b"root-video", "video/mp4")},
        )
        nested_dir = self.client.post("/api/files/mkdir", json={"path": "shows"})
        nested_upload = self.client.post(
            "/api/files/upload",
            params={"path": "shows"},
            files={"file": ("episode.mp4", b"episode-video", "video/mp4")},
        )
        self.assertEqual(root_upload.status_code, 200, root_upload.text)
        self.assertEqual(nested_dir.status_code, 200, nested_dir.text)
        self.assertEqual(nested_upload.status_code, 200, nested_upload.text)

        root_listing = self.client.get("/api/video/list")
        self.assertEqual(root_listing.status_code, 200, root_listing.text)
        self.assertEqual([folder["name"] for folder in root_listing.json()["folders"]], ["shows"])
        self.assertEqual([item["path"] for item in root_listing.json()["videos"]], ["root.mp4"])

        folder_listing = self.client.get("/api/video/list", params={"path": "shows"})
        self.assertEqual(folder_listing.status_code, 200, folder_listing.text)
        self.assertEqual(folder_listing.json()["folders"], [])
        self.assertEqual([item["path"] for item in folder_listing.json()["videos"]], ["shows/episode.mp4"])

    def test_activity_log_requires_admin_and_records_actions(self) -> None:
        self.create_user("alice")
        self.login("alice")
        folder_name = f"docs-{uuid.uuid4().hex[:8]}"
        mkdir_response = self.client.post("/api/files/mkdir", json={"path": folder_name})
        self.assertEqual(mkdir_response.status_code, 200, mkdir_response.text)

        forbidden = self.client.get("/api/admin/activities")
        self.assertEqual(forbidden.status_code, 403, forbidden.text)

        self.login("admin", "admin")
        response = self.client.get("/api/admin/activities", params={"limit": 10})
        self.assertEqual(response.status_code, 200, response.text)
        actions = {(row["username"], row["action"], row["target_path"]) for row in response.json()}
        self.assertIn(("alice", "mkdir", folder_name), actions)
        self.assertIn(("admin", "admin_create_user", "alice"), actions)

    def test_mutating_requests_require_x_requested_with_header(self) -> None:
        self.client.headers.pop("X-Requested-With", None)
        response = self.client.post("/api/auth/login", json={"username": "admin", "password": "admin"})
        self.assertEqual(response.status_code, 403, response.text)
        self.assertIn("Cross-site", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
