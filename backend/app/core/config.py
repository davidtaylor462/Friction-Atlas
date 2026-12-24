from urllib.parse import urlparse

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
    # Changing this stops new uploads matching submitters from earlier ones.
    submitter_hash_secret: str = "local-development-only"

    @model_validator(mode="after")
    def safe_hash_secret(self):
        """With an empty or public key, submitter hashes can be reversed by guessing IDs."""
        local = urlparse(self.supabase_url).hostname in ("127.0.0.1", "localhost")
        default = type(self).model_fields["submitter_hash_secret"].default
        secret = self.submitter_hash_secret
        if not secret or (not local and secret == default):
            raise ValueError("SUBMITTER_HASH_SECRET must be set to a private value")
        return self


settings = Settings()
