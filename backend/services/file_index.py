import hashlib
import mimetypes
import os
from collections import defaultdict
from pathlib import Path, PurePosixPath

from sqlalchemy.orm import Session

from models import FileIndex
from services.storage import get_base_dir, normalized_relative_path_str, resolve_user_path

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".heif", ".tiff"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".webm", ".mov", ".m4v", ".wmv"}
MEDIA_KINDS = {"image", "video"}


def scope_key_for(username: str, shared: bool = False) -> str:
    return "shared" if shared else f"user:{username}"


def classify_media_kind(name: str) -> str | None:
    suffix = Path(name).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    return None


def _path_matches_hidden_paths(rel_path: str, hidden_paths: set[str] | None) -> bool:
    if not hidden_paths:
        return False
    normalized = normalized_relative_path_str(rel_path)
    if not normalized:
        return False
    target_parts = PurePosixPath(normalized).parts
    for hidden_path in hidden_paths:
        hidden_parts = PurePosixPath(hidden_path).parts
        if len(hidden_parts) > len(target_parts):
            continue
        if target_parts[: len(hidden_parts)] == hidden_parts:
            return True
    return False


def _metadata_for_file(name: str, stat_result: os.stat_result) -> dict:
    return {
        "name": name,
        "size_bytes": stat_result.st_size,
        "mime_type": mimetypes.guess_type(name)[0],
        "media_kind": classify_media_kind(name),
        "modified_ns": int(stat_result.st_mtime_ns),
    }


def _iter_regular_files(base: Path):
    stack: list[tuple[Path, str]] = [(base, "")]
    while stack:
        current, rel_prefix = stack.pop()
        with os.scandir(current) as entries:
            for entry in entries:
                try:
                    if entry.name.startswith(".") or entry.is_symlink():
                        continue
                    rel_path = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
                    if entry.is_dir(follow_symlinks=False):
                        stack.append((Path(entry.path), rel_path))
                    elif entry.is_file(follow_symlinks=False):
                        yield rel_path, Path(entry.path), entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue


def _load_scope_entries(db: Session, username: str, shared: bool = False) -> list[FileIndex]:
    return db.query(FileIndex).filter(FileIndex.scope_key == scope_key_for(username, shared)).all()


def _load_synced_scope_rows(db: Session, username: str, shared: bool = False) -> tuple[list[FileIndex], bool]:
    changed = ensure_scope_index(db, username, shared)
    rows = (
        db.query(FileIndex)
        .filter(FileIndex.scope_key == scope_key_for(username, shared))
        .order_by(FileIndex.rel_path.asc())
        .all()
    )

    synced_rows: list[FileIndex] = []
    for row in rows:
        resolved_path = resolve_user_path(username, row.rel_path, is_shared=shared)
        if not resolved_path.exists() or not resolved_path.is_file():
            db.delete(row)
            changed = True
            continue
        if _sync_row_from_disk(row, resolved_path):
            changed = True
        synced_rows.append(row)
    return synced_rows, changed


def rebuild_scope_index(db: Session, username: str, shared: bool = False) -> int:
    scope_key = scope_key_for(username, shared)
    for row in db.query(FileIndex).filter(FileIndex.scope_key == scope_key).all():
        db.delete(row)
    db.flush()

    base = get_base_dir(username, is_shared=shared)
    count = 0
    for rel_path, abs_path, stat_result in _iter_regular_files(base):
        metadata = _metadata_for_file(abs_path.name, stat_result)
        db.add(
            FileIndex(
                scope_key=scope_key,
                rel_path=rel_path,
                name=metadata["name"],
                size_bytes=metadata["size_bytes"],
                mime_type=metadata["mime_type"],
                media_kind=metadata["media_kind"],
                modified_ns=metadata["modified_ns"],
                sha256=None,
                is_shared=shared,
            )
        )
        count += 1
    db.flush()
    return count


