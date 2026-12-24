"""Uploading data and reading what was extracted from it."""

import hashlib
import logging
import threading
from pathlib import PurePath
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from app import limits, records, storage
from app.db.session import TenantDb, TenantSession, require_role
from app.ingestion import MAX_FILE_BYTES, IngestError, Item, check_extension
from app.records import redact_file_name
from app.schemas import ExperienceCreate, Records, Source
from app.worker import enqueue

router = APIRouter()
# Storing a file holds a database connection, so only so many may do it at once.
UPLOAD_SLOTS = threading.BoundedSemaphore(4)
log = logging.getLogger(__name__)
Writer = require_role("admin", "analyst")

QUEUE_DOWN = "The processing queue is unavailable. Retry in a moment."
# A job silent for this long is treated as lost and may be retried.
STALE = "10 minutes"

SELECT = """
select s.*, coalesce(
    case when s.kind = 'experiences'
        then (select count(*) from atlas.experiences e where e.data_source_id = s.id)
        else (select count(*) from atlas.document_chunks c where c.data_source_id = s.id)
    end, 0) as record_count,
    s.processing_status = 'processing' and s.updated_at < now() - interval '10 minutes' as stale
from atlas.data_sources s
"""


def _source(db: TenantDb, source_id: UUID) -> dict:
    row = db.conn.execute(f"{SELECT} where s.id = %s", (source_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "source_not_found")
    return row


def _project(db: TenantDb, project_id: UUID, *, writable: bool = False) -> None:
    # Writing takes a shared lock on the project, so it waits for a deletion in progress.
    lock = " for share" if writable else ""
    row = db.conn.execute(
        f"select status from atlas.projects where id = %s{lock}", (project_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "project_not_found")
    if writable and row["status"] == "archived":
        raise HTTPException(409, "project_archived")


def _start(db: TenantDb, source_id: UUID) -> dict:
    """Commit first, so the worker can see the row, then queue the job."""
    db.conn.commit()
    try:
        enqueue(str(source_id), str(db.org_id), str(db.identity.user_id))
    except Exception:
        log.exception("could not queue source %s", source_id)
        db.set_context()
        db.conn.execute(
            "update atlas.data_sources set processing_status = 'failed', error = %s where id = %s",
            (QUEUE_DOWN, source_id),
        )
        db.conn.commit()
    db.set_context()
    return _source(db, source_id)


@router.get("/projects/{project_id}/sources", response_model=list[Source])
def list_sources(project_id: UUID, db: TenantDb = TenantSession):
    _project(db, project_id)
    return db.conn.execute(
        f"{SELECT} where s.project_id = %s order by s.created_at desc", (project_id,)
    ).fetchall()


@router.post("/projects/{project_id}/sources", response_model=Source, status_code=201)
def upload_source(
    project_id: UUID,
    file: UploadFile = File(),
    kind: Literal["experiences", "document"] = Form(),
    attested: bool = Form(False),
    text_column: str = Form("", max_length=200),
    db: TenantDb = Writer,
):
    _project(db, project_id, writable=True)
    if not attested:
        raise HTTPException(422, "attestation_required")
    data = file.file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, "file_too_large")
    try:
        extension = check_extension(file.filename or "", kind)
    except IngestError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not data.strip():
        raise HTTPException(422, "The file is empty.")

    limits.require_upload(db.conn)
    digest = hashlib.sha256(data).hexdigest()
    existing = db.conn.execute(
        "select id, processing_status, storage_path from atlas.data_sources"
        " where project_id = %s and sha256 = %s for update",
        (project_id, digest),
    ).fetchone()
    if existing:
        if existing["processing_status"] != "failed":
            raise HTTPException(409, "duplicate_file")
        # Uploading a failed file again retries it, possibly with another text column.
        source_id, path = existing["id"], existing["storage_path"]
        db.conn.execute(
            "update atlas.data_sources set kind = %s, source_type = %s, text_column = %s,"
            " processing_status = 'queued', error = null, updated_at = now() where id = %s",
            (kind, extension[1:], text_column.replace("\x00", "").strip() or None, source_id),
        )
    else:
        source_id = uuid4()
        path = f"{db.org_id}/{project_id}/{source_id}{extension}"
        try:
            db.conn.execute(
                "insert into atlas.data_sources (id, organization_id, project_id, kind,"
                " source_type, source_name, sha256, storage_path, text_column, attested_by)"
                " values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    source_id,
                    db.org_id,
                    project_id,
                    kind,
                    extension[1:],
                    redact_file_name(
                        PurePath((file.filename or "upload").replace("\x00", "")).name[-200:]
                    ),
                    digest,
                    path,
                    text_column.replace("\x00", "").strip() or None,
                    db.identity.user_id,
                ),
            )
        except UniqueViolation as exc:
            raise HTTPException(409, "duplicate_file") from exc
    if not UPLOAD_SLOTS.acquire(blocking=False):
        raise HTTPException(429, "server_busy")  # rolls the row back
    try:
        storage.put(path, data)
    except storage.StorageError as exc:
        log.error("storage unavailable: %s", exc)
        raise HTTPException(503, "storage_unavailable") from exc  # rolls the row back
    finally:
        UPLOAD_SLOTS.release()
    db.audit("source.uploaded", "data_source", source_id)
    return _start(db, source_id)


