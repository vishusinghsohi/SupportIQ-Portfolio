from __future__ import annotations

import os
import re
from urllib.parse import parse_qs, urlsplit
from dataclasses import dataclass, field


def _flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    if value.strip().lower() in {"1", "true", "yes", "on"}:
        return True
    if value.strip().lower() in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean")


@dataclass(frozen=True)
class Settings:
    environment: str = field(default_factory=lambda: os.getenv("SUPPORTIQ_ENV", "development").strip().lower())
    database_url: str = field(default_factory=lambda: os.getenv("SUPPORTIQ_DATABASE_URL", ""), repr=False)
    db_pool_size: int = field(default_factory=lambda: int(os.getenv("SUPPORTIQ_DB_POOL_SIZE", "5")))
    db_max_overflow: int = field(default_factory=lambda: int(os.getenv("SUPPORTIQ_DB_MAX_OVERFLOW", "10")))
    db_pool_timeout: float = field(default_factory=lambda: float(os.getenv("SUPPORTIQ_DB_POOL_TIMEOUT", "30")))
    auth_enabled: bool = field(default_factory=lambda: _flag("SUPPORTIQ_AUTH_ENABLED", True))
    jwt_secret: str = field(default_factory=lambda: os.getenv("SUPPORTIQ_JWT_SECRET", ""), repr=False)
    demo_password: str = field(default_factory=lambda: os.getenv("SUPPORTIQ_DEMO_PASSWORD", ""), repr=False)
    seed_demo_data: bool = field(default_factory=lambda: _flag("SUPPORTIQ_SEED_DEMO_DATA", False))
    auto_create_schema: bool = field(default_factory=lambda: _flag("SUPPORTIQ_AUTO_CREATE_SCHEMA", False))
    jwt_expiry_minutes: int = int(os.getenv("SUPPORTIQ_JWT_EXPIRY_MINUTES", "60"))
    triage_confidence_threshold: float = float(os.getenv("SUPPORTIQ_TRIAGE_CONFIDENCE_THRESHOLD", "0.78"))
    model_artifact_path: str = os.getenv("SUPPORTIQ_MODEL_ARTIFACT_PATH", "ml/artifacts/triage_models.joblib")
    api_requests_per_minute: int = int(os.getenv("SUPPORTIQ_RATE_LIMIT", "300"))
    login_requests_per_minute: int = int(os.getenv("SUPPORTIQ_LOGIN_RATE_LIMIT", "20"))
    semantic_search: bool = field(default_factory=lambda: _flag("SUPPORTIQ_SEMANTIC_SEARCH", False))
    rag_provider: str = os.getenv("SUPPORTIQ_RAG_PROVIDER", "none").strip().lower()
    rag_model: str = os.getenv("SUPPORTIQ_RAG_MODEL", "").strip()
    rag_min_similarity: float = float(os.getenv("SUPPORTIQ_RAG_MIN_SIMILARITY", "0.43"))
    ollama_url: str = os.getenv("SUPPORTIQ_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""), repr=False)
    provider_timeout: float = float(os.getenv("SUPPORTIQ_PROVIDER_TIMEOUT", "20"))
    public_origin: str = field(default_factory=lambda: os.getenv("SUPPORTIQ_PUBLIC_ORIGIN", "").rstrip("/"))
    registration_enabled: bool = field(default_factory=lambda: _flag("SUPPORTIQ_REGISTRATION_ENABLED", True))
    portfolio_self_service: bool = field(default_factory=lambda: _flag("SUPPORTIQ_PORTFOLIO_SELF_SERVICE", False))
    email_delivery_verified: bool = field(default_factory=lambda: _flag("SUPPORTIQ_EMAIL_DELIVERY_VERIFIED", False))
    email_provider: str = field(default_factory=lambda: os.getenv("SUPPORTIQ_EMAIL_PROVIDER", "smtp").strip().lower())
    acs_email_endpoint: str = field(default_factory=lambda: os.getenv("SUPPORTIQ_ACS_EMAIL_ENDPOINT", "").rstrip("/"))
    brevo_api_key: str = field(default_factory=lambda: os.getenv("SUPPORTIQ_BREVO_API_KEY", ""), repr=False)
    smtp_host: str = os.getenv("SUPPORTIQ_SMTP_HOST", "")
    smtp_port: int = int(os.getenv("SUPPORTIQ_SMTP_PORT", "587"))
    smtp_username: str = os.getenv("SUPPORTIQ_SMTP_USERNAME", "")
    smtp_password: str = field(default_factory=lambda: os.getenv("SUPPORTIQ_SMTP_PASSWORD", ""), repr=False)
    smtp_sender: str = os.getenv("SUPPORTIQ_SMTP_SENDER", "")
    allow_external_ai: bool = field(default_factory=lambda: _flag("SUPPORTIQ_ALLOW_EXTERNAL_AI", False))
    cors_origins: tuple[str, ...] = tuple(
        origin.strip() for origin in os.getenv(
            "SUPPORTIQ_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",") if origin.strip()
    )

    def __post_init__(self) -> None:
        if self.environment not in {"demo", "test", "development", "production"}:
            raise ValueError("SUPPORTIQ_ENV must be demo, test, development or production")
        local_demo = self.environment in {"demo", "test"}
        if local_demo:
            if not self.database_url:
                object.__setattr__(self, "database_url", "sqlite:///./supportiq_demo.db")
            if not self.jwt_secret:
                object.__setattr__(self, "jwt_secret", "development-only-change-me-use-an-env-secret")
            if not self.demo_password:
                object.__setattr__(self, "demo_password", "ChangeMe_LocalOnly")
        if not self.database_url:
            raise ValueError("SUPPORTIQ_DATABASE_URL is required")
        if self.db_pool_size < 1 or self.db_max_overflow < 0 or not 0 < self.db_pool_timeout <= 300:
            raise ValueError("Configure a positive database pool size and timeout, with nonnegative overflow")
        if not local_demo:
            if not self.auth_enabled or self.seed_demo_data:
                raise ValueError("Authentication bypass and demo seeding require demo or test mode")
            if len(self.jwt_secret.strip()) < 32 or self.jwt_secret.startswith(("development-only", "replace-with")):
                raise ValueError("Configure a strong SUPPORTIQ_JWT_SECRET")
        if self.environment == "production" and (
            not self.database_url.startswith("postgresql") or self.auto_create_schema or "*" in self.cors_origins
        ):
            raise ValueError("Production requires PostgreSQL, Alembic and explicit CORS origins")
        if self.environment == "production":
            origin = urlsplit(self.public_origin)
            if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
                or origin.path or origin.query or origin.fragment):
                raise ValueError("Production requires an HTTPS SUPPORTIQ_PUBLIC_ORIGIN")
            if any(item != self.public_origin for item in self.cors_origins):
                raise ValueError("Production CORS origins must match SUPPORTIQ_PUBLIC_ORIGIN")
            if "verify-full" not in parse_qs(urlsplit(self.database_url).query).get("sslmode", []):
                raise ValueError("Production database connections require sslmode=verify-full")
            if self.rag_provider != "none" and not self.allow_external_ai:
                raise ValueError("Enable external processing explicitly before configuring an AI provider")
        if min(self.api_requests_per_minute, self.login_requests_per_minute, self.jwt_expiry_minutes) < 1:
            raise ValueError("Rate limits and token lifetime must be positive")
        if self.email_provider not in {"smtp", "brevo", "acs"}:
            raise ValueError("SUPPORTIQ_EMAIL_PROVIDER must be smtp, brevo or acs")
        if self.email_provider == "acs" and not re.fullmatch(
            r"https://(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+communication\.azure\.com", self.acs_email_endpoint
        ):
            raise ValueError("Configure the verified Azure Communication Services HTTPS endpoint")
        if self.portfolio_self_service and (self.registration_enabled or self.email_delivery_verified):
            if not self.account_email_ready:
                raise ValueError("Portfolio account email requires a verified, authenticated sender")
        if self.rag_provider not in {"none", "ollama", "openai"}:
            raise ValueError("SUPPORTIQ_RAG_PROVIDER must be none, ollama or openai")
        if not 0 < self.triage_confidence_threshold <= 1:
            raise ValueError("Triage confidence threshold must be in (0, 1]")
        if self.provider_timeout <= 0 or not 0 < self.rag_min_similarity <= 1:
            raise ValueError("RAG timeout and cosine threshold must be positive")
        if self.rag_provider != "none" and (not self.semantic_search or not self.rag_model or len(self.rag_model) > 100):
            raise ValueError("A RAG provider requires semantic search and a configured model identifier")

    @property
    def account_email_ready(self) -> bool:
        authenticated = {"brevo": self.brevo_api_key, "acs": self.acs_email_endpoint,
                         "smtp": self.smtp_host and self.smtp_username and self.smtp_password}[self.email_provider]
        return bool(self.email_delivery_verified and self.public_origin and self.smtp_sender and authenticated)


settings = Settings()
