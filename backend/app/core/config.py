from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from the environment or backend/.env. Defaults suit the local Supabase stack only."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://atlas_app:atlas_app_local@127.0.0.1:54322/postgres"
    supabase_url: str = "http://127.0.0.1:54321"
    cors_origins: list[str] = ["http://localhost:3000"]


settings = Settings()
