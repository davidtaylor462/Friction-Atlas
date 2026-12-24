import httpx
import pytest
from billiard.exceptions import SoftTimeLimitExceeded

from app import storage, worker
from app.api import sources
from tests import files
from tests.helpers import PUBLISHABLE, SUPABASE, add_member, new_org, new_project

CSV = (
    b"text,submitter_id,service,reference,phone\n"
    b"Jane Doe at jane@example.org says the permit form is unclear,u1,Permits,T-1,555\n"
    b"The queue took two hours,u1,Permits,T-2,555\n"
    b"Nobody answers the phone,,Utilities,T-3,555\n"
)


@pytest.fixture(autouse=True)
def inline_worker(monkeypatch):
    """Run the job in-process; the real queue is exercised by the browser flow."""
    monkeypatch.setattr(sources, "enqueue", worker.process_source)


@pytest.fixture
def owner(client):
    auth = new_org(client)
    return auth, new_project(client, auth)


def upload(client, auth, project, name="a.csv", data=CSV, kind="experiences", **form):
    return client.post(
        f"/projects/{project}/sources",
        headers=auth,
        files={"file": (name, data)},
        data={"kind": kind, "attested": "true", **form},
    )


def ready(client, auth, response):
    assert response.status_code == 201, response.text
    source = client.get(f"/sources/{response.json()['id']}", headers=auth).json()
    assert source["processing_status"] == "ready", source
    return source


def records(client, auth, source_id):
    return client.get(f"/sources/{source_id}/records", headers=auth).json()


def test_csv_upload_is_redacted_with_provenance(client, owner):
    auth, project = owner
    source = ready(client, auth, upload(client, auth, project))
    assert (source["processed"], source["total"], source["record_count"]) == (3, 3, 3)
    assert source["ignored_columns"] == ["phone"]
    assert source["redactions"] == {"NAME": 1, "EMAIL": 1}
    body = records(client, auth, source["id"])
    first = body["items"][0]
    assert first["text"] == "[NAME] at [EMAIL] says the permit form is unclear"
    assert (first["location"], first["service"], first["reference"]) == ("row 2", "Permits", "T-1")
    assert [i["has_submitter"] for i in body["items"]] == [True, True, False]
    assert "u1" not in str(body)


def test_admin_reads_original_and_it_is_audited(client, owner, admin):
    auth, project = owner
    source = ready(client, auth, upload(client, auth, project))
    record = records(client, auth, source["id"])["items"][0]["id"]
    original = client.get(f"/records/{record}/original", headers=auth)
    assert "jane@example.org" in original.json()["text"]
    actions = [a["action"] for a in client.get("/audit-logs", headers=auth).json()]
    assert actions[:3] == ["original.viewed", "source.processed", "source.uploaded"]
    for role in ("analyst", "viewer"):
        member = add_member(client, admin, auth, role)
        assert client.get(f"/records/{record}/original", headers=member).status_code == 403
        assert records(client, member, source["id"])["total"] == 3


@pytest.mark.parametrize(
    "name,data,location",
    [
        ("policy.txt", b"Bring ID.\n\nCall 415-555-0132 for help.", "line 1"),
        ("policy.pdf", files.pdf("Permit policy"), "page 1"),
        ("policy.docx", files.docx("Permit policy"), "paragraph 1"),
    ],
)
def test_document_upload(client, owner, name, data, location):
    auth, project = owner
    source = ready(client, auth, upload(client, auth, project, name, data, "document"))
    body = records(client, auth, source["id"])
    assert body["items"][0]["location"] == location
    assert "555-0132" not in str(body)
    record = body["items"][0]["id"]
    assert client.get(f"/records/{record}/original", headers=auth).status_code == 200


def test_file_name_is_redacted(client, owner):
    auth, project = owner
    source = ready(client, auth, upload(client, auth, project, "complaint_Jane_Doe.csv"))
    assert "Jane" not in source["source_name"]


