# ruff: noqa: F811 - fixtures are imported by name
"""Who may call what. Every route is listed, so a new one cannot arrive without a decision."""

from uuid import uuid4

import pytest

from app import worker
from app.api import opportunities
from app.main import app
from app.opportunity import job
from tests.fake_claude import FakeClaude
from tests.helpers import add_member, new_org, sign_up
from tests.integration.test_analysis import claude, owner, patterns  # noqa: F401
from tests.integration.test_deletion import approved  # noqa: F401
from tests.integration.test_investigations import pattern  # noqa: F401

# The least a caller needs: signed in, a member of an organization, a writer, or an admin.
ROUTES = {
    "GET /health": "anyone",
    "GET /health/ready": "anyone",
    "GET /me": "user",
    "POST /organizations": "user",
    "POST /invitations/{invitation_id}/accept": "user",
    "GET /dashboard": "member",
    "GET /audit-logs": "admin",
    "GET /projects": "member",
    "POST /projects": "writer",
    "GET /projects/{project_id}": "member",
    "PATCH /projects/{project_id}": "writer",
    "DELETE /projects/{project_id}": "admin",
    "GET /projects/{project_id}/deletion": "admin",
    "GET /projects/{project_id}/analysis": "member",
    "POST /projects/{project_id}/analysis": "writer",
    "GET /projects/{project_id}/patterns": "member",
    "GET /projects/{project_id}/map": "member",
    "GET /projects/{project_id}/investigations": "member",
    "GET /projects/{project_id}/settings": "member",
    "PUT /projects/{project_id}/settings": "writer",
    "GET /projects/{project_id}/sources": "member",
    "POST /projects/{project_id}/sources": "writer",
    "POST /projects/{project_id}/experiences": "writer",
    "GET /patterns/{pattern_id}": "member",
    "POST /patterns/{pattern_id}/investigations": "writer",
    "GET /investigations/{investigation_id}": "member",
    "GET /investigations/{investigation_id}/opportunities": "member",
    "POST /investigations/{investigation_id}/opportunities": "writer",
    "GET /investigations/{investigation_id}/report.{kind}": "member",
    "POST /investigations/{investigation_id}/reviews": "writer",
    "POST /investigations/{investigation_id}/decision": "writer",
    "GET /opportunities": "member",
    "PATCH /opportunities/{opportunity_id}": "writer",
    "GET /reports": "member",
    "GET /sources/{source_id}": "member",
    "DELETE /sources/{source_id}": "admin",
    "GET /sources/{source_id}/deletion": "admin",
    "GET /sources/{source_id}/records": "member",
    "POST /sources/{source_id}/retry": "writer",
    "GET /records/{record_id}/original": "admin",
    "GET /settings": "member",
    "PATCH /settings": "admin",
    "GET /settings/retention": "admin",
    "POST /invitations": "admin",
    "DELETE /invitations/{invitation_id}": "admin",
    "PATCH /members/{member_id}": "admin",
    "DELETE /members/{member_id}": "admin",
}

# Valid bodies, so that a refusal is about the caller and not about the request.
BODIES = {
    "POST /organizations": {"name": "A", "organization_name": "B", "industry": "c"},
    "POST /invitations/{invitation_id}/accept": {"name": "A", "code": "000000000000"},
    "POST /projects": {"name": "A"},
    "PATCH /projects/{project_id}": {"name": "Taken over"},
    "PUT /projects/{project_id}/settings": {"weights": {"severity": 1}, "min_independent": 2},
    "POST /projects/{project_id}/experiences": {"text": "x", "attested": True},
    "POST /investigations/{investigation_id}/reviews": {"item_key": "p", "decision": "reject"},
    "POST /investigations/{investigation_id}/decision": {"decision": "approve", "revision": 0},
    "PATCH /opportunities/{opportunity_id}": {"status": "dismissed"},
    "PATCH /settings": {"name": "Taken over"},
    "POST /invitations": {"email": "x@example.test", "role": "viewer"},
    "PATCH /members/{member_id}": {"role": "viewer"},
}


def call(client, route, ids, auth=None):
    method, path = route.split(" ")
    url = path.format(**ids)
    if route == "GET /settings/retention":
        url += "?days=30"
    extra = {"json": BODIES[route]} if route in BODIES else {}
    if route == "POST /projects/{project_id}/sources":
        extra = {
            "files": {"file": ("z.csv", b"text\nhello\n")},
            "data": {"kind": "experiences", "attested": "true"},
        }
    return client.request(method, url, headers=auth or {}, **extra)


def ids_of(value=None):
    names = ("project", "pattern", "investigation", "opportunity", "source", "record", "member")
    return {f"{n}_id": value or str(uuid4()) for n in (*names, "invitation")} | {"kind": "html"}


def test_every_route_is_listed():
    served = {
        f"{method.upper()} {path}"
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }
    assert served == set(ROUTES)


def test_without_a_token_only_health_answers(client):
    for route, needs in ROUTES.items():
        status = call(client, route, ids_of()).status_code
        assert (status == 401) is (needs != "anyone"), (route, status)


def test_without_an_organization_nothing_of_one_is_reachable(client):
    nobody = sign_up()
    for route, needs in ROUTES.items():
        if needs in ("member", "writer", "admin"):
            r = call(client, route, ids_of(), nobody)
            assert r.status_code == 403, (route, r.text)


@pytest.mark.parametrize("role, allowed", [("viewer", ()), ("analyst", ("writer",))])
def test_a_role_cannot_do_more_than_it_may(client, admin, role, allowed):
    auth = add_member(client, admin, new_org(client), role)
    for route, needs in ROUTES.items():
        if needs in ("writer", "admin"):
            r = call(client, route, ids_of(), auth)
            refused = r.status_code == 403
            assert refused is (needs not in allowed), (route, r.status_code)


def test_another_organization_cannot_touch_anything_by_id(client, approved, admin, monkeypatch):
    auth, project, inv, sources = approved
    monkeypatch.setattr(opportunities, "enqueue_opportunities", worker.propose_opportunities)
    monkeypatch.setattr(opportunities, "is_configured", lambda: True)
    monkeypatch.setattr(job, "make_claude", FakeClaude)
    client.post(f"/investigations/{inv}/opportunities", headers=auth)
    source = sources["marked.csv"]
    client.post("/invitations", headers=auth, json={"email": "p@example.test", "role": "viewer"})
    ids = {
        "project_id": project,
        "pattern_id": patterns(client, auth, project)[0]["id"],
        "investigation_id": inv,
        "opportunity_id": client.get("/opportunities", headers=auth).json()[0]["id"],
        "source_id": source,
        "record_id": client.get(f"/sources/{source}/records", headers=auth).json()["items"][0][
            "id"
        ],
        "member_id": client.get("/me", headers=auth).json()["id"],
        "invitation_id": client.get("/settings", headers=auth).json()["invitations"][0]["id"],
        "kind": "html",
    }
    before = client.get("/dashboard", headers=auth).json()
    outsider = new_org(client)  # an admin, of somewhere else
    for route in ROUTES:
        if "_id}" not in route:
            continue
        r = call(client, route, ids, outsider)
        assert r.status_code == 404, (route, r.status_code, r.text)
    after = client.get("/dashboard", headers=auth).json()
    assert after["pattern_count"] == before["pattern_count"]
    assert len(client.get("/opportunities", headers=auth).json()) >= 1
