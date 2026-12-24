# ruff: noqa: F811 - fixtures are imported by name
import pytest

from app import worker
from app.api import opportunities
from app.opportunity import job
from tests.helpers import add_member, new_org
from tests.integration.test_analysis import claude, owner  # noqa: F401
from tests.integration.test_investigations import investigate, pattern  # noqa: F401
from tests.integration.test_review import decide, done, review, review_all  # noqa: F401


@pytest.fixture
def approved(client, done, claude, monkeypatch):
    monkeypatch.setattr(opportunities, "enqueue_opportunities", worker.propose_opportunities)
    monkeypatch.setattr(opportunities, "is_configured", lambda: True)
    monkeypatch.setattr(job, "make_claude", lambda: claude)
    auth, project, inv = done
    review_all(client, auth, inv)
    assert decide(client, auth, inv).status_code == 200
    claude.calls.clear()
    return auth, project, inv


def propose(client, auth, inv):
    r = client.post(f"/investigations/{inv}/opportunities", headers=auth)
    assert r.status_code == 202, r.text
    return client.get(f"/investigations/{inv}/opportunities", headers=auth).json()


def listed(client, auth):
    return client.get("/opportunities", headers=auth).json()


def test_proposals_cite_approved_findings_only(client, approved, claude):
    auth, _, inv = approved
    state = propose(client, auth, inv)
    assert (state["status"], state["error"]) == ("completed", None), state
    # The stand-in also proposes one resting on the rejected cause; it is dropped.
    (only,) = state["items"]
    assert only["based_on"] == ["h0"] and only["status"] == "proposed"
    assert only["people_affected"] >= 1 and 0 <= only["score"] <= 100
    ((agent, payload),) = claude.calls
    assert agent == "opportunity"
    assert [i["key"] for i in payload["items"]] == ["p", "f0", "h0"]
    assert "understaffed" not in str(payload)
    assert [o["id"] for o in listed(client, auth)] == [only["id"]]


def test_only_approved_work_gets_proposals(client, approved):
    auth, _, inv = approved
    review(client, auth, inv, "f0", "reject")  # reopens the review
    r = client.post(f"/investigations/{inv}/opportunities", headers=auth)
    assert (r.status_code, r.json()["detail"]) == (409, "not_approved")


def test_a_proposal_goes_stale_when_its_report_does(client, approved):
    auth, _, inv = approved
    (item,) = propose(client, auth, inv)["items"]
    url = f"/opportunities/{item['id']}"
    assert client.patch(url, headers=auth, json={"status": "accepted"}).status_code == 200
    review(client, auth, inv, "f0", "reject")
    assert listed(client, auth)[0]["stale"] is True
    r = client.patch(url, headers=auth, json={"status": "dismissed"})
    assert (r.status_code, r.json()["detail"]) == (409, "opportunity_stale")


def test_deleting_the_source_removes_proposals(client, approved):
    auth, project, inv = approved
    propose(client, auth, inv)
    for source in client.get(f"/projects/{project}/sources", headers=auth).json():
        assert client.delete(f"/sources/{source['id']}", headers=auth).status_code == 200
    assert listed(client, auth) == []


def test_a_failure_is_shown_and_can_be_retried(client, approved, claude):
    auth, _, inv = approved
    claude.fail = "opportunity"
    state = propose(client, auth, inv)
    assert state["status"] == "failed" and "declined" in state["error"]
    claude.fail = None
    assert propose(client, auth, inv)["status"] == "completed"


def test_roles_and_other_organizations(client, approved, admin):
    auth, _, inv = approved
    (item,) = propose(client, auth, inv)["items"]
    viewer, outsider = add_member(client, admin, auth, "viewer"), new_org(client)
    url = f"/opportunities/{item['id']}"
    assert client.post(f"/investigations/{inv}/opportunities", headers=viewer).status_code == 403
    assert client.patch(url, headers=viewer, json={"status": "accepted"}).status_code == 403
    assert client.patch(url, headers=outsider, json={"status": "accepted"}).status_code == 404
    assert client.get(f"/investigations/{inv}/opportunities", headers=outsider).status_code == 404
    assert len(listed(client, viewer)) == 1 and listed(client, outsider) == []