def ensure_scope_index(db: Session, username: str, shared: bool = False) -> bool:
    exists = (
        db.query(FileIndex.id)
        .filter(FileIndex.scope_key == scope_key_for(username, shared))
        .first()
        is not None
    )
    if exists:
        return False
    rebuild_scope_index(db, username, shared)
    return True


def upsert_index_entry(
    db: Session,
    username: str,
    rel_path: str,
    resolved_path: Path,
    *,
    shared: bool = False,
    preserve_hash: bool = False,
) -> None:
    normalized = normalized_relative_path_str(rel_path)
    scope_key = scope_key_for(username, shared)
    row = (
        db.query(FileIndex)
        .filter(FileIndex.scope_key == scope_key, FileIndex.rel_path == normalized)
        .first()
    )
    if not resolved_path.exists() or not resolved_path.is_file():
        if row is not None:
            db.delete(row)
        return

    stat_result = resolved_path.stat()
    metadata = _metadata_for_file(resolved_path.name, stat_result)
    sha256 = row.sha256 if row is not None and preserve_hash else None

    if row is None:
        db.add(
            FileIndex(
                scope_key=scope_key,
                rel_path=normalized,
                name=metadata["name"],
                size_bytes=metadata["size_bytes"],
                mime_type=metadata["mime_type"],
                media_kind=metadata["media_kind"],
                modified_ns=metadata["modified_ns"],
                sha256=sha256,
                is_shared=shared,
            )
        )
        return

    row.name = metadata["name"]
    row.size_bytes = metadata["size_bytes"]
    row.mime_type = metadata["mime_type"]
    row.media_kind = metadata["media_kind"]
    row.modified_ns = metadata["modified_ns"]
    row.sha256 = sha256
    row.is_shared = shared


def remove_index_entries(db: Session, username: str, rel_path: str, shared: bool = False) -> None:
    normalized = normalized_relative_path_str(rel_path)
    prefix = f"{normalized}/" if normalized else ""
    for row in _load_scope_entries(db, username, shared):
        if not normalized or row.rel_path == normalized or row.rel_path.startswith(prefix):
            db.delete(row)


def move_index_entries(
    db: Session,
    username: str,
    src_rel_path: str,
    dst_rel_path: str,
    *,
    shared: bool = False,
) -> None:
    src = normalized_relative_path_str(src_rel_path)
    dst = normalized_relative_path_str(dst_rel_path)
    src_prefix = f"{src}/" if src else ""
    for row in _load_scope_entries(db, username, shared):
        if row.rel_path == src:
            suffix = ""
        elif row.rel_path.startswith(src_prefix):
            suffix = row.rel_path[len(src_prefix):]
        else:
            continue

        new_rel_path = dst if not suffix else f"{dst}/{suffix}"
        row.rel_path = new_rel_path
        row.name = PurePosixPath(new_rel_path).name
        row.mime_type = mimetypes.guess_type(row.name)[0]
        row.media_kind = classify_media_kind(row.name)
        row.is_shared = shared


def _sync_row_from_disk(row: FileIndex, resolved_path: Path) -> bool:
    changed = False
    if not resolved_path.exists() or not resolved_path.is_file():
        return changed

    stat_result = resolved_path.stat()
    metadata = _metadata_for_file(resolved_path.name, stat_result)
    if row.name != metadata["name"]:
        row.name = metadata["name"]
        changed = True
    if row.size_bytes != metadata["size_bytes"]:
        row.size_bytes = metadata["size_bytes"]
        row.sha256 = None
        changed = True
    if row.mime_type != metadata["mime_type"]:
        row.mime_type = metadata["mime_type"]
        changed = True
    if row.media_kind != metadata["media_kind"]:
        row.media_kind = metadata["media_kind"]
        changed = True
    if row.modified_ns != metadata["modified_ns"]:
        row.modified_ns = metadata["modified_ns"]
        row.sha256 = None
        changed = True
    return changed


