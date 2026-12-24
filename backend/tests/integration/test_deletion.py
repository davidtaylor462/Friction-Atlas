# ruff: noqa: F811 - fixtures are imported by name
from threading import Thread
from uuid import uuid4

import pytest

from app import deletion, records, storage, worker
from app.db.context import transaction
from tests.helpers import add_member, new_org
from tests.integration.test_analysis import analyze, claude, csv, owner, patterns, upload  # noqa: F401
from tests.integration.test_investigations import investigate, pattern  # noqa: F401
from tests.integration.test_review import decide, review_all


def marked(word):
    return csv(*[f"The requirements were wrong at {word} {n},z{n},Permits" for n in range(3)])


@pytest.fixture
def approved(client, pattern):
    """An approved investigation that read a file we are about to delete."""
    auth, project, _ = pattern
    word = f"zebra{uuid4().hex[:10]}"  # the database keeps other tests' rows
    upload(client, auth, project, marked(word), "marked.csv")
    analyze(client, auth, project)
    inv = investigate(client, auth, patterns(client, auth, project)[0]["id"])["id"]
    review_all(client, auth, inv)
    assert decide(client, auth, inv).status_code == 200
    sources = client.get(f"/projects/{project}/sources", headers=auth).json()
    ids = {s["source_name"]: s["id"] for s in sources}
    return auth, project, inv, {**ids, "word": word}


def rows_mentioning(admin, word):
    """Every table of ours that still holds the word anywhere."""
    tables = admin.execute(
        "select tablename from pg_tables where schemaname = 'atlas' order by 1"
    ).fetchall()
    return [
        table
        for (table,) in tables
        if admin.execute(
            f"select 1 from atlas.{table} t where t::text ilike %s limit 1", (f"%{word}%",)
        ).fetchone()
    ]


def storage_path(admin, source_id):
    return admin.execute(
        "select storage_path from atlas.data_sources where id = %s", (source_id,)
    ).fetchone()[0]


def test_deleting_a_source_leaves_none_of_its_words(client, approved, admin):
    auth, project, inv, ids = approved
    path = storage_path(admin, ids["marked.csv"])
    assert storage.get(path) == marked(ids["word"])
    before = rows_mentioning(admin, ids["word"])
    assert {"experiences", "experience_originals", "agent_runs"} <= set(before), before

    plan = client.get(f"/sources/{ids['marked.csv']}/deletion", headers=auth).json()
    assert (plan["records"], plan["investigations"], plan["reports"]) == (3, 1, 1)
    assert plan["patterns"] >= 1
    r = client.delete(f"/sources/{ids['marked.csv']}", headers=auth)
    assert r.status_code == 200, r.text
    assert r.json() == plan

    assert rows_mentioning(admin, ids["word"]) == []
    with pytest.raises(storage.StorageError):
        storage.get(path)
    assert client.get(f"/investigations/{inv}", headers=auth).status_code == 404
    assert client.get("/reports", headers=auth).json() == []
    left = client.get(f"/projects/{project}/sources", headers=auth).json()
    assert {s["source_name"] for s in left} == {"a.csv", "policy.txt"}
    assert client.get("/audit-logs", headers=auth).json()[0]["action"] == "source.deleted"


def test_the_next_analysis_rebuilds_from_what_is_left(client, approved, claude):
    auth, project, _, ids = approved
    client.delete(f"/sources/{ids['marked.csv']}", headers=auth)
    claude.calls.clear()
    analyze(client, auth, project)
    (only,) = patterns(client, auth, project)
    # The sixth report is the same person again, so it is not counted.
    assert (only["frequency"], only["independent_submitters"]) == (5, 5)
    agents = {agent for agent, _ in claude.calls}
    assert "discovery" in agents and "extraction" not in agents


def test_only_an_admin_of_the_organization_can_delete(client, approved, admin):
    auth, project, _, ids = approved
    analyst = add_member(client, admin, auth, "analyst")
    outsider = new_org(client)
    for path in (f"/sources/{ids['a.csv']}", f"/projects/{project}"):
        assert client.delete(path, headers=analyst).status_code == 403
        assert client.get(f"{path}/deletion", headers=analyst).status_code == 403
        assert client.delete(path, headers=outsider).status_code == 404
    assert storage.get(storage_path(admin, ids["a.csv"]))


@pytest.mark.parametrize("table", ["analysis_runs", "investigations"])
def test_nothing_is_deleted_while_a_job_runs(client, approved, admin, table):
    auth, project, _, ids = approved
    admin.execute(
        f"update atlas.{table} set status = 'running', updated_at = now() where id ="
        f" (select id from atlas.{table} where project_id = %s order by created_at desc limit 1)",
        (project,),
    )
    for path in (f"/sources/{ids['a.csv']}", f"/projects/{project}"):
        r = client.delete(path, headers=auth)
        assert (r.status_code, r.json()["detail"]) == (409, "deletion_busy"), path


def test_deleting_a_project_removes_everything_in_it(client, approved, admin):
    auth, project, _, ids = approved
    path = storage_path(admin, ids["marked.csv"])
    plan = client.get(f"/projects/{project}/deletion", headers=auth).json()
    assert (plan["sources"], plan["reports"]) == (3, 1)
    assert client.delete(f"/projects/{project}", headers=auth).status_code == 200
    assert rows_mentioning(admin, ids["word"]) == []
    with pytest.raises(storage.StorageError):
        storage.get(path)
    assert client.get(f"/projects/{project}", headers=auth).status_code == 404


