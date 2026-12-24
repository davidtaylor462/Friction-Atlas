import numpy as np
import pytest

from app import worker
from app.agents.client import AgentError
from app.analysis import job
from app.api import analysis, sources
from tests.fake_claude import FakeClaude, topic
from tests.helpers import add_member, new_org, new_project

REAL_CLAUDE = job.make_claude

VECTORS = {"requirements": [1, 0, 0], "status": [0, 1, 0], "hours": [0, 0, 1], "other": [1, 1, 1]}


def fake_embed(texts):
    rows = np.zeros((len(texts), 384))
    for row, text in zip(rows, texts, strict=True):
        row[:3] = VECTORS[topic(text)]
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def csv(*rows):
    return "\n".join(["text,submitter_id,service", *rows]).encode()


DATA = csv(
    *[f"The requirements were wrong for case {n},u{n},Permits" for n in range(5)],
    "The requirements were wrong again,u0,Housing",
    "My status is unknown,u9,Permits",
    "Thank you for the quick help,u8,Permits",
)


@pytest.fixture
def claude(monkeypatch):
    fake = FakeClaude()
    monkeypatch.setattr(sources, "enqueue", worker.process_source)
    monkeypatch.setattr(analysis, "enqueue_analysis", worker.analyze_project)
    monkeypatch.setattr(analysis, "is_configured", lambda: True)
    monkeypatch.setattr(job, "make_claude", lambda: fake)
    monkeypatch.setattr(job, "embed", fake_embed)
    return fake


@pytest.fixture
def owner(client, claude):
    auth = new_org(client)
    return auth, new_project(client, auth)


def upload(client, auth, project, data=DATA, name="a.csv"):
    r = client.post(
        f"/projects/{project}/sources",
        headers=auth,
        files={"file": (name, data)},
        data={"kind": "experiences", "attested": "true"},
    )
    assert r.status_code == 201, r.text


def analyze(client, auth, project):
    r = client.post(f"/projects/{project}/analysis", headers=auth)
    assert r.status_code == 202, r.text
    return client.get(f"/projects/{project}/analysis", headers=auth).json()


def patterns(client, auth, project, **params):
    return client.get(f"/projects/{project}/patterns", headers=auth, params=params).json()


def test_analysis_produces_patterns_with_sources(client, owner, claude, admin):
    auth, project = owner
    upload(client, auth, project)
    state = analyze(client, auth, project)
    run = state["run"]
    assert (run["status"], run["pattern_count"], run["skipped_count"]) == ("completed", 1, 0), run
    assert (state["record_count"], state["analyzed_count"]) == (8, 8)
    assert run["input_tokens"] > 0

    (pattern,) = patterns(client, auth, project)
    assert (pattern["status"], pattern["independent_submitters"], pattern["frequency"]) == (
        "recurring",
        5,
        5,
    )
    detail = client.get(f"/patterns/{pattern['id']}", headers=auth).json()
    # Five counted reports, and the resubmission shown but not counted.
    assert sorted(e["kind"] for e in detail["experiences"]) == ["duplicate"] + ["member"] * 5
    first = detail["experiences"][0]
    assert first["source_name"] == "a.csv" and first["location"].startswith("row ")

    dashboard = client.get("/dashboard", headers=auth).json()
    assert (dashboard["pattern_count"], dashboard["recurring_count"]) == (1, 1)
    assert dashboard["top_patterns"][0]["id"] == pattern["id"]
    logged = admin.execute(
        "select agent, status from atlas.agent_runs where project_id = %s order by created_at",
        (project,),
    ).fetchall()
    assert logged == [("extraction", "ok"), ("discovery", "ok")]
    actions = [a["action"] for a in client.get("/audit-logs", headers=auth).json()]
    assert actions[:2] == ["analysis.completed", "analysis.started"]


def test_search_and_filter(client, owner):
    auth, project = owner
    upload(client, auth, project)
    analyze(client, auth, project)
    assert len(patterns(client, auth, project, q="REQUIRE")) == 1
    assert patterns(client, auth, project, q="zzz") == []
    assert patterns(client, auth, project, q="%") == []
    assert patterns(client, auth, project, status="emerging") == []


def test_rerun_sends_only_new_records_and_replaces_patterns(client, owner, claude):
    auth, project = owner
    upload(client, auth, project)
    analyze(client, auth, project)
    first = patterns(client, auth, project)[0]["id"]
    claude.calls.clear()
    upload(client, auth, project, csv("The requirements changed for me too,u20,Parks"), "b.csv")
    analyze(client, auth, project)
    sent = [p["records"] for agent, p in claude.calls if agent == "extraction"]
    assert [len(records) for records in sent] == [1]
    (pattern,) = patterns(client, auth, project)
    assert pattern["independent_submitters"] == 6 and pattern["id"] != first


def test_failed_run_reports_why_and_keeps_earlier_patterns(client, owner, claude):
    auth, project = owner
    upload(client, auth, project)
    analyze(client, auth, project)
    upload(client, auth, project, csv("The requirements moved,u30,Parks"), "c.csv")
    claude.fail = "discovery"
    run = analyze(client, auth, project)["run"]
    assert run["status"] == "failed" and "declined" in run["error"]
    assert len(patterns(client, auth, project)) == 1


def test_one_refused_record_is_skipped_and_counted(client, owner, claude, monkeypatch):
    auth, project = owner
    upload(client, auth, project)
    original = claude.parse

    def refuse_one(agent, system, payload, schema, effort):
        if any("status" in r.get("text", "") for r in payload.get("records", [])):
            raise AgentError("The model declined the request.", splittable=True)
        return original(agent, system, payload, schema, effort)

    monkeypatch.setattr(claude, "parse", refuse_one)
    state = analyze(client, auth, project)
    assert (state["run"]["status"], state["run"]["skipped_count"]) == ("completed", 1)
    assert state["analyzed_count"] == 7


