"""Upload the existing local media directory to the configured Cloudflare R2 bucket."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config
from app.media import upload_file_to_r2


def sync_media(dry_run: bool = False) -> int:
    if not config.USE_CLOUDFLARE_R2:
        raise SystemExit("Set WS_USE_CLOUDFLARE_R2=true and configure R2 settings first.")

    files = sorted(path for path in config.MEDIA_DIR.rglob("*") if path.is_file())
    for path in files:
        key = path.relative_to(config.MEDIA_DIR).as_posix()
        if dry_run:
            print(f"Would upload {key}")
        else:
            upload_file_to_r2(path, key)
            print(f"Uploaded {key}")
    print(f"{'Would upload' if dry_run else 'Uploaded'} {len(files)} media files.")
    return len(files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="List files without uploading them")
    args = parser.parse_args()
    sync_media(dry_run=args.dry_run)