def test_retention_deletes_only_what_is_older_than_allowed(client, approved, admin):
    auth, project, _, ids = approved
    org = client.get("/me", headers=auth).json()["organization"]["id"]
    other, other_project = new_org(client), None
    other_project = client.post("/projects", json={"name": "B"}, headers=other).json()["id"]
    upload(client, other, other_project)
    admin.execute(
        "update atlas.data_sources set created_at = now() - interval '40 days'"
        " where id = %s or project_id = %s",
        (ids["marked.csv"], other_project),
    )
    worker.apply_retention()  # no period is set anywhere for these two organizations
    assert rows_mentioning(admin, ids["word"])

    admin.execute("update atlas.organizations set retention_days = 30 where id = %s", (org,))
    worker.apply_retention()
    assert rows_mentioning(admin, ids["word"]) == []
    left = client.get(f"/projects/{project}/sources", headers=auth).json()
    assert {s["source_name"] for s in left} == {"a.csv", "policy.txt"}
    assert len(client.get(f"/projects/{other_project}/sources", headers=other).json()) == 1
    assert "source.expired" in [a["action"] for a in client.get("/audit-logs", headers=auth).json()]


def who(client, auth):
    me = client.get("/me", headers=auth).json()
    return me["organization"]["id"], me["id"]


def source_id(client, auth, project, name):
    sources = client.get(f"/projects/{project}/sources", headers=auth).json()
    return next(s["id"] for s in sources if s["source_name"] == name)


def record_ids(admin, source):
    query = "select id from atlas.experiences where data_source_id = %s order by id"
    return admin.execute(query, (source,)).fetchall()


def test_a_run_that_outlived_its_window_writes_nothing_back(client, owner, claude, admin):
    auth, project = owner
    word = f"zebra{uuid4().hex[:10]}"
    upload(client, auth, project, marked(word), "marked.csv")
    source = source_id(client, auth, project, "marked.csv")
    org, user = who(client, auth)

    def delete_mid_call(agent, data):
        claude.edit = None
        admin.execute(
            "update atlas.analysis_runs set updated_at = now() - interval '16 minutes'"
            " where project_id = %s",
            (project,),
        )
        with transaction(org, user) as conn:
            deletion.delete(conn, project, [source])
        return data

    claude.edit = delete_mid_call
    analyze(client, auth, project)
    assert claude.edit is None
    assert rows_mentioning(admin, word) == []


def test_reuploading_during_a_delete_leaves_no_file_behind(client, owner, admin, monkeypatch):
    auth, project = owner
    data = marked(f"zebra{uuid4().hex[:10]}")
    upload(client, auth, project, data, "marked.csv")
    source = source_id(client, auth, project, "marked.csv")
    path = storage_path(admin, source)
    admin.execute(
        "update atlas.data_sources set processing_status = 'failed' where id = %s", (source,)
    )
    real = storage.delete

    def delete_while_reuploading(target):
        real(target)
        again = Thread(target=upload, args=(client, auth, project, data, "marked.csv"))
        again.start()
        again.join(timeout=2)  # it has to wait for this delete to finish
        threads.append(again)

    threads: list[Thread] = []
    monkeypatch.setattr(storage, "delete", delete_while_reuploading)
    assert client.delete(f"/sources/{source}", headers=auth).status_code == 200
    threads[0].join(timeout=30)
    with pytest.raises(storage.StorageError):
        storage.get(path)


def test_a_processed_source_is_not_processed_again(client, owner, admin):
    auth, project = owner
    upload(client, auth, project)
    source = source_id(client, auth, project, "a.csv")
    before = record_ids(admin, source)
    worker.process_source(source, *who(client, auth))
    assert record_ids(admin, source) == before


def test_two_deliveries_at_once_write_the_records_once(client, owner, admin, monkeypatch):
    auth, project = owner
    job = (*who(client, auth),)
    real, ran = records.redact_rows, []

    def second_delivery_finishes_first(*args):
        if not ran:
            ran.append(True)
            worker.process_source(str(source_id(client, auth, project, "a.csv")), *job)
            ran.append(record_ids(admin, source_id(client, auth, project, "a.csv")))
        return real(*args)

    monkeypatch.setattr(records, "redact_rows", second_delivery_finishes_first)
    upload(client, auth, project)
    assert record_ids(admin, source_id(client, auth, project, "a.csv")) == ran[1]


def test_turning_retention_off_stops_the_deletions_still_to_come(client, owner, admin, monkeypatch):
    auth, project = owner
    upload(client, auth, project)
    upload(client, auth, project, marked("later"), "b.csv")
    org, _ = who(client, auth)
    admin.execute(
        "update atlas.data_sources set created_at = now() - interval '40 days'"
        " where project_id = %s",
        (project,),
    )
    admin.execute("update atlas.organizations set retention_days = 30 where id = %s", (org,))
    real = deletion.delete

    def delete_then_turn_off(conn, project_id, source_ids):
        real(conn, project_id, source_ids)
        if str(project_id) == project:
            admin.execute(
                "update atlas.organizations set retention_days = null where id = %s", (org,)
            )

    monkeypatch.setattr(deletion, "delete", delete_then_turn_off)
    worker.apply_retention()
    assert len(client.get(f"/projects/{project}/sources", headers=auth).json()) == 1
