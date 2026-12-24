"""Starting an analysis and reading the patterns it found."""

import logging
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from psycopg.errors import UniqueViolation

from app import limits
from app.agents.client import is_configured
from app.api.insight import related_patterns
from app.api.investigations import related
from app.db.session import TenantDb, TenantSession, require_role
from app.schemas import AnalysisState, Pattern, PatternDetail
from app.worker import enqueue_analysis

router = APIRouter()
log = logging.getLogger(__name__)
Writer = require_role("admin", "analyst")

QUEUE_DOWN = "The processing queue is unavailable. Retry in a moment."
# A running job reports after every model call; this outlasts one with its retries. A queued one
# is only waiting its turn behind other analyses.
STALE = (
    "((status = 'running' and updated_at < now() - interval '15 minutes')"
    " or (status = 'queued' and updated_at < now() - interval '3 hours'))"
)

ORDER = " order by (status = 'recurring') desc, priority desc, title"


def _project(db: TenantDb, project_id: UUID) -> str:
    row = db.conn.execute(
        "select status from atlas.projects where id = %s", (project_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "project_not_found")
    return row["status"]


def _state(db: TenantDb, project_id: UUID) -> dict:
    counts = db.conn.execute(
        "select count(*) as records, count(a.experience_id) as analyzed from atlas.experiences e"
        " left join atlas.experience_analyses a on a.experience_id = e.id"
        " where e.project_id = %s",
        (project_id,),
    ).fetchone()
    run = db.conn.execute(
        f"select *, {STALE} as stale from atlas.analysis_runs where project_id = %s"
        " order by created_at desc limit 1",
        (project_id,),
    ).fetchone()
    return {
        "configured": is_configured(),
        "record_count": counts["records"],
        "analyzed_count": counts["analyzed"],
        "run": run,
    }


@router.get("/projects/{project_id}/analysis", response_model=AnalysisState)
def read_analysis(project_id: UUID, db: TenantDb = TenantSession):
    _project(db, project_id)
    return _state(db, project_id)


@router.post("/projects/{project_id}/analysis", response_model=AnalysisState, status_code=202)
def start_analysis(project_id: UUID, db: TenantDb = Writer):
    # Shared lock: a deletion of this project's data waits for us, or we see its result.
    db.conn.execute("select 1 from atlas.projects where id = %s for share", (project_id,))
    if _project(db, project_id) == "archived":
        raise HTTPException(409, "project_archived")
    if not is_configured():
        raise HTTPException(503, "ai_not_configured")
    if not db.conn.execute(
        "select 1 from atlas.experiences where project_id = %s limit 1", (project_id,)
    ).fetchone():
        raise HTTPException(422, "no_records")
    limits.require_ai_job(db.conn)
    db.conn.execute(
        "update atlas.analysis_runs set status = 'failed', error = 'Replaced by a new run.'"
        f" where project_id = %s and {STALE}",
        (project_id,),
    )
    try:
        run_id = db.conn.execute(
            "insert into atlas.analysis_runs (organization_id, project_id, started_by)"
            " values (%s, %s, %s) returning id",
            (db.org_id, project_id, db.identity.user_id),
        ).fetchone()["id"]
    except UniqueViolation as exc:
        raise HTTPException(409, "analysis_running") from exc
    db.audit("analysis.started", "project", project_id)
    db.conn.commit()  # so the worker can see the row
    try:
        enqueue_analysis(str(run_id), str(db.org_id), str(db.identity.user_id))
    except Exception:
        log.exception("could not queue analysis %s", run_id)
        db.set_context()
        db.conn.execute(
            "update atlas.analysis_runs set status = 'failed', error = %s where id = %s",
            (QUEUE_DOWN, run_id),
        )
        db.conn.commit()
    db.set_context()
    return _state(db, project_id)


@router.get("/projects/{project_id}/patterns", response_model=list[Pattern])
def list_patterns(
    project_id: UUID,
    q: str = Query("", max_length=200),
    status: Literal["recurring", "independence_unknown", "emerging"] | None = None,
    db: TenantDb = TenantSession,
):
    _project(db, project_id)
    return db.conn.execute(
        "select * from atlas.friction_patterns where project_id = %(project)s"
        " and (%(status)s::text is null or status = %(status)s)"
        # strpos, so that % and _ are ordinary characters.
        " and (%(q)s = '' or strpos(lower(title || ' ' || description || ' ' || services::text),"
        " lower(%(q)s)) > 0)" + ORDER,
        {"project": project_id, "status": status, "q": q.replace("\x00", "").strip()},
    ).fetchall()


@router.get("/patterns/{pattern_id}", response_model=PatternDetail)
def get_pattern(pattern_id: UUID, db: TenantDb = TenantSession):
    pattern = db.conn.execute(
        "select * from atlas.friction_patterns where id = %s", (pattern_id,)
    ).fetchone()
    if pattern is None:
        raise HTTPException(404, "pattern_not_found")
    experiences = db.conn.execute(
        "select e.id, e.sanitized_text as text, a.summary, e.source_reference as location,"
        " s.id as source_id, s.source_name, e.affected_service as service, e.occurred_on,"
        " e.submitter_key is not null as has_submitter, p.kind, p.similarity"
        " from atlas.pattern_experiences p"
        " join atlas.experiences e on e.id = p.experience_id"
        " join atlas.data_sources s on s.id = e.data_source_id"
        " join atlas.experience_analyses a on a.experience_id = e.id"
        " where p.pattern_id = %s order by p.kind desc, p.similarity desc, e.position",
        (pattern_id,),
    ).fetchall()
    return {
        **pattern,
        "experiences": experiences,
        "investigations": related(db, pattern),
        "related": related_patterns(db, pattern),
    }
