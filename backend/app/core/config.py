from urllib.parse import parse_qs, urlparse

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from the environment or backend/.env. Defaults suit the local Supabase stack only."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://atlas_app:atlas_app_local@127.0.0.1:54322/postgres"
    supabase_url: str = "http://127.0.0.1:54321"
    cors_origins: list[str] = ["http://localhost:3000"]
    # Server-side only. The default is the local stack's shared, public key.
    supabase_secret_key: str = "sb_secret_N7UND0UgjKTVK-Uodkm0Hg_xSvEMPvz"
    redis_url: str = "redis://127.0.0.1:6379/0"
    # Server-side only. Left empty, the SDK also reads the environment or an `ant` sign-in.
    anthropic_api_key: str = ""
    analysis_model: str = "claude-opus-5-6"
    # Input and output tokens one organization may use in 24 hours. 0 removes the limit.
    ai_daily_token_limit: int = 5_000_000
    # How many jobs one organization may have waiting or running: AI jobs, and uploads.
    max_active_jobs: int = 3
    # Whether anyone who signs up may create an organization. Unset: only on this machine.
    allow_new_organizations: bool | None = None
    # API database connections. Keep it under the connection pooler's own limit.
    db_pool_size: int = 20
    # Changing this stops new uploads matching submitters from earlier ones.
    submitter_hash_secret: str = "local-development-only"

    @property
    def local(self) -> bool:
        """Supabase runs on this machine: development, where the public defaults are fine."""
        return urlparse(self.supabase_url).hostname in ("127.0.0.1", "localhost")

    @property
    def signup_open(self) -> bool:
        return self.local if self.allow_new_organizations is None else self.allow_new_organizations

    @model_validator(mode="after")
    def safe_outside_this_machine(self):
        """Refuse to start a hosted installation on settings that anyone can look up."""
        defaults = {name: field.default for name, field in type(self).model_fields.items()}
        secret = self.submitter_hash_secret
        # With an empty or public key, submitter hashes can be reversed by guessing IDs.
        if not secret or (not self.local and secret == defaults["submitter_hash_secret"]):
            raise ValueError("SUBMITTER_HASH_SECRET must be set to a private value")
        if self.local:
            return self
        unsafe = {
            "SUPABASE_URL must use https": urlparse(self.supabase_url).scheme != "https",
            "DATABASE_URL still has the local password": urlparse(self.database_url).password
            == urlparse(defaults["database_url"]).password,
            "DATABASE_URL must verify the server (sslmode=verify-full)": parse_qs(
                urlparse(self.database_url).query
            ).get("sslmode", [""])[0]
            not in ("verify-full", "verify-ca"),
            "SUPABASE_SECRET_KEY must be the hosted project's secret key": self.supabase_secret_key
            in ("", defaults["supabase_secret_key"]),
            "CORS_ORIGINS must list only https addresses": not all(
                origin.startswith("https://") for origin in self.cors_origins
            ),
        }
        problems = [message for message, wrong in unsafe.items() if wrong]
        if problems:
            raise ValueError("; ".join(problems))
        return self


settings = Settings()
