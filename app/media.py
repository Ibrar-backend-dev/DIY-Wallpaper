"""Uploads: content-hashed file names under WS_MEDIA_DIR, absolute URLs from WS_PUBLIC_BASE_URL."""
import hashlib
import io
import mimetypes
from functools import lru_cache
from pathlib import Path

import boto3
from PIL import Image

from . import config

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
ALLOWED_EXT = IMAGE_EXT | {".zip", ".mp4", ".json"}


class MediaError(ValueError):
    pass


def media_url(relative: str) -> str:
    return f"{config.PUBLIC_BASE_URL}/media/{relative}"


@lru_cache(maxsize=1)
def get_r2_client():
    return boto3.client(
        "s3",
        endpoint_url=config.R2_ENDPOINT_URL,
        aws_access_key_id=config.R2_ACCESS_KEY_ID,
        aws_secret_access_key=config.R2_SECRET_ACCESS_KEY,
        region_name="auto",
    )


def upload_file_to_r2(path: Path, key: str) -> None:
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    get_r2_client().upload_file(
        str(path),
        config.R2_BUCKET,
        key,
        ExtraArgs={
            "ContentType": content_type,
            "CacheControl": "public, max-age=31536000, immutable",
        },
    )


def save_bytes(data: bytes, filename: str, folder: str = "uploads") -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise MediaError(f"File type {ext or '(none)'} is not allowed")
    size_mb = len(data) / (1024 * 1024)
    if ext in IMAGE_EXT:
        if size_mb > config.MAX_IMAGE_MB:
            raise MediaError(f"Image is larger than {config.MAX_IMAGE_MB} MB")
        try:
            Image.open(io.BytesIO(data)).verify()
        except Exception as exc:  # noqa: BLE001
            raise MediaError("Not a valid image") from exc
    elif size_mb > config.MAX_FILE_MB:
        raise MediaError(f"File is larger than {config.MAX_FILE_MB} MB")
    digest = hashlib.sha256(data).hexdigest()[:20]
    safe_folder = "".join(c for c in folder if c.isalnum() or c in "-_") or "uploads"
    target_dir = config.MEDIA_DIR / safe_folder
    target_dir.mkdir(parents=True, exist_ok=True)
    name = f"{digest}{ext}"
    target = target_dir / name
    if not target.exists():
        target.write_bytes(data)
    key = f"{safe_folder}/{name}"
    if config.USE_CLOUDFLARE_R2:
        upload_file_to_r2(target, key)
    return media_url(key)


async def save_upload(upload, folder: str = "uploads") -> str | None:
    """Starlette UploadFile -> URL, or None when no file was chosen."""
    if upload is None or not getattr(upload, "filename", None):
        return None
    data = await upload.read()
    if not data:
        return None
    return save_bytes(data, upload.filename, folder)
