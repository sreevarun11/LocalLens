import os
import secrets
from ipaddress import ip_address
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from pydantic_settings import BaseSettings
from pydantic import field_validator
from typing import Literal

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def resolve_project_path(raw_path: str) -> str:
    """Resolve relative paths against PROJECT_ROOT so CWD changes do not break asset lookups."""
    p = Path(raw_path)
    if p.is_absolute():
        return str(p)
    return str((PROJECT_ROOT / p).resolve())


def _require_https_origin(value: str, name: str) -> None:
    error = ValueError(f"{name} must contain an explicit non-local HTTPS origin in production.")
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").rstrip(".").lower()
        port = parsed.port
    except ValueError:
        raise error from None
    if (
        parsed.scheme != "https" or not host or parsed.username is not None
        or parsed.path or parsed.query or parsed.fragment or port == 0
        or any(c.isspace() or c in "*\\?#" for c in value)
        or host == "localhost" or host.endswith(".localhost")
    ):
        raise error
    try:
        address = ip_address(host)
    except ValueError:
        return
    if not address.is_global:
        raise error


def _require_postgres_url(value: str) -> None:
    error = RuntimeError("Production requires a PostgreSQL DATABASE_URL with TLS enabled.")
    try:
        parsed = urlsplit(value)
        modes = parse_qs(parsed.query, keep_blank_values=True).get("sslmode", [])
        if (
            parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname
            or "," in parsed.hostname or {"host", "hostaddr", "service"}.intersection(parse_qs(parsed.query, keep_blank_values=True))
            or parsed.port == 0 or parsed.fragment or any(c.isspace() for c in value)
            or any(mode not in {"require", "verify-ca", "verify-full"} for mode in modes)
        ):
            raise error
    except ValueError:
        raise error from None


