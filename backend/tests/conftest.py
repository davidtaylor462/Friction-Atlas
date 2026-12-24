"""Tests run against the local Supabase stack (`supabase start`)."""

import os
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app

ADMIN_URL = os.getenv(
    "TEST_ADMIN_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:54322/postgres"
)
APP_URL = os.getenv(
    "DATABASE_URL", "postgresql://atlas_app:atlas_app_local@127.0.0.1:54322/postgres"
)


@pytest.fixture
def admin():
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        yield conn


def make_tenant(admin, label: str, role: str = "admin") -> dict:
    user_id, org_id, project_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    email = f"{label}-{user_id.hex[:8]}@example.test"
    admin.execute("insert into auth.users (id, email) values (%s, %s)", (user_id, email))
    admin.execute(
        "insert into atlas.organizations (id, name, industry) values (%s, %s, 'municipal')",
        (org_id, f"Org {label}"),
    )
    admin.execute(
        "insert into atlas.users (id, organization_id, name, email, role) values (%s,%s,%s,%s,%s)",
        (user_id, org_id, label, email, role),
    )
    admin.execute(
        "insert into atlas.projects (id, organization_id, name) values (%s, %s, %s)",
        (project_id, org_id, f"Project {label}"),
    )
    admin.execute(
        "insert into atlas.audit_logs (organization_id, user_id, action, resource_type, resource_id)"
        " values (%s, %s, 'project.created', 'project', %s)",
        (org_id, user_id, project_id),
    )
    return {"user": user_id, "org": org_id, "project": project_id, "email": email}


@pytest.fixture(scope="session")
def client():
    # One per run: the connection pool cannot be reopened once the app shuts it down.
    with TestClient(app) as c:
        yield c
