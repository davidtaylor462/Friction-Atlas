# ruff: noqa: F811 - fixtures are imported by name
import httpx
import psycopg
import pytest

from app.core import auth, config
from tests.conftest import ADMIN_URL
from tests.helpers import ORG, add_member, new_org, sign_up
from tests.integration.test_analysis import analyze, claude, owner, patterns, upload  # noqa: F401


def email_of(client, auth):
    return client.get("/me", headers=auth).json()["email"]


def settings(client, auth):
    return client.get("/settings", headers=auth).json()


def invite(client, auth, email, role="analyst"):
    return client.post("/invitations", headers=auth, json={"email": email, "role": role})


def accept(client, auth, invitation):
    with psycopg.connect(ADMIN_URL) as conn:  # the admin would pass this on
        row = conn.execute(
            "select code from atlas.invitations where id = %s", (invitation,)
        ).fetchone()
    body = {"name": "Bo", "code": row[0] if row else "gone"}
    return client.post(f"/invitations/{invitation}/accept", headers=auth, json=body)


def test_an_invited_person_joins_with_the_invited_role(client):
    admin_auth, person = new_org(client), sign_up()
    r = invite(client, admin_auth, email_of(client, person).upper(), "analyst")
    assert r.status_code == 201, r.text
    (offer,) = client.get("/me", headers=person).json()["invitations"]
    assert (offer["organization_name"], offer["role"]) == ("City of Test", "analyst")
    assert accept(client, person, offer["id"]).status_code == 200
    me = client.get("/me", headers=person).json()
    assert (me["role"], me["name"], me["invitations"]) == ("analyst", "Bo", [])
    after = settings(client, admin_auth)
    assert len(after["members"]) == 2 and after["invitations"] == []


def test_an_invitation_is_only_for_the_person_named(client):
    admin_auth, person, stranger = new_org(client), sign_up(), sign_up()
    invite(client, admin_auth, email_of(client, person))
    (offer,) = client.get("/me", headers=person).json()["invitations"]
    assert client.get("/me", headers=stranger).json()["invitations"] == []
    assert accept(client, stranger, offer["id"]).status_code == 404
    # Someone who already belongs somewhere cannot be moved.
    other = new_org(client)
    assert invite(client, admin_auth, email_of(client, other)).status_code == 201
    mine = [
        i
        for i in settings(client, admin_auth)["invitations"]
        if i["email"] == email_of(client, other)
    ]
    assert accept(client, other, mine[0]["id"]).status_code == 409


def test_only_admins_manage_members_and_settings(client, admin):
    auth = new_org(client)
    analyst = add_member(client, admin, auth, "analyst")
    me = client.get("/me", headers=analyst).json()["id"]
    assert invite(client, analyst, "x@example.test").status_code == 403
    assert (
        client.patch(f"/members/{me}", headers=analyst, json={"role": "admin"}).status_code == 403
    )
    assert client.patch("/settings", headers=analyst, json={"name": "Mine"}).status_code == 403
    seen = settings(client, analyst)
    assert len(seen["members"]) == 2 and seen["invitations"] == []
    outsider = new_org(client)
    assert (
        client.patch(f"/members/{me}", headers=outsider, json={"role": "viewer"}).status_code == 404
    )
    assert client.delete(f"/members/{me}", headers=outsider).status_code == 404


def test_the_last_admin_stays_and_a_removed_member_loses_access(client, admin):
    auth = new_org(client)
    me = client.get("/me", headers=auth).json()["id"]
    for r in (
        client.patch(f"/members/{me}", headers=auth, json={"role": "viewer"}),
        client.delete(f"/members/{me}", headers=auth),
    ):
        assert (r.status_code, r.json()["detail"]) == (409, "last_admin")
    analyst = add_member(client, admin, auth, "analyst")
    them = client.get("/me", headers=analyst).json()["id"]
    assert (
        client.patch(f"/members/{them}", headers=auth, json={"role": "viewer"}).status_code == 200
    )
    assert client.delete(f"/members/{them}", headers=auth).status_code == 200
    assert client.get("/projects", headers=analyst).status_code == 403
    actions = [a["action"] for a in client.get("/audit-logs", headers=auth).json()]
    assert actions[:2] == ["member.removed", "member.role_changed"]


