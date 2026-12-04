"""Application configuration sourced from environment variables."""
import os
import secrets
from decimal import Decimal
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SQLITE_URL = f"sqlite:///{os.path.join(BASE_DIR, 'order_audit.db').replace(os.sep, '/')}"

APP_ENV = os.getenv("APP_ENV", "development").strip().lower()


def _normalize_db_url(raw_url: str) -> str:
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    if url.startswith("postgresql+psycopg2://"):
        parts = urlsplit(url)
        filtered = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() != "pgbouncer"]
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(filtered), parts.fragment))
    return url


DB_URL = _normalize_db_url(os.getenv("DATABASE_URL", DEFAULT_SQLITE_URL))

_INSECURE_SECRETS = {
    "",
    "local-change-this-secret-before-deployment",
    "local-change-me",
    "dev-secret-change-in-production",
    "changeme",
    "secret",
}


def load_jwt_secret() -> str:
    raw = os.getenv("JWT_SECRET", "").strip()
    if APP_ENV in ("production", "staging"):
        if not raw or raw.lower() in _INSECURE_SECRETS or len(raw) < 32:
            raise RuntimeError(
                "A strong JWT_SECRET (>= 32 characters, non-default) is required when APP_ENV is production/staging."
            )
        return raw
    if raw:
        if raw.lower() in _INSECURE_SECRETS or len(raw) < 16:
            raise RuntimeError(
                "Configured JWT_SECRET is weak or uses a known placeholder; provide a strong secret (>= 16 chars) or unset for ephemeral dev secret."
            )
        return raw
    # Ephemeral per-process secret in local development so no static default secret exists in code.
    return secrets.token_urlsafe(48)


SECRET = load_jwt_secret()
TOKEN_HOURS = int(os.getenv("TOKEN_HOURS", "8"))
CORS_ORIGINS = [
    x.strip()
    for x in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if x.strip()
]

# Seller / Company GST Configuration (never hardcoded in invoice templates)
SELLER_NAME = os.getenv("SELLER_NAME", "South Indian Snacks Co.")
SELLER_ADDRESS = os.getenv("SELLER_ADDRESS", "SIDCO Industrial Estate, Tiruchirappalli, Tamil Nadu 620015")
SELLER_STATE = os.getenv("SELLER_STATE", "Tamil Nadu")
SELLER_GSTIN = os.getenv("SELLER_GSTIN", "33AABCS1429B1ZB")

VARIANCE_TOLERANCE_PCT = Decimal(os.getenv("VARIANCE_TOLERANCE_PCT", "3"))