@router.post("/sources/{source_id}/retry", response_model=Source)
def retry_source(source_id: UUID, db: TenantDb = Writer):
    _source(db, source_id)
    db.conn.execute(
        "select 1 from atlas.projects p join atlas.data_sources s on s.project_id = p.id"
        " where s.id = %s for share of p",
        (source_id,),
    )
    limits.require_upload(db.conn)
    claimed = db.conn.execute(
        "update atlas.data_sources set processing_status = 'queued', error = null,"
        " attempts = 0, updated_at = now() where id = %s and storage_path is not null and"
        " (processing_status in ('failed', 'queued')"
        f"  or (processing_status = 'processing' and updated_at < now() - interval '{STALE}'))"
        " returning id",
        (source_id,),
    ).fetchone()
    if claimed is None:
        raise HTTPException(409, "nothing_to_retry")
    db.audit("source.retried", "data_source", source_id)
    return _start(db, source_id)


@router.post("/projects/{project_id}/experiences", response_model=Source, status_code=201)
def add_experience(project_id: UUID, body: ExperienceCreate, db: TenantDb = Writer):
    _project(db, project_id, writable=True)
    found: dict[str, int] = {}
    item = Item(
        body.text,
        "manual entry",
        body.submitter_ref or None,
        body.service or None,
        body.occurred_on,
    )
    row = records.redact_item(db.org_id, item, found)
    source = {
        "id": uuid4(),
        "organization_id": db.org_id,
        "project_id": project_id,
        "kind": "experiences",
    }
    db.conn.execute(
        "insert into atlas.data_sources (id, organization_id, project_id, kind, source_type,"
        " source_name, attested_by, processing_status, processed, total, redactions)"
        " values (%s,%s,%s,'experiences','manual','Manual entry',%s,'ready',1,1,%s)",
        (source["id"], db.org_id, project_id, db.identity.user_id, Jsonb(found)),
    )
    records.write(db.conn, source, [row])
    db.audit("experience.added", "data_source", source["id"])
    return _source(db, source["id"])


@router.get("/sources/{source_id}", response_model=Source)
def get_source(source_id: UUID, db: TenantDb = TenantSession):
    return _source(db, source_id)


@router.get("/sources/{source_id}/records", response_model=Records)
def list_records(
    source_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: TenantDb = TenantSession,
):
    source = _source(db, source_id)
    if source["kind"] == "experiences":
        query = (
            "select id, sanitized_text as text, source_reference as location,"
            " affected_service as service, external_reference as reference, occurred_on,"
            " submitter_key is not null as has_submitter from atlas.experiences"
        )
    else:
        query = "select id, sanitized_text as text, location from atlas.document_chunks"
    items = db.conn.execute(
        f"{query} where data_source_id = %s order by position offset %s limit %s",
        (source_id, offset, limit),
    ).fetchall()
    return {"total": source["record_count"], "items": items}


@router.get("/records/{record_id}/original")
def read_original(record_id: UUID, db: TenantDb = require_role("admin")):
    row = db.conn.execute(
        "select text from atlas.experience_originals where experience_id = %(id)s"
        " union all select text from atlas.chunk_originals where chunk_id = %(id)s",
        {"id": record_id},
    ).fetchone()
    if row is None:
        raise HTTPException(404, "record_not_found")
    db.audit("original.viewed", "record", record_id)
    return {"text": row["text"]}
