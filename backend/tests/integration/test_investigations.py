# ruff: noqa: F811 - fixtures are imported by name
import pytest

from app import worker
from app.analysis import job
from app.api import investigations
from app.investigation import job as investigation_job
from tests.helpers import add_member, new_org
from tests.integration.test_analysis import (
    analyze,
    claude,  # noqa: F401
    fake_embed,
    owner,  # noqa: F401
    patterns,
    upload,
)

REAL_CLAUDE = job.make_claude
POLICY = b"Each department keeps its own list of requirements.\n\nCounters open at nine."


@pytest.fixture
def pattern(client, owner, claude, monkeypatch):
    monkeypatch.setattr(investigations, "enqueue_investigation", worker.investigate_pattern)
    monkeypatch.setattr(investigations, "is_configured", lambda: True)
    monkeypatch.setattr(investigation_job, "embed", fake_embed)
    auth, project = owner
    upload(client, auth, project)
    r = client.post(
        f"/projects/{project}/sources",
        headers=auth,
        files={"file": ("policy.txt", POLICY)},
        data={"kind": "document", "attested": "true"},
    )
    assert r.status_code == 201, r.text
    analyze(client, auth, project)
    claude.calls.clear()
    return auth, project, patterns(client, auth, project)[0]["id"]


def investigate(client, auth, pattern_id):
    r = client.post(f"/patterns/{pattern_id}/investigations", headers=auth)
    assert r.status_code == 202, r.text
    return client.get(f"/investigations/{r.json()['id']}", headers=auth).json()


def test_investigation_reports_hypotheses_and_flags_the_unsupported_one(
    client, pattern, claude, admin
):
    auth, project, pattern_id = pattern
    result = investigate(client, auth, pattern_id)
    assert (result["status"], result["outcome"]) == ("completed", "needs_review"), result
    good, planted = result["report"]["hypotheses"]
    assert (good["verdict"], planted["verdict"]) == ("supported", "unsupported")
    (bad,) = [c for c in result["citations"] if not c["valid"]]
    assert bad["item_key"] == "h1"
    cited = next(c for c in result["citations"] if c["valid"])
    assert cited["source_name"] == "a.csv" and cited["location"].startswith("row ")
    assert cited["quote"] in cited["text"]
    assert [agent for agent, _ in claude.calls] == ["investigation", "verification"]
    assert result["input_tokens"] > 0

    logged = admin.execute(
        "select agent from atlas.agent_runs where investigation_id = %s order by created_at",
        (result["id"],),
    ).fetchall()
    assert logged == [("investigation",), ("verification",)]
    assert (
        admin.execute(
            "select count(*) from atlas.chunk_embeddings where project_id = %s", (project,)
        ).fetchone()[0]
        > 0
    )
    actions = [a["action"] for a in client.get("/audit-logs", headers=auth).json()]
    assert actions[:2] == ["investigation.completed", "investigation.started"]
    listed = client.get(f"/projects/{project}/investigations", headers=auth).json()
    assert [i["id"] for i in listed] == [result["id"]]
    dashboard = client.get("/dashboard", headers=auth).json()
    assert (dashboard["investigations_active"], dashboard["investigations_to_review"]) == (0, 1)


def test_an_investigation_outlives_a_reanalysis(client, pattern):
    auth, project, pattern_id = pattern
    first = investigate(client, auth, pattern_id)
    upload(client, auth, project, b"text,submitter_id\nThe requirements moved,u40\n", "n.csv")
    analyze(client, auth, project)
    again = client.get(f"/investigations/{first['id']}", headers=auth).json()
    assert again["pattern_id"] is None and again["report"] == first["report"]
    (replaced,) = patterns(client, auth, project)
    detail = client.get(f"/patterns/{replaced['id']}", headers=auth).json()
    assert [i["id"] for i in detail["investigations"]] == [first["id"]]


