"""Thumbnail generation with Pillow (supports HEIC via pillow-heif)."""

import hashlib
from pathlib import Path

from PIL import Image

from config import settings

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

THUMB_SIZE = (300, 300)


def get_thumbnail_path(file_path: Path) -> Path:
    """Return the cached thumbnail path for a given image file."""
    # Use hash of absolute path as cache key
    key = hashlib.md5(str(file_path).encode()).hexdigest()
    return settings.thumbnails_dir / f"{key}.webp"


def generate_thumbnail(file_path: Path) -> Path:
    """Generate a thumbnail, returning the path. Uses cache if available."""
    settings.thumbnails_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = get_thumbnail_path(file_path)

    # Return cached if thumbnail is newer than source
    if thumb_path.exists() and thumb_path.stat().st_mtime >= file_path.stat().st_mtime:
        return thumb_path

    img = Image.open(file_path)
    img.thumbnail(THUMB_SIZE)
    # Convert to RGB if needed (e.g., RGBA PNGs)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img.save(thumb_path, "WEBP", quality=80)
    return thumb_path