class Settings(BaseSettings):
    APP_NAME: str = "LocalLens"
    VERSION: str = "4.0.0"
    ENVIRONMENT: Literal["development", "production", "test"] = "development"
    
    # Feature flags
    FEATURE_PAYMENTS: bool = True
    FEATURE_3D: bool = False
    FEATURE_AI: bool = True
    DEMO_SNAPSHOT_MODE: bool = False
    FEATURE_COMPARE_LOAD_ALL: bool = False
    
    # Database & Persistence
    BOOTSTRAP_ADMIN: bool = False
    DATABASE_URL: str | None = None

    # API Keys & Secrets
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_MAPS_SERVER_KEY: str | None = None
    GOOGLE_MAPS_API_KEY: str | None = None
    JWT_SECRET: str = ""
    SUPABASE_JWT_SECRET: str | None = None  # Deprecated fallback during deployment transition
    ADMIN_SECRET_KEY: str | None = None
    ADMIN_USERNAME: str = "sreevarun"
    ADMIN_PASSWORD: str | None = None
    
    RAZORPAY_KEY_ID: str | None = None
    RAZORPAY_KEY_SECRET: str | None = None
    RAZORPAY_WEBHOOK_SECRET: str | None = None
    
    OPENAQ_API_KEY: str | None = None
    OVERPASS_URL: str = "https://z.overpass-api.de/api/interpreter"
    TELANGANA_PLACES_DB_PATH: str = resolve_project_path("backend/data/telangana_places.db")
    OSRM_BASE_URL: str = "https://router.project-osrm.org"
    ROUTING_PROVIDER: Literal["osrm", "google"] = "osrm"

    @field_validator("TELANGANA_PLACES_DB_PATH", mode="after")
    @classmethod
    def _resolve_telangana_db_path(cls, value: str) -> str:
        return resolve_project_path(value)
    
    # Runtime & Email Verification
    EMAIL_VERIFICATION_ENABLED: bool = False

    # LLM Settings
    LLM_PROVIDER: Literal["gemini", "anthropic"] = "gemini"
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    LLM_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_API_KEY: str | None = None
    ANTHROPIC_API_KEY: str | None = None
    AI_DAILY_LIMIT_PER_USER: int = 10
    
    # Application & Business Constants
    REPORT_PRICE_PAISE: int = 2900
    CONTACT_EMAIL: str = "support@locallens.app"
    APP_BASE_URL: str = "http://localhost:5173"
    PUBLIC_BASE_URL: str | None = "https://locallens-teal.vercel.app"
    CORS_ORIGINS: str = ""
    
    def get_public_base_url(self) -> str:
        """
        Returns the public base URL for verification links and QR codes.
        Fails loudly if resolving to localhost in a production environment.
        """
        raw_url = (self.PUBLIC_BASE_URL or self.APP_BASE_URL or "http://localhost:5173").rstrip("/")
        if self.ENVIRONMENT == "production":
            if not self.PUBLIC_BASE_URL:
                raise ValueError("PUBLIC_BASE_URL must be configured with a non-localhost domain in production.")
            _require_https_origin(raw_url, "PUBLIC_BASE_URL")
        return raw_url

    def get_jwt_secret(self) -> str:
        """
        Returns the JWT secret for token cryptographic signing.
        Reads JWT_SECRET first, falling back to SUPABASE_JWT_SECRET during deployment transitions.
        Fails loudly in production if missing, empty, or insecure.
        """
        secret = self.JWT_SECRET or self.SUPABASE_JWT_SECRET
        if self.ENVIRONMENT == "production":
            if not secret or len(secret) < 32 or secret == "locallens_super_secure_secret_key_4.0":
                raise RuntimeError(
                    "JWT_SECRET (or legacy SUPABASE_JWT_SECRET) must be configured with a secure key (at least 32 characters) in production."
                )
            return secret
        return secret or "locallens_dev_jwt_secret_insecure_fallback"

    def get_cors_origins(self) -> list[str]:
        """
        Returns list of allowed CORS origins.
        In production, requires explicit domains (e.g. from CORS_ORIGINS or PUBLIC_BASE_URL).
        Disallows wildcard '*' when credentials are enabled.
        """
        origins: list[str] = []
        if self.CORS_ORIGINS:
            origins.extend([o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()])
        if self.PUBLIC_BASE_URL and (self.ENVIRONMENT == "production" or "PUBLIC_BASE_URL" in self.model_fields_set):
            pub = self.PUBLIC_BASE_URL.strip().rstrip("/")
            if pub and pub not in origins and "localhost" not in pub.lower() and "127.0.0.1" not in pub:
                origins.append(pub)
        if self.ENVIRONMENT != "production":
            # Local development defaults
            dev_defaults = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"]
            for d in dev_defaults:
                if d not in origins:
                    origins.append(d)
        elif not origins:
            raise ValueError("CORS_ORIGINS or PUBLIC_BASE_URL must be configured with a production domain in production.")
        else:
            for origin in origins:
                _require_https_origin(origin, "CORS_ORIGINS")
        return origins

    def validate_production(self) -> None:
        if self.ENVIRONMENT != "production":
            return
        _require_postgres_url(self.DATABASE_URL or "")
        self.get_jwt_secret()
        self.get_public_base_url()
        self.get_cors_origins()

    class Config:
        env_file = str(PROJECT_ROOT / ".env")
        extra = "ignore"
        hide_input_in_errors = True


class _TestSettings(Settings):
    """Never inherit credentials, billing integrations or paths from the host."""

    @classmethod
    def settings_customise_sources(cls, settings_cls, **sources):
        return (sources["init_settings"],)


def _load_settings() -> Settings:
    if os.getenv("ENVIRONMENT") != "test":
        # Packaged releases receive only the selected service's environment.
        configured = Settings(_env_file=None) if os.getenv("DEPLOYMENT_TIER") else Settings()
        if configured.ENVIRONMENT != "test":
            return configured
    return _TestSettings(
        _env_file=None, ENVIRONMENT="test",
        ADMIN_PASSWORD=secrets.token_urlsafe(32),
        JWT_SECRET=secrets.token_urlsafe(48),
    )


settings = _load_settings()
# Storage is fixed for the process, even when a test patches ENVIRONMENT.
_test_storage = TemporaryDirectory(prefix="locallens-tests-") if settings.ENVIRONMENT == "test" else None
TEST_DATA_DIR = Path(_test_storage.name) if _test_storage else None
DATA_DIR = TEST_DATA_DIR or PROJECT_ROOT / "backend" / "data"
