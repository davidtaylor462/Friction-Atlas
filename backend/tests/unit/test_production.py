"""A hosted installation must not start, or stay open, with settings meant for one machine."""

import os
import subprocess
import sys

import pytest

from app.core.config import Settings

HOSTED = {
    "supabase_url": "https://abc.supabase.co",
    "database_url": "postgresql://atlas_app:Long-private-value@db.abc.supabase.co:5432/postgres"
    "?sslmode=verify-full",
    "supabase_secret_key": "sb_secret_private",
    "submitter_hash_secret": "another-private-value",
    "cors_origins": ["https://atlas.example.gov"],
}


def test_a_complete_hosted_configuration_is_accepted():
    assert Settings(_env_file=None, **HOSTED).local is False
    assert Settings(_env_file=None).local is True


@pytest.mark.parametrize(
    "name, value",
    [
        ("database_url", Settings.model_fields["database_url"].default),
        ("database_url", "postgresql://atlas_app:atlas_app_local@db.abc.supabase.co/postgres"),
        ("supabase_url", "http://abc.supabase.co"),
        ("database_url", "postgresql://atlas_app:Long-private-value@db.abc.supabase.co/postgres"),
        ("supabase_secret_key", Settings.model_fields["supabase_secret_key"].default),
        ("supabase_secret_key", ""),
        ("cors_origins", ["http://atlas.example.gov"]),
        ("cors_origins", ["*"]),
        ("cors_origins", ["http://localhost:3000"]),
    ],
)
def test_a_local_default_stops_a_hosted_start(name, value):
    with pytest.raises(ValueError, match=name.upper()):
        Settings(_env_file=None, **{**HOSTED, name: value})


def test_the_hosted_api_publishes_no_documentation():
    env = {**os.environ} | {
        k.upper(): v if isinstance(v, str) else f'["{v[0]}"]' for k, v in HOSTED.items()
    }
    code = "from app.main import app; print(app.docs_url, app.redoc_url, app.openapi_url)"
    done = subprocess.run(
        [sys.executable, "-c", code], check=False, env=env, capture_output=True, text=True
    )
    assert done.stdout.strip() == "None None None", done.stderr[-500:]
