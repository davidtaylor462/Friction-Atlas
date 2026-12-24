"""Asking for proposals, reading them, and a person's decision on each."""

import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException

from app import limits
from app.agents.client import is_configured
from app.api.investigations import EVIDENCE_LOST
from app.db.session import TenantDb, TenantSession, require_role
from app.schemas import Opportunity, OpportunityDecision, OpportunityState
from app.worker import enqueue_opportunities

router = APIRouter()
log = logging.getLogger(__name__)
Writer = require_role("admin", "analyst")

QUEUE_DOWN = "The processing queue is unavailable. Retry in a moment."
BUSY = (
    "((opportunity_status = 'running' and opportunity_updated_at > now() - interval '20 minutes')"
    " or (opportunity_status = 'queued' and opportunity_updated_at > now() - interval '3 hours'))"
)
# Proposals are current only while the approval they were written from stands.
STALE = (
    "(i.review_status is distinct from 'approved' or o.report_version <> (select max(version)"
    f" from atlas.reports r where r.investigation_id = i.id) or {EVIDENCE_LOST})"
)
SELECT = (
    "select o.id, o.investigation_id, i.project_id, i.pattern_title, o.data, o.status,"
    f" {STALE} as stale from atlas.opportunities o"
    " join atlas.investigations i on i.id = o.investigation_id"
)


def _rows(db: TenantDb, where: str = "true", params: tuple = ()) -> list[dict]:
    rows = db.conn.execute(f"{SELECT} where {where} order by o.score desc, o.id", params)
    return [{**row.pop("data"), **row} for row in rows.fetchall()]


def _state(db: TenantDb, investigation_id: UUID) -> dict:
    row = db.conn.execute(
        f"select opportunity_status, opportunity_error, {BUSY} as busy"
        " from atlas.investigations where id = %s",
        (investigation_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "investigation_not_found")
    status = row["opportunity_status"]
    if status in ("queued", "running") and not row["busy"]:
        status = "stalled"
    return {
        "status": status,
        "error": row["opportunity_error"],
        "items": _rows(db, "i.id = %s", (investigation_id,)),
    }


@router.get("/investigations/{investigation_id}/opportunities", response_model=OpportunityState)
def read_for_investigation(investigation_id: UUID, db: TenantDb = TenantSession):
    return _state(db, investigation_id)


@router.post(
    "/investigations/{investigation_id}/opportunities",
    response_model=OpportunityState,
    status_code=202,
)
def start(investigation_id: UUID, db: TenantDb = Writer):
    row = db.conn.execute(
        f"select review_status, project_id, {BUSY} as busy, {EVIDENCE_LOST} as lost"
        " from atlas.investigations i where id = %s for update",
        (investigation_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "investigation_not_found")
    if row["review_status"] != "approved" or row["lost"]:
        raise HTTPException(409, "not_approved")
    if row["busy"]:
        raise HTTPException(409, "opportunities_running")
    if not is_configured():
        raise HTTPException(503, "ai_not_configured")
    limits.require_ai_job(db.conn)
    db.conn.execute(
        "update atlas.investigations set opportunity_status = 'queued', opportunity_error = null,"
        " opportunity_attempts = 0, opportunity_updated_at = now() where id = %s",
        (investigation_id,),
    )
    db.audit("opportunities.requested", "investigation", investigation_id)
    db.conn.commit()  # so the worker can see it
    try:
        enqueue_opportunities(str(investigation_id), str(db.org_id), str(db.identity.user_id))
    except Exception:
        log.exception("could not queue proposals for %s", investigation_id)
        db.set_context()
        db.conn.execute(
            "update atlas.investigations set opportunity_status = 'failed',"
            " opportunity_error = %s where id = %s",
            (QUEUE_DOWN, investigation_id),
        )
        db.conn.commit()
    db.set_context()
    return _state(db, investigation_id)


@router.get("/opportunities", response_model=list[Opportunity])
def list_opportunities(db: TenantDb = TenantSession):
    return _rows(db)


@router.patch("/opportunities/{opportunity_id}", response_model=Opportunity)
def decide(opportunity_id: UUID, body: OpportunityDecision, db: TenantDb = Writer):
    found = _rows(db, "o.id = %s", (opportunity_id,))
    if not found:
        raise HTTPException(404, "opportunity_not_found")
    if found[0]["stale"]:
        raise HTTPException(409, "opportunity_stale")
    db.conn.execute(
        "update atlas.opportunities set status = %s, decided_by = %s where id = %s",
        (body.status, db.identity.user_id, opportunity_id),
    )
    db.audit(f"opportunity.{body.status}", "opportunity", opportunity_id)
    return _rows(db, "o.id = %s", (opportunity_id,))[0]