def test_bad_file_fails_with_a_message_and_can_be_replaced(client, owner):
    auth, project = owner
    data = b"notes,n\nhello,1\n"
    failed = upload(client, auth, project, data=data)
    source = client.get(f"/sources/{failed.json()['id']}", headers=auth).json()
    assert source["processing_status"] == "failed" and "notes, n" in source["error"]
    again = upload(client, auth, project, data=data, text_column="notes")
    assert ready(client, auth, again)["id"] == source["id"]


@pytest.mark.parametrize(
    "kwargs,status,detail",
    [
        ({"name": "a.exe"}, 422, "CSV or TXT"),
        ({"data": b""}, 422, "empty"),
        ({"data": b"x" * (10 * 1024 * 1024 + 1)}, 413, "file_too_large"),
        ({"attested": "false"}, 422, "attestation_required"),
        ({"kind": "other"}, 422, ""),
    ],
    ids=["extension", "empty", "too-large", "not-attested", "bad-kind"],
)
def test_rejected_uploads(client, owner, kwargs, status, detail):
    auth, project = owner
    r = upload(client, auth, project, **kwargs)
    assert r.status_code == status and detail in str(r.json()["detail"])
    assert client.get(f"/projects/{project}/sources", headers=auth).json() == []


def test_duplicate_file(client, owner):
    auth, project = owner
    ready(client, auth, upload(client, auth, project))
    r = upload(client, auth, project, "other-name.csv")
    assert (r.status_code, r.json()["detail"]) == (409, "duplicate_file")


def test_viewer_and_archived_project_cannot_add_data(client, owner, admin):
    auth, project = owner
    viewer = add_member(client, admin, auth, "viewer")
    assert upload(client, viewer, project).status_code == 403
    client.patch(f"/projects/{project}", json={"status": "archived"}, headers=auth)
    r = upload(client, auth, project)
    assert (r.status_code, r.json()["detail"]) == (409, "project_archived")


def test_queue_down_then_retry_without_duplicates(client, owner, monkeypatch):
    auth, project = owner

    def down(*_):
        raise ConnectionError("redis down")

    monkeypatch.setattr(sources, "enqueue", down)
    source = upload(client, auth, project).json()
    assert source["processing_status"] == "failed" and "queue" in source["error"]
    monkeypatch.setattr(sources, "enqueue", worker.process_source)
    assert client.post(f"/sources/{source['id']}/retry", headers=auth).status_code == 200
    assert records(client, auth, source["id"])["total"] == 3
    # Running the same job again (redelivery) must not duplicate anything.
    me = client.get("/me", headers=auth).json()
    worker.process_source(source["id"], me["organization"]["id"], me["id"])
    assert records(client, auth, source["id"])["total"] == 3
    assert client.post(f"/sources/{source['id']}/retry", headers=auth).status_code == 409


def test_storage_down_leaves_nothing_behind(client, owner, monkeypatch):
    auth, project = owner

    def down(*_):
        raise storage.StorageError("down")

    monkeypatch.setattr(storage, "put", down)
    r = upload(client, auth, project)
    assert (r.status_code, r.json()["detail"]) == (503, "storage_unavailable")
    assert client.get(f"/projects/{project}/sources", headers=auth).json() == []


def test_unexpected_worker_error_is_not_left_processing(client, owner, monkeypatch):
    auth, project = owner

    def boom(*_):
        raise RuntimeError("private detail")

    monkeypatch.setattr(worker.records, "redact_rows", boom)
    r = upload(client, auth, project, "plain.csv")
    source = client.get(f"/sources/{r.json()['id']}", headers=auth).json()
    assert source["processing_status"] == "failed"
    assert "private detail" not in source["error"]


def test_manual_experience(client, owner):
    auth, project = owner
    body = {
        "text": "Email bob@example.org never replied",
        "service": "Housing",
        "submitter_ref": "r9",
        "occurred_on": "2026-05-01",
        "attested": True,
    }
    r = client.post(f"/projects/{project}/experiences", json=body, headers=auth)
    assert r.status_code == 201, r.text
    item = records(client, auth, r.json()["id"])["items"][0]
    assert (item["text"], item["has_submitter"]) == ("Email [EMAIL] never replied", True)
    assert client.get("/dashboard", headers=auth).json()["experience_count"] == 1
    refused = client.post(
        f"/projects/{project}/experiences", json={**body, "attested": False}, headers=auth
    )
    assert refused.status_code == 422


