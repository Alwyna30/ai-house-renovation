import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_ROOT / ".env", override=False)

STORAGE_DIR = BACKEND_ROOT / "storage"
UPLOAD_DIR = STORAGE_DIR / "uploads"
MASK_DIR = STORAGE_DIR / "masks"
GENERATED_DIR = STORAGE_DIR / "generated"
REPORT_DIR = STORAGE_DIR / "reports"

DEFAULT_DB_PATH = STORAGE_DIR / "renovation.db"


def get_database_url() -> str:
    """Resolve DATABASE_URL, normalizing relative SQLite paths to BACKEND_ROOT."""
    raw = os.getenv("DATABASE_URL", "").strip()
    if not raw:
        return f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    if raw.startswith("sqlite:///./"):
        rel = raw.removeprefix("sqlite:///./")
        return f"sqlite:///{(BACKEND_ROOT / rel).as_posix()}"
    return raw


DATABASE_URL = get_database_url()
SEGFORMER_MODEL_NAME = os.getenv(
    "SEGFORMER_MODEL_NAME",
    "nvidia/segformer-b0-finetuned-ade-512-512",
)
CLOUDFLARE_FLUX_MODEL = os.getenv(
    "CLOUDFLARE_FLUX_MODEL",
    "@cf/black-forest-labs/flux-2-klein-4b",
)


def get_cloudflare_credentials() -> tuple[str, str]:
    """Read Cloudflare Account ID and API Token from environment or backend/.env."""
    load_dotenv(BACKEND_ROOT / ".env", override=False)
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    return account_id, api_token


def ensure_storage_dirs() -> None:
    """Ensure all required file storage directories exist."""
    for directory in (STORAGE_DIR, UPLOAD_DIR, MASK_DIR, GENERATED_DIR, REPORT_DIR):
        directory.mkdir(parents=True, exist_ok=True)
