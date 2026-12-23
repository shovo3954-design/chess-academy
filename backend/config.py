"""Application configuration, read from environment variables."""
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"
DATA_DIR = ROOT / "data"


def _secret_key(instance_dir: Path) -> str:
    """Use SECRET_KEY, or create a random key once and keep it in instance/."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    key_file = instance_dir / "secret_key"
    if not key_file.exists():
        instance_dir.mkdir(parents=True, exist_ok=True)
        key_file.write_text(secrets.token_hex(32))
        key_file.chmod(0o600)
    return key_file.read_text().strip()


def load_config(overrides: dict | None = None) -> dict:
    database = os.environ.get("DATABASE_PATH") or str(ROOT / "instance" / "academy.db")
    config = {
        "DATABASE_PATH": database,
        "LICHESS_TOKEN": os.environ.get("LICHESS_TOKEN", ""),
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": os.environ.get("SECURE_COOKIES") == "1",
        "PERMANENT_SESSION_LIFETIME": 60 * 60 * 24 * 365,
        "MAX_CONTENT_LENGTH": 64 * 1024,
    }
    config.update(overrides or {})
    config.setdefault("SECRET_KEY", _secret_key(Path(config["DATABASE_PATH"]).parent))
    return config