def test_other_organization_sees_nothing(client, owner):
    auth, project = owner
    source = ready(client, auth, upload(client, auth, project))
    record = records(client, auth, source["id"])["items"][0]["id"]
    stranger = new_org(client)
    for path in (
        f"/projects/{project}/sources",
        f"/sources/{source['id']}",
        f"/sources/{source['id']}/records",
        f"/records/{record}/original",
    ):
        assert client.get(path, headers=stranger).status_code == 404, path
    assert upload(client, stranger, project).status_code == 404
    assert client.post(f"/sources/{source['id']}/retry", headers=stranger).status_code == 404


def test_browser_cannot_reach_stored_files(client, owner, admin):
    auth, project = owner
    source = ready(client, auth, upload(client, auth, project))
    path = admin.execute(
        "select storage_path from atlas.data_sources where id = %s", (source["id"],)
    ).fetchone()[0]
    assert storage.get(path) == CSV
    for headers in ({"apikey": PUBLISHABLE}, {"apikey": PUBLISHABLE, **auth}):
        for url in (f"object/sources/{path}", f"object/public/sources/{path}"):
            assert httpx.get(f"{SUPABASE}/storage/v1/{url}", headers=headers).status_code >= 400


def test_headerless_csv_does_not_leak_through_the_error(client, owner):
    auth, project = owner
    data = b"Jane Doe 415-867-5309 jane@example.org says she was evicted,Housing\nmore,x\n"
    r = upload(client, auth, project, data=data)
    body = str(client.get(f"/sources/{r.json()['id']}", headers=auth).json())
    for secret in ("Jane", "867-5309", "jane@", "evicted"):
        assert secret not in body


@pytest.mark.parametrize("chunked", [False, True])
def test_oversized_body_is_refused_before_it_is_read(client, chunked):
    block, count = b"x" * (1024 * 1024), 12
    content = (block for _ in range(count)) if chunked else block * count
    r = client.post(
        "/projects/00000000-0000-0000-0000-000000000000/sources",
        content=content,
        headers={
            "Content-Type": "multipart/form-data; boundary=b",
            "Origin": "http://localhost:3000",
        },
    )
    assert (r.status_code, r.json()["detail"]) == (413, "file_too_large")
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_stale_job_can_be_retried_and_repeated_crashes_give_up(client, owner, admin, monkeypatch):
    auth, project = owner
    monkeypatch.setattr(sources, "enqueue", lambda *_: None)
    source = upload(client, auth, project).json()
    me = client.get("/me", headers=auth).json()
    job = (source["id"], me["organization"]["id"], me["id"])
    admin.execute(
        "update atlas.data_sources set processing_status = 'processing',"
        " updated_at = now() - interval '11 minutes' where id = %s",
        (source["id"],),
    )
    assert client.get(f"/sources/{source['id']}", headers=auth).json()["stale"] is True
    assert client.post(f"/sources/{source['id']}/retry", headers=auth).status_code == 200
    # A job that keeps killing its worker is redelivered, but not for ever.
    admin.execute("update atlas.data_sources set attempts = 3 where id = %s", (source["id"],))
    worker.process_source(*job)
    body = client.get(f"/sources/{source['id']}", headers=auth).json()
    assert body["processing_status"] == "failed" and "several times" in body["error"]


def test_job_over_time_limit_fails_clearly(client, owner, monkeypatch):
    auth, project = owner

    def slow(*_):
        raise SoftTimeLimitExceeded()

    monkeypatch.setattr(worker.records, "redact_rows", slow)
    r = upload(client, auth, project)
    body = client.get(f"/sources/{r.json()['id']}", headers=auth).json()
    assert body["processing_status"] == "failed" and "too long" in body["error"]
    assert worker.celery.conf.task_soft_time_limit < worker.celery.conf.task_time_limit < 600
    assert worker.celery.conf.task_reject_on_worker_lost
