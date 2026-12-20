import os
import tempfile
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "AgentCore API"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./agentcore.db"
    checkpoint_backend: str = "auto"
    checkpoint_db_path: str = str(BACKEND_DIR / "agentcore_checkpoints.sqlite")
    checkpoint_postgres_url: str | None = None
    db_connect_timeout_seconds: int = 10
    auto_run_migrations: bool = True
    llm_provider: str = "none"
    llm_model: str = ""
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_timeout_seconds: float = 20.0

    # Authentication & Authorization
    auth_mode: str = "development"  # development | oidc_jwt
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    oidc_discovery_url: str | None = None
    oidc_ca_bundle: str | None = None
    oidc_public_key_pem: str | None = None
    oidc_jwt_secret: str | None = None
    oidc_algorithms: str = "RS256,ES256,HS256"
    oidc_customer_id_claim: str = "customer_id"
    oidc_roles_claim: str = "roles"
    approval_proof_ttl_seconds: int = 300
    trusted_proxy_hosts: str = "127.0.0.1,::1"

    # Browser HttpOnly session & CSRF protection settings
    session_signing_secret: str | None = None
    dev_session_signing_secret: str = "dev-only-session-signing-secret"
    session_ttl_seconds: int = 3600
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cookie_customer_name: str = "agentcore_customer_session"
    cookie_reviewer_name: str = "agentcore_reviewer_session"
    cookie_csrf_name: str = "agentcore_csrf"

    # Development-only auth settings (isolated to ENVIRONMENT=development & AUTH_MODE=development)
    dev_reviewer_tokens: str = (
        "dev-reviewer-token=ops-lead:reviewer,dev-admin-token=sec-admin:admin"
    )
    dev_mcp_token: str = "dev-mcp-token"
    dev_approval_signing_secret: str = "dev-only-approval-signing-secret"
    mcp_auth_token: str | None = None
    approval_signing_secret: str | None = None
    mcp_server_url: str | None = None
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8001
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Public portfolio demo & HTTP rate limiting controls
    public_demo_mode: bool = False
    rate_limit_enabled: bool = True
    rate_limit_window_seconds: int = 60
    rate_limit_auth_max_requests: int = 30
    rate_limit_write_max_requests: int = 60
    rate_limit_read_max_requests: int = 240

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def effective_mcp_token(self) -> str:
        if self.mcp_auth_token and self.mcp_auth_token.strip():
            return self.mcp_auth_token.strip()
        if not self.is_production and self.auth_mode.strip().lower() == "development":
            return self.dev_mcp_token.strip()
        return ""

    @property
    def effective_approval_signing_secret(self) -> str:
        if self.approval_signing_secret and self.approval_signing_secret.strip():
            return self.approval_signing_secret.strip()
        if not self.is_production and self.auth_mode.strip().lower() == "development":
            return self.dev_approval_signing_secret.strip()
        return ""

    @property
    def effective_session_signing_secret(self) -> str:
        if self.session_signing_secret and self.session_signing_secret.strip():
            return self.session_signing_secret.strip()
        if not self.is_production and self.auth_mode.strip().lower() == "development":
            return self.dev_session_signing_secret.strip()
        return ""

    @property
    def is_serverless(self) -> bool:
        return bool(
            os.getenv("VERCEL")
            or os.getenv("VERCEL_ENV")
            or os.getenv("AWS_LAMBDA_FUNCTION_NAME")
        )

    @property
    def effective_cookie_secure(self) -> bool:
        return bool(
            self.is_production
            or self.cookie_secure
            or os.getenv("VERCEL_ENV") == "production"
        )

    @model_validator(mode="after")
    def _normalize_runtime_paths(self) -> "Settings":
        cleaned_db = self.database_url.strip().strip('"').strip("'")
        self.database_url = cleaned_db or "sqlite:///./agentcore.db"
        if self.is_serverless:
            tmp_dir = Path(tempfile.gettempdir())
            if self.database_url.startswith("sqlite:///./"):
                rel_name = self.database_url[len("sqlite:///./") :]
                if rel_name:
                    self.database_url = f"sqlite:///{(tmp_dir / rel_name).as_posix()}"
            elif self.database_url in ("sqlite:///agentcore.db", "sqlite://"):
                self.database_url = f"sqlite:///{(tmp_dir / 'agentcore.db').as_posix()}"
            cp_path = Path(self.checkpoint_db_path)
            if not cp_path.is_absolute() or cp_path.parent == BACKEND_DIR:
                self.checkpoint_db_path = str(tmp_dir / cp_path.name)
        return self

    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), ".env"),
        extra="ignore",
    )


settings = Settings()
