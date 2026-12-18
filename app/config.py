"""Runtime settings from environment variables and local .env files."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_local_env() -> None:
    env_files = (ROOT / ".env", ROOT / "local.env")
    for env_file in env_files:
        if not env_file.exists():
            continue
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_local_env()

DATA_DIR = Path(os.getenv("WS_DATA_DIR") or ROOT / "data").resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DATABASE_URL = os.getenv("WS_DATABASE_URL") or f"sqlite:///{ROOT / 'wallstudio.sqlite3'}"
MEDIA_DIR = Path(os.getenv("WS_MEDIA_DIR") or DATA_DIR / "media").resolve()
MEDIA_DIR.mkdir(parents=True, exist_ok=True)
PUBLIC_BASE_URL = (os.getenv("WS_PUBLIC_BASE_URL") or "http://127.0.0.1:8000").rstrip("/")
ADMIN_USERNAME = os.getenv("WS_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("WS_ADMIN_PASSWORD", "change-me")
JWT_SECRET = os.getenv("WS_JWT_SECRET", os.getenv("WS_SESSION_SECRET", "dev-jwt-secret-change-me"))
ADMIN_JWT_EXPIRE_MINUTES = int(os.getenv("WS_ADMIN_JWT_EXPIRE_MINUTES", "60"))
JWT_COOKIE_SECURE = os.getenv("WS_JWT_COOKIE_SECURE", "false").lower() == "true"
if ADMIN_JWT_EXPIRE_MINUTES <= 0:
    raise ValueError("WS_ADMIN_JWT_EXPIRE_MINUTES must be greater than zero")
MAX_IMAGE_MB = float(os.getenv("WS_MAX_IMAGE_MB", "15"))
MAX_FILE_MB = float(os.getenv("WS_MAX_FILE_MB", "200"))
USE_CLOUDFLARE_R2 = os.getenv("WS_USE_CLOUDFLARE_R2", "false").strip().lower() == "true"
R2_ACCOUNT_ID = os.getenv("WS_R2_ACCOUNT_ID", "").strip()
R2_ACCESS_KEY_ID = os.getenv("WS_R2_ACCESS_KEY_ID", "").strip()
R2_SECRET_ACCESS_KEY = os.getenv("WS_R2_SECRET_ACCESS_KEY", "").strip()
R2_BUCKET = os.getenv("WS_R2_BUCKET", "").strip()
R2_PUBLIC_URL = os.getenv("WS_R2_PUBLIC_URL", "").strip().rstrip("/")
R2_ENDPOINT_URL = f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com" if R2_ACCOUNT_ID else ""

if USE_CLOUDFLARE_R2:
    missing_r2_settings = [
        key for key, value in {
            "WS_R2_ACCOUNT_ID": R2_ACCOUNT_ID,
            "WS_R2_ACCESS_KEY_ID": R2_ACCESS_KEY_ID,
            "WS_R2_SECRET_ACCESS_KEY": R2_SECRET_ACCESS_KEY,
            "WS_R2_BUCKET": R2_BUCKET,
            "WS_R2_PUBLIC_URL": R2_PUBLIC_URL,
        }.items() if not value
    ]
    if missing_r2_settings:
        raise ValueError(
            "Cloudflare R2 is enabled but required settings are missing: "
            + ", ".join(missing_r2_settings)
        )
    if not R2_PUBLIC_URL.startswith("https://"):
        raise ValueError("WS_R2_PUBLIC_URL must be an HTTPS public bucket URL or custom domain")

API_PREFIX = "/api/wallstudio/public"


def feed_url(name: str) -> str:
    return f"{PUBLIC_BASE_URL}{API_PREFIX}/feeds/{name}.json"