@pytest.mark.parametrize("agent", ["investigation", "verification"])
def test_a_failed_step_leaves_no_report(client, pattern, claude, agent):
    auth, _, pattern_id = pattern
    claude.fail = agent
    result = investigate(client, auth, pattern_id)
    assert result["status"] == "failed" and "declined" in result["error"]
    assert (result["report"], result["outcome"], result["citations"]) == (None, None, [])


def test_missing_documents_and_unrun_contradiction_search_are_stated(
    client, owner, claude, monkeypatch
):
    monkeypatch.setattr(investigations, "enqueue_investigation", worker.investigate_pattern)
    monkeypatch.setattr(investigations, "is_configured", lambda: True)
    monkeypatch.setattr(investigation_job, "embed", fake_embed)
    auth, project = owner
    upload(client, auth, project)
    analyze(client, auth, project)
    claude.run_tools = silent(claude)
    result = investigate(client, auth, patterns(client, auth, project)[0]["id"])
    text = " ".join(result["warnings"])
    assert "No documents" in text and "contrary evidence" in text


def silent(fake):
    """The stand-in investigator, without searching."""
    original = type(fake).run_tools

    def run(*args, **kwargs):
        args = list(args)
        args[4] = lambda *_: "[]"
        return original(fake, *args, **kwargs)

    return run


def test_second_start_refused_credential_role_and_tenant(client, pattern, monkeypatch, admin):
    auth, _, pattern_id = pattern
    url = f"/patterns/{pattern_id}/investigations"
    viewer = add_member(client, admin, auth, "viewer")
    assert client.post(url, headers=viewer).status_code == 403
    other = new_org(client)
    assert client.post(url, headers=other).status_code == 404
    monkeypatch.setattr(investigations, "enqueue_investigation", lambda *_: None)
    started = client.post(url, headers=auth)
    assert started.status_code == 202
    again = client.post(url, headers=auth)
    assert (again.status_code, again.json()["detail"]) == (409, "investigation_running")
    assert client.get(f"/investigations/{started.json()['id']}", headers=other).status_code == 404
    monkeypatch.setattr(investigations, "is_configured", lambda: False)
    missing = client.post(url, headers=auth)
    assert (missing.status_code, missing.json()["detail"]) == (503, "ai_not_configured")


def test_a_worker_without_a_credential_and_a_queue_outage(client, pattern, monkeypatch):
    auth, _, pattern_id = pattern
    monkeypatch.setattr(job, "make_claude", REAL_CLAUDE)
    monkeypatch.setattr(job, "is_configured", lambda: False)
    assert "not configured" in investigate(client, auth, pattern_id)["error"]

    def down(*_):
        raise ConnectionError

    monkeypatch.setattr(investigations, "enqueue_investigation", down)
    assert "queue" in investigate(client, auth, pattern_id)["error"]


def test_a_job_replaced_while_running_saves_nothing(client, pattern, claude, monkeypatch, admin):
    auth, project, pattern_id = pattern
    original = claude.parse

    def replaced_meanwhile(agent, *args):
        if agent == "verification":
            admin.execute(
                "update atlas.investigations set status = 'failed', error = 'Replaced'"
                " where project_id = %s",
                (project,),
            )
        return original(agent, *args)

    monkeypatch.setattr(claude, "parse", replaced_meanwhile)
    result = investigate(client, auth, pattern_id)
    assert (result["status"], result["error"], result["report"]) == ("failed", "Replaced", None)
    assert result["citations"] == []


def test_deleting_a_source_withdraws_what_rested_on_it(client, pattern, admin):
    auth, project, pattern_id = pattern
    before = investigate(client, auth, pattern_id)
    assert before["report"]["hypotheses"][0]["verdict"] == "supported"
    admin.execute(
        "delete from atlas.data_sources where project_id = %s and source_name = 'a.csv'",
        (project,),
    )
    after = client.get(f"/investigations/{before['id']}", headers=auth).json()
    assert not any(c["valid"] or c["quote"] for c in after["citations"] if c["item_key"] == "h0")
    hypothesis = after["report"]["hypotheses"][0]
    assert (hypothesis["verdict"], hypothesis["confidence"]) == ("unsupported", "low")
    assert "deleted" in " ".join(after["warnings"])