def list_indexed_videos(db: Session, username: str, shared: bool = False) -> tuple[list[dict], bool]:
    rows, changed = _load_synced_scope_rows(db, username, shared)

    videos: list[dict] = []
    for row in rows:
        if row.media_kind != "video":
            continue
        videos.append(
            {
                "name": row.name,
                "path": row.rel_path,
                "size": row.size_bytes or 0,
                "modified": 0 if row.modified_ns is None else row.modified_ns / 1_000_000_000,
            }
        )
    return videos, changed


def list_indexed_video_browser(
    db: Session,
    username: str,
    current_path: str = "",
    shared: bool = False,
    hidden_paths: set[str] | None = None,
    include_hidden: bool = True,
) -> tuple[dict, bool]:
    rows, changed = _load_synced_scope_rows(db, username, shared)
    normalized_current = normalized_relative_path_str(current_path)
    current_prefix = f"{normalized_current}/" if normalized_current else ""

    folders: dict[str, dict] = {}
    videos: list[dict] = []
    for row in rows:
        if row.media_kind != "video":
            continue

        rel_path = row.rel_path
        if not include_hidden and _path_matches_hidden_paths(rel_path, hidden_paths):
            continue
        if normalized_current:
            if not rel_path.startswith(current_prefix):
                continue
            remainder = rel_path[len(current_prefix):]
        else:
            remainder = rel_path

        parts = PurePosixPath(remainder).parts
        if not parts:
            continue

        if len(parts) == 1:
            videos.append(
                {
                    "name": row.name,
                    "path": row.rel_path,
                    "size": row.size_bytes or 0,
                    "modified": 0 if row.modified_ns is None else row.modified_ns / 1_000_000_000,
                    "hidden": bool(hidden_paths and row.rel_path in hidden_paths),
                }
            )
            continue

        folder_name = parts[0]
        folder_path = f"{normalized_current}/{folder_name}" if normalized_current else folder_name
        folder = folders.setdefault(
            folder_path,
            {
                "name": folder_name,
                "path": folder_path,
                "video_count": 0,
                "modified": 0,
                "hidden": bool(hidden_paths and folder_path in hidden_paths),
            },
        )
        folder["video_count"] += 1
        folder["modified"] = max(folder["modified"], 0 if row.modified_ns is None else row.modified_ns / 1_000_000_000)

    return {
        "path": normalized_current,
        "folders": sorted(folders.values(), key=lambda item: item["name"].lower()),
        "videos": videos,
    }, changed


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(8192):
            digest.update(chunk)
    return digest.hexdigest()


def scan_duplicates_from_index(db: Session, username: str, shared: bool = False) -> tuple[list[dict], bool]:
    rows, changed = _load_synced_scope_rows(db, username, shared)

    candidates: list[FileIndex] = []
    for row in rows:
        if row.media_kind in MEDIA_KINDS:
            candidates.append(row)

    size_groups: dict[int, list[FileIndex]] = defaultdict(list)
    for row in candidates:
        if row.size_bytes is not None:
            size_groups[row.size_bytes].append(row)

    hash_groups: dict[str, list[FileIndex]] = defaultdict(list)
    for group in size_groups.values():
        if len(group) < 2:
            continue
        for row in group:
            if not row.sha256:
                resolved_path = resolve_user_path(username, row.rel_path, is_shared=shared)
                row.sha256 = _hash_file(resolved_path)
                changed = True
            hash_groups[row.sha256].append(row)

    duplicates: list[dict] = []
    for file_hash, group in hash_groups.items():
        if len(group) < 2:
            continue
        duplicates.append(
            {
                "hash": file_hash,
                "count": len(group),
                "size": group[0].size_bytes or 0,
                "files": [{"path": row.rel_path, "name": row.name} for row in group],
            }
        )

    duplicates.sort(key=lambda group: (-group["size"], group["hash"]))
    return duplicates, changed
