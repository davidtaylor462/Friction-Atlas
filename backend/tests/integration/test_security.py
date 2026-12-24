# ruff: noqa: F811 - fixtures are imported by name
"""Regressions from the security review: limits, sign-up and what gets stored."""

import threading
from uuid import uuid4

from app import worker
from app.api import sources
from app.core import config
from app.db.session import pool
from tests.helpers import ORG, new_org, sign_up
from tests.integration.test_analysis import analyze, claude, owner, upload  # noqa: F401
from tests.integration.test_investigations import pattern  # noqa: F401


def org_of(client, auth):
    return client.get("/me", headers=auth).json()["organization"]["id"]


def test_unused_column_names_are_redacted_before_they_are_stored(client, owner):
    auth, project = owner
    upload(client, auth, project, b"text,Jane Doe 415-867-5309,susan@example.com\nhello,1,2\n")
    (source,) = client.get(f"/projects/{project}/sources", headers=auth).json()
    shown = " ".join(source["ignored_columns"])
    assert "Jane" not in shown and "415" not in shown and "susan@" not in shown


def test_an_organization_stops_at_its_daily_ai_limit(client, owner, claude, monkeypatch, admin):
    auth, project = owner
    upload(client, auth, project)
    monkeypatch.setattr(config.settings, "ai_daily_token_limit", 10)
    state = analyze(client, auth, project)["run"]
    # The first answer used 15 tokens, so no second call is made.
    assert state["status"] == "failed" and "daily AI limit" in state["error"]
    assert len(claude.calls) == 1
    r = client.post(f"/projects/{project}/analysis", headers=auth)
    assert (r.status_code, r.json()["detail"]) == (429, "ai_limit_reached")
    # Deleting the project does not give the allowance back.
    assert client.delete(f"/projects/{project}", headers=auth).status_code == 200
    other = client.post("/projects", json={"name": "B"}, headers=auth).json()["id"]
    upload(client, auth, other)
    r = client.post(f"/projects/{other}/analysis", headers=auth)
    assert r.status_code == 429


def test_an_organization_cannot_fill_the_queue(client, owner, claude, monkeypatch):
    auth, _ = owner
    monkeypatch.setattr(config.settings, "max_active_jobs", 1)
    monkeypatch.setattr(sources, "enqueue", lambda *a: None)  # jobs stay queued
    first = client.post("/projects", json={"name": "1"}, headers=auth).json()["id"]
    second = client.post("/projects", json={"name": "2"}, headers=auth).json()["id"]
    upload(client, auth, first)
    r = client.post(
        f"/projects/{second}/sources",
        headers=auth,
        files={"file": ("b.csv", b"text\nhello\n")},
        data={"kind": "experiences", "attested": "true"},
    )
    assert (r.status_code, r.json()["detail"]) == (429, "too_many_jobs")


def test_uploads_cannot_take_every_database_connection(client, owner, monkeypatch):
    assert pool.max_size >= 20
    auth, project = owner
    full = threading.BoundedSemaphore(1)
    full.acquire()
    monkeypatch.setattr(sources, "UPLOAD_SLOTS", full)
    r = client.post(
        f"/projects/{project}/sources",
        headers=auth,
        files={"file": ("a.csv", b"text\nhello\n")},
        data={"kind": "experiences", "attested": "true"},
    )
    assert (r.status_code, r.json()["detail"]) == (429, "server_busy")


def test_sign_up_for_new_organizations_can_be_closed(client, monkeypatch):
    member = new_org(client)
    monkeypatch.setattr(config.settings, "allow_new_organizations", False)
    r = client.post("/organizations", json=ORG, headers=sign_up())
    assert (r.status_code, r.json()["detail"]) == (403, "signup_closed")
    assert client.get("/me", headers=member).json()["organization"]


def test_an_invitation_needs_its_code_and_expires(client, admin):
    boss, person = new_org(client), sign_up()
    email = client.get("/me", headers=person).json()["email"]
    body = {"email": email, "role": "admin"}
    (made,) = client.post("/invitations", headers=boss, json=body).json()["invitations"]
    url = f"/invitations/{made['id']}/accept"
    (offer,) = client.get("/me", headers=person).json()["invitations"]
    assert "code" not in offer  # knowing the address must not reveal it

    wrong = client.post(url, headers=person, json={"name": "B", "code": uuid4().hex[:12]})
    assert wrong.status_code == 404
    admin.execute(
        "update atlas.invitations set expires_at = now() - interval '1 hour' where id = %s",
        (made["id"],),
    )
    late = client.post(url, headers=person, json={"name": "B", "code": made["code"]})
    assert late.status_code == 404
    assert client.get("/me", headers=person).json()["invitations"] == []
    # An expired invitation does not stop a new one.
    (again,) = client.post("/invitations", headers=boss, json=body).json()["invitations"]
    url = f"/invitations/{again['id']}/accept"
    ok = client.post(url, headers=person, json={"name": "B", "code": again["code"].upper()})
    assert ok.status_code == 200, ok.text


def test_retention_still_applies_when_no_admin_is_left(client, owner, admin):
    auth, project = owner
    upload(client, auth, project)
    org = org_of(client, auth)
    admin.execute("update atlas.organizations set retention_days = 1 where id = %s", (org,))
    admin.execute(
        "update atlas.data_sources set created_at = now() - interval '2 days'"
        " where project_id = %s",
        (project,),
    )
    admin.execute("delete from atlas.users where organization_id = %s", (org,))
    worker.apply_retention()
    left = admin.execute(
        "select count(*) from atlas.data_sources where project_id = %s", (project,)
    ).fetchone()[0]
    assert left == 0
