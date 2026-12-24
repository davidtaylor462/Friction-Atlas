import time
import uuid

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from app.db import session
from app.main import app

SUPABASE = "http://127.0.0.1:54321"
# The local stack's shared, public default key.
PUBLISHABLE = "sb_publishable_ACJWlzQHlZjBrEguHvfOxg_3BJgxAaH"

ORG = {"name": "Ada", "organization_name": "City of Test", "industry": "municipal"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def sign_up() -> dict:
    r = httpx.post(
        f"{SUPABASE}/auth/v1/signup",
        headers={"apikey": PUBLISHABLE},
        json={"email": f"{uuid.uuid4().hex}@example.test", "password": "correct-horse-battery"},
    )
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def new_org(client) -> dict:
    auth = sign_up()
    assert client.post("/organizations", json=ORG, headers=auth).status_code == 201
    return auth


def new_project(client, auth, name="Permits") -> str:
    r = client.post("/projects", json={"name": name}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/me", "/projects", "/dashboard", "/audit-logs"])
def test_requires_token(client, path):
    assert client.get(path).status_code == 401


def test_rejects_forged_token(client):
    real = sign_up()["Authorization"].split()[1]
    claims = jwt.decode(real, options={"verify_signature": False})
    forged = jwt.encode(
        claims,
        ec.generate_private_key(ec.SECP256R1()),
        algorithm="ES256",
        headers={"kid": jwt.get_unverified_header(real)["kid"]},
    )
    assert client.get("/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


@pytest.mark.parametrize("token", ["garbage", "a.b.c"])
def test_rejects_malformed_token(client, token):
    assert client.get("/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_me_before_setup(client):
    body = client.get("/me", headers=sign_up()).json()
    assert body["organization"] is None and body["role"] is None


@pytest.mark.parametrize("path", ["/projects", "/dashboard", "/audit-logs"])
def test_tenant_route_before_setup(client, path):
    r = client.get(path, headers=sign_up())
    assert (r.status_code, r.json()["detail"]) == (403, "organization_required")


def test_register_then_create_project(client):
    auth = new_org(client)
    me = client.get("/me", headers=auth).json()
    assert (me["role"], me["organization"]["name"]) == ("admin", "City of Test")
    project_id = new_project(client, auth)
    assert [p["id"] for p in client.get("/projects", headers=auth).json()] == [project_id]
    assert client.get(f"/projects/{project_id}", headers=auth).json()["name"] == "Permits"
    assert client.get("/dashboard", headers=auth).json()["project_count"] == 1


def test_update_project(client):
    auth = new_org(client)
    project_id = new_project(client, auth)
    r = client.patch(f"/projects/{project_id}", json={"status": "archived"}, headers=auth)
    assert (r.status_code, r.json()["status"], r.json()["name"]) == (200, "archived", "Permits")


def test_register_twice(client):
    auth = new_org(client)
    assert client.post("/organizations", json=ORG, headers=auth).status_code == 409


@pytest.mark.parametrize("bad", ["", "   ", "x" * 201, "a\u0000b"])
def test_invalid_names(client, bad):
    auth = sign_up()
    r = client.post("/organizations", json={**ORG, "organization_name": bad}, headers=auth)
    assert r.status_code == 422
    auth = new_org(client)
    assert client.post("/projects", json={"name": bad}, headers=auth).status_code == 422


def test_patch_rejects_null(client):
    auth = new_org(client)
    project_id = new_project(client, auth)
    r = client.patch(f"/projects/{project_id}", json={"name": None}, headers=auth)
    assert r.status_code == 422


def test_cross_org_project(client):
    a, b = new_org(client), new_org(client)
    theirs = new_project(client, b, "Secret")
    assert client.get(f"/projects/{theirs}", headers=a).status_code == 404
    r = client.patch(f"/projects/{theirs}", json={"name": "hijacked"}, headers=a)
    assert r.status_code == 404
    assert client.get("/projects", headers=a).json() == []
    dashboard = client.get("/dashboard", headers=a).json()
    assert dashboard["project_count"] == 0
    assert theirs not in {x["resource_id"] for x in dashboard["recent_activity"]}
    assert client.get(f"/projects/{theirs}", headers=b).json()["name"] == "Secret"


def test_malformed_id(client):
    assert client.get("/projects/not-a-uuid", headers=new_org(client)).status_code == 422


@pytest.mark.parametrize("role,expected", [("viewer", 403), ("analyst", 201)])
def test_write_permission_by_role(client, admin, role, expected):
    owner = new_org(client)
    org_id = client.get("/me", headers=owner).json()["organization"]["id"]
    member = sign_up()
    me = client.get("/me", headers=member).json()
    admin.execute(
        "insert into atlas.users (id, organization_id, name, email, role) values (%s,%s,'M',%s,%s)",
        (me["id"], org_id, me["email"], role),
    )
    assert client.post("/projects", json={"name": "P"}, headers=member).status_code == expected
    assert client.get("/projects", headers=member).status_code == 200
    assert client.get("/audit-logs", headers=member).status_code == 403


def test_writes_are_audited(client):
    auth = new_org(client)
    project_id = new_project(client, auth)
    client.patch(f"/projects/{project_id}", json={"description": "d"}, headers=auth)
    actions = [x["action"] for x in client.get("/audit-logs", headers=auth).json()]
    assert actions == ["project.updated", "project.created", "organization.created"]


def test_data_api_does_not_expose_tables(client):
    auth = new_org(client)
    for headers in ({"apikey": PUBLISHABLE}, {"apikey": PUBLISHABLE, **auth}):
        for profile in ("atlas", "public"):
            r = httpx.get(
                f"{SUPABASE}/rest/v1/projects", headers={**headers, "Accept-Profile": profile}
            )
            assert r.status_code >= 400, r.text


def test_recovers_after_database_drops_connections(client, admin):
    auth = new_org(client)
    admin.execute(
        "select pg_terminate_backend(pid) from pg_stat_activity where usename = 'atlas_app'"
    )
    assert client.get("/projects", headers=auth).status_code == 200


def test_deleted_account_with_live_token(client, admin):
    auth = sign_up()
    user_id = client.get("/me", headers=auth).json()["id"]
    admin.execute("delete from auth.users where id = %s", (user_id,))
    assert client.post("/organizations", json=ORG, headers=auth).status_code == 401


def test_database_outage_is_a_prompt_readable_503(client, monkeypatch):
    auth = sign_up()
    unreachable = ConnectionPool(
        "postgresql://x:x@127.0.0.1:1/x", timeout=session.pool.timeout, open=True
    )
    monkeypatch.setattr(session, "pool", unreachable)
    started = time.monotonic()
    r = client.get("/me", headers={**auth, "Origin": "http://localhost:3000"})
    unreachable.close()
    assert (r.status_code, r.json()["detail"]) == (503, "database_unavailable")
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert time.monotonic() - started < 10