def test_retention_that_would_delete_needs_the_count_confirmed(client, owner, admin):
    auth, project = owner
    upload(client, auth, project)
    admin.execute(
        "update atlas.data_sources set created_at = now() - interval '40 days'"
        " where project_id = %s",
        (project,),
    )
    assert client.get("/settings/retention?days=30", headers=auth).json() == {"sources": 1}
    r = client.patch("/settings", headers=auth, json={"retention_days": 30})
    assert (r.status_code, r.json()["detail"]) == (409, "retention_would_delete")
    body = {"retention_days": 30, "confirm_deletion": 1}
    assert client.patch("/settings", headers=auth, json=body).status_code == 200
    assert settings(client, auth)["organization"]["retention_days"] == 30
    off = client.patch("/settings", headers=auth, json={"retention_days": None})
    assert off.json()["organization"]["retention_days"] is None
    assert client.patch("/settings", headers=auth, json={"retention_days": 0}).status_code == 422


def test_settings_say_which_model_is_used_and_never_the_key(client):
    auth = new_org(client)
    ai = settings(client, auth)["ai"]
    assert set(ai) == {"configured", "model"} and ai["model"].startswith("claude-")


def test_changing_weights_reorders_at_once(client, owner, claude):
    auth, project = owner
    upload(client, auth, project)
    analyze(client, auth, project)
    url = f"/projects/{project}/settings"
    start = client.get(url, headers=auth).json()
    assert start["min_independent"] == 5 and start["weights"]["severity"] == 0.25

    only_severity = dict.fromkeys(start["weights"], 0) | {"severity": 1}
    r = client.put(url, headers=auth, json={"weights": only_severity, "min_independent": 3})
    assert r.status_code == 200, r.text
    (p,) = patterns(client, auth, project)
    assert p["priority"] == p["scores"]["severity"] == 0.5
    assert p["high_priority"] is False
    assert client.get(url, headers=auth).json()["min_independent"] == 3


@pytest.mark.parametrize(
    "change",
    [
        {"weights": {"severity": -1}},
        {"weights": {"severity": 0}},
        {"weights": {"income": 1}},
        {"min_independent": 1},
    ],
)
def test_bad_project_settings_are_refused(client, owner, change):
    auth, project = owner
    body = {"weights": {"severity": 1}, "min_independent": 5, **change}
    r = client.put(f"/projects/{project}/settings", headers=auth, json=body)
    assert r.status_code == 422, r.text


@pytest.mark.parametrize("how", ["removed", "demoted"])
def test_invitations_do_not_outlive_the_admin_who_sent_them(client, how):
    first, second, spare = new_org(client), sign_up(), sign_up()
    invite(client, first, email_of(client, second), "admin")
    accept(client, second, client.get("/me", headers=second).json()["invitations"][0]["id"])
    assert invite(client, second, email_of(client, spare), "admin").status_code == 201

    member = client.get("/me", headers=second).json()["id"]
    if how == "removed":
        r = client.delete(f"/members/{member}", headers=first)
    else:
        r = client.patch(f"/members/{member}", headers=first, json={"role": "viewer"})
    assert r.status_code == 200, r.text
    assert client.get("/me", headers=spare).json()["invitations"] == []
    assert settings(client, first)["invitations"] == []


def test_an_invited_person_cannot_create_an_organization_by_accident(client):
    admin_auth, person = new_org(client), sign_up()
    invite(client, admin_auth, email_of(client, person))
    r = client.post("/organizations", headers=person, json=ORG)
    assert (r.status_code, r.json()["detail"]) == (409, "invitation_waiting")
    assert client.get("/me", headers=person).json()["invitations"]
    r = client.post("/organizations", headers=person, json={**ORG, "decline_invitations": True})
    assert r.status_code == 201, r.text


@pytest.mark.parametrize("autoconfirm, status", [(True, 503), (False, 200), (None, 503)])
def test_hosted_invitations_need_supabase_to_confirm_emails(
    client, monkeypatch, autoconfirm, status
):
    admin_auth, person = new_org(client), sign_up()
    invite(client, admin_auth, email_of(client, person))
    (offer,) = client.get("/me", headers=person).json()["invitations"]

    def answer(url, **kwargs):
        if autoconfirm is None:
            raise httpx.ConnectError("unreachable")
        body = {"mailer_autoconfirm": autoconfirm}
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(config.settings, "supabase_url", "https://abc.supabase.co")
    monkeypatch.setattr(auth.httpx, "get", answer)
    assert accept(client, person, offer["id"]).status_code == status
