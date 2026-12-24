"""Starting an investigation and reading what it found."""

import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.errors import UniqueViolation

from app import limits
from app.agents.client import is_configured
from app.db.session import TenantDb, TenantSession, require_role
from app.investigation.check import DELETED, withdraw
from app.schemas import Investigation, InvestigationSummary
from app.worker import enqueue_investigation

router = APIRouter()
log = logging.getLogger(__name__)
Writer = require_role("admin", "analyst")

DELETED_WARNING = (
    "Some of the evidence has been deleted, so these conclusions may no longer be supported."
)
QUEUE_DOWN = "The processing queue is unavailable. Retry in a moment."
STALE = (
    "((status = 'running' and updated_at < now() - interval '20 minutes')"
    " or (status = 'queued' and updated_at < now() - interval '3 hours'))"
)
SELECT = f"select *, {STALE} as stale from atlas.investigations"
# Something investigation i read or quoted has since been deleted. Its AI text may repeat it.
EVIDENCE_LOST = (
    "(exists (select 1 from unnest(i.experience_ids || i.read_ids) as seen(id) where not exists"
    " (select 1 from atlas.experiences x where x.id = seen.id) and not exists"
    " (select 1 from atlas.document_chunks c where c.id = seen.id))"
    " or exists (select 1 from atlas.evidence_records e where e.investigation_id = i.id"
    f" and e.problem = '{DELETED}'))"
)


def related(db: TenantDb, pattern: dict) -> list[dict]:
    """Investigations of this pattern, or of an earlier one with mostly the same records."""
    return db.conn.execute(
        f"{SELECT} i where i.project_id = %(project)s and (i.pattern_id = %(pattern)s or"
        " 2 * (select count(*) from atlas.pattern_experiences p where p.pattern_id = %(pattern)s"
        " and p.experience_id = any(i.experience_ids)) >= cardinality(i.experience_ids))"
        " order by i.created_at desc",
        {"project": pattern["project_id"], "pattern": pattern["id"]},
    ).fetchall()


def load(db: TenantDb, investigation_id: UUID) -> dict:
    row = db.conn.execute(f"{SELECT} where id = %s", (investigation_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "investigation_not_found")
    citations = db.conn.execute(
        "select r.item_key, r.stance, r.quote, r.valid, r.problem,"
        " coalesce(e.sanitized_text, c.sanitized_text) as text,"
        " coalesce(e.source_reference, c.location) as location,"
        " s.id as source_id, s.source_name, s.kind as source_kind"
        " from atlas.evidence_records r"
        " left join atlas.experiences e on e.id = r.experience_id"
        " left join atlas.document_chunks c on c.id = r.chunk_id"
        " left join atlas.data_sources s"
        " on s.id = coalesce(e.data_source_id, c.data_source_id)"
        " where r.investigation_id = %s order by r.position",
        (investigation_id,),
    ).fetchall()
    reviews = db.conn.execute(
        "select distinct on (r.item_key) r.item_key, r.decision, r.statement, r.note,"
        " u.name as reviewer, r.created_at from atlas.reviews r"
        " left join atlas.users u on u.id = r.user_id where r.investigation_id = %s"
        " order by r.item_key, r.id desc",
        (investigation_id,),
    ).fetchall()
    revision = db.conn.execute(
        "select count(*) as n from atlas.reviews where investigation_id = %s", (investigation_id,)
    ).fetchone()["n"]
    approval = db.conn.execute(
        "select version from atlas.reports where investigation_id = %s"
        " order by version desc limit 1",
        (investigation_id,),
    ).fetchone()
    lost = db.conn.execute(
        f"select {EVIDENCE_LOST} as lost from atlas.investigations i where i.id = %s",
        (investigation_id,),
    ).fetchone()["lost"]
    if row["report"] and any(c["problem"] == DELETED for c in citations):
        row["report"] = withdraw(row["report"], citations)
        row["warnings"] = [*row["warnings"], DELETED_WARNING]
    return {
        **row,
        "citations": citations,
        "reviews": reviews,
        "revision": revision,
        "report_version": approval and approval["version"],
        "evidence_lost": lost,
    }


@router.post("/patterns/{pattern_id}/investigations", response_model=Investigation, status_code=202)
def start(pattern_id: UUID, db: TenantDb = Writer):
    pattern = db.conn.execute(
        "select f.*, p.status as project_status from atlas.friction_patterns f"
        " join atlas.projects p on p.id = f.project_id where f.id = %s for share of p",
        (pattern_id,),
    ).fetchone()
    if pattern is None:
        raise HTTPException(404, "pattern_not_found")
    if pattern["project_status"] == "archived":
        raise HTTPException(409, "project_archived")
    if not is_configured():
        raise HTTPException(503, "ai_not_configured")
    limits.require_ai_job(db.conn)
    db.conn.execute(
        "update atlas.investigations set status = 'failed', error = 'Replaced by a new run.'"
        f" where pattern_id = %s and {STALE}",
        (pattern_id,),
    )
    try:
        investigation_id = db.conn.execute(
            "insert into atlas.investigations (organization_id, project_id, pattern_id,"
            " pattern_title, pattern_description, experience_ids, started_by)"
            " values (%s, %s, %s, %s, %s, array(select experience_id from"
            " atlas.pattern_experiences where pattern_id = %s and kind = 'member'), %s)"
            " returning id",
            (
                db.org_id,
                pattern["project_id"],
                pattern_id,
                pattern["title"],
                pattern["description"],
                pattern_id,
                db.identity.user_id,
            ),
        ).fetchone()["id"]
    except UniqueViolation as exc:
        raise HTTPException(409, "investigation_running") from exc
    db.audit("investigation.started", "investigation", investigation_id)
    db.conn.commit()  # so the worker can see the row
    try:
        enqueue_investigation(str(investigation_id), str(db.org_id), str(db.identity.user_id))
    except Exception:
        log.exception("could not queue investigation %s", investigation_id)
        db.set_context()
        db.conn.execute(
            "update atlas.investigations set status = 'failed', error = %s where id = %s",
            (QUEUE_DOWN, investigation_id),
        )
        db.conn.commit()
    db.set_context()
    return load(db, investigation_id)


@router.get("/investigations/{investigation_id}", response_model=Investigation)
def get_investigation(investigation_id: UUID, db: TenantDb = TenantSession):
    return load(db, investigation_id)


@router.get("/projects/{project_id}/investigations", response_model=list[InvestigationSummary])
def list_investigations(project_id: UUID, db: TenantDb = TenantSession):
    if not db.conn.execute("select 1 from atlas.projects where id = %s", (project_id,)).fetchone():
        raise HTTPException(404, "project_not_found")
    return db.conn.execute(
        f"{SELECT} where project_id = %s order by created_at desc", (project_id,)
    ).fetchall()