def test_second_start_is_refused_and_a_silent_run_is_replaced(client, owner, monkeypatch, admin):
    auth, project = owner
    upload(client, auth, project)
    monkeypatch.setattr(analysis, "enqueue_analysis", lambda *_: None)
    analyze(client, auth, project)
    again = client.post(f"/projects/{project}/analysis", headers=auth)
    assert (again.status_code, again.json()["detail"]) == (409, "analysis_running")
    old = admin.execute(
        "update atlas.analysis_runs set updated_at = now() - interval '4 hours'"
        " where project_id = %s returning id, organization_id, started_by",
        (project,),
    ).fetchone()
    assert client.get(f"/projects/{project}/analysis", headers=auth).json()["run"]["stale"]
    assert client.post(f"/projects/{project}/analysis", headers=auth).status_code == 202
    # The replaced job, delivered late, must not write anything.
    worker.analyze_project(*(str(value) for value in old))
    assert patterns(client, auth, project) == []


def test_queue_outage_is_reported(client, owner, monkeypatch):
    auth, project = owner
    upload(client, auth, project)

    def down(*_):
        raise ConnectionError

    monkeypatch.setattr(analysis, "enqueue_analysis", down)
    run = analyze(client, auth, project)["run"]
    assert run["status"] == "failed" and "queue" in run["error"]


def test_start_is_refused_without_credential_or_records_or_role(client, owner, monkeypatch, admin):
    auth, project = owner
    url = f"/projects/{project}/analysis"
    empty = client.post(url, headers=auth)
    assert (empty.status_code, empty.json()["detail"]) == (422, "no_records")
    upload(client, auth, project)
    viewer = add_member(client, admin, auth, "viewer")
    assert client.post(url, headers=viewer).status_code == 403
    monkeypatch.setattr(analysis, "is_configured", lambda: False)
    missing = client.post(url, headers=auth)
    assert (missing.status_code, missing.json()["detail"]) == (503, "ai_not_configured")
    assert client.get(url, headers=auth).json()["configured"] is False
    assert client.get(url, headers=auth).json()["run"] is None


def test_other_organizations_see_nothing(client, owner):
    auth, project = owner
    upload(client, auth, project)
    analyze(client, auth, project)
    pattern = patterns(client, auth, project)[0]["id"]
    other = new_org(client)
    assert client.get(f"/patterns/{pattern}", headers=other).status_code == 404
    for path in ("analysis", "patterns"):
        assert client.get(f"/projects/{project}/{path}", headers=other).status_code == 404
    assert client.post(f"/projects/{project}/analysis", headers=other).status_code == 404
    assert client.get("/dashboard", headers=other).json()["pattern_count"] == 0


def test_a_rerun_with_nothing_new_costs_nothing(client, owner, claude):
    auth, project = owner
    upload(client, auth, project)
    analyze(client, auth, project)
    claude.calls.clear()
    run = analyze(client, auth, project)["run"]
    assert claude.calls == []
    assert (run["status"], run["pattern_count"], run["input_tokens"]) == ("completed", 1, 0)


def test_a_worker_without_a_credential_says_so(client, owner, monkeypatch):
    auth, project = owner
    upload(client, auth, project)
    monkeypatch.setattr(job, "make_claude", REAL_CLAUDE)
    monkeypatch.setattr(job, "is_configured", lambda: False)
    run = analyze(client, auth, project)["run"]
    assert run["status"] == "failed" and "not configured" in run["error"]
    assert run["skipped_count"] == 0


def test_a_long_run_continues_by_itself(client, owner, claude, monkeypatch):
    auth, project = owner
    upload(
        client, auth, project, csv(*[f"The status of case {n} is unknown,u{n}," for n in range(25)])
    )
    slices = []

    def again(*args):
        slices.append(args)
        worker.analyze_project(*args)

    monkeypatch.setattr(job, "DEADLINE", 0)
    monkeypatch.setattr(worker, "enqueue_analysis", again)
    state = analyze(client, auth, project)
    assert state["run"]["status"] == "completed", state
    assert state["analyzed_count"] == 25 and len(slices) == 3
    assert [agent for agent, _ in claude.calls] == ["extraction"] * 3 + ["discovery"]


def test_service_names_come_only_from_the_data(client, owner):
    auth, project = owner
    upload(
        client, auth, project, csv(*[f"The status of case {n} is unknown,u{n}," for n in range(6)])
    )
    analyze(client, auth, project)
    (pattern,) = patterns(client, auth, project)
    assert pattern["services"] == [] and pattern["scores"]["reach"] is None


def test_a_run_waiting_its_turn_is_not_called_dead(client, owner, monkeypatch, admin):
    auth, project = owner
    upload(client, auth, project)
    monkeypatch.setattr(analysis, "enqueue_analysis", lambda *_: None)
    analyze(client, auth, project)
    admin.execute(
        "update atlas.analysis_runs set updated_at = now() - interval '1 hour'"
        " where project_id = %s",
        (project,),
    )
    assert not client.get(f"/projects/{project}/analysis", headers=auth).json()["run"]["stale"]
    assert client.post(f"/projects/{project}/analysis", headers=auth).status_code == 409


def test_analyses_do_not_queue_ahead_of_uploads():
    routes = worker.celery.conf.task_routes
    assert {r["queue"] for r in routes.values()} == {"analysis"}
    assert set(routes) == {"analyze_project", "investigate_pattern", "propose_opportunities"}
