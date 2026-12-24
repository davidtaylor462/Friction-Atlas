"""A person's decisions on an investigation, and the report that follows approval."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from psycopg.types.json import Jsonb

from app.api.investigations import EVIDENCE_LOST, load
from app.db.session import TenantDb, TenantSession, require_role
from app.report import document, html, pdf
from app.review import blocker, items, snapshot, supported
from app.schemas import Decision, Investigation, ReportSummary, ReviewCreate

router = APIRouter()
Reviewer = require_role("admin", "analyst")
INSERT = (
    "insert into atlas.reviews (organization_id, investigation_id, item_key, decision,"
    " statement, note, user_id) values (%s, %s, %s, %s, %s, %s, %s)"
)
LATEST_REPORT = (
    "join lateral (select * from atlas.reports where investigation_id = i.id"
    " order by version desc limit 1) r on true"
)


def _reviewable(db: TenantDb, investigation_id: UUID) -> dict:
    # Locked, so that an approval cannot miss a decision being made at the same time.
    db.conn.execute(
        "select 1 from atlas.investigations where id = %s for update", (investigation_id,)
    )
    investigation = load(db, investigation_id)
    if investigation["status"] != "completed" or not investigation["report"]:
        raise HTTPException(409, "investigation_not_reviewable")
    return investigation


def _set_status(db: TenantDb, investigation_id: UUID, status: str) -> None:
    db.conn.execute(
        "update atlas.investigations set review_status = %s where id = %s",
        (status, investigation_id),
    )


@router.post("/investigations/{investigation_id}/reviews", response_model=Investigation)
def review(investigation_id: UUID, body: ReviewCreate, db: TenantDb = Reviewer):
    investigation = _reviewable(db, investigation_id)
    if body.item_key not in {item["key"] for item in items(investigation["report"])}:
        raise HTTPException(404, "item_not_found")
    if body.decision != "reject" and body.item_key not in supported(investigation["citations"]):
        raise HTTPException(409, "no_evidence")
    statement = body.statement if body.decision == "edit" else None
    originals = {item["key"]: item["statement"] for item in items(investigation["report"])}
    if statement == originals[body.item_key].strip():
        raise HTTPException(409, "same_wording")
    db.conn.execute(
        INSERT,
        (
            db.org_id,
            investigation_id,
            body.item_key,
            body.decision,
            statement,
            body.note,
            db.identity.user_id,
        ),
    )
    _set_status(db, investigation_id, "in_review")
    db.audit("review.recorded", "investigation", investigation_id)
    return load(db, investigation_id)


@router.post("/investigations/{investigation_id}/decision", response_model=Investigation)
def decide(investigation_id: UUID, body: Decision, db: TenantDb = Reviewer):
    investigation = _reviewable(db, investigation_id)
    if body.revision != investigation["revision"]:
        raise HTTPException(409, "review_changed")
    if body.decision == "approve":
        if investigation["evidence_lost"]:
            raise HTTPException(409, "evidence_deleted")
        latest = {r["item_key"]: r for r in investigation["reviews"]}
        problem = blocker(
            investigation["report"],
            investigation["citations"],
            latest,
            investigation["outcome"],
            body.note,
        )
        if problem:
            raise HTTPException(409, problem)
        db.conn.execute(
            "insert into atlas.reports (organization_id, investigation_id, version, content,"
            " approved_by) values (%s, %s, %s, %s, %s)",
            (
                db.org_id,
                investigation_id,
                (investigation["report_version"] or 0) + 1,
                Jsonb(snapshot(investigation, latest, body.note)),
                db.identity.user_id,
            ),
        )
    db.conn.execute(
        INSERT,
        (
            db.org_id,
            investigation_id,
            None,
            body.decision,
            None,
            body.note,
            db.identity.user_id,
        ),
    )
    status = "approved" if body.decision == "approve" else "rejected"
    _set_status(db, investigation_id, status)
    db.audit(f"investigation.{status}", "investigation", investigation_id)
    return load(db, investigation_id)


@router.get("/reports", response_model=list[ReportSummary])
def list_reports(db: TenantDb = TenantSession):
    return db.conn.execute(
        "select i.id as investigation_id, i.project_id, p.name as project_name, i.pattern_title,"
        " r.version, u.name as approved_by, r.created_at as approved_at,"
        f" {EVIDENCE_LOST} as stale from atlas.investigations i"
        " join atlas.projects p on p.id = i.project_id"
        f" {LATEST_REPORT} left join atlas.users u on u.id = r.approved_by"
        " where i.review_status = 'approved' order by r.created_at desc"
    ).fetchall()


@router.get("/investigations/{investigation_id}/report.{kind}")
def export(investigation_id: UUID, kind: Literal["html", "pdf"], db: TenantDb = TenantSession):
    investigation = load(db, investigation_id)
    if investigation["review_status"] != "approved":
        raise HTTPException(409, "not_approved")
    if investigation["evidence_lost"]:
        raise HTTPException(409, "evidence_deleted")
    meta = db.conn.execute(
        "select r.content, r.version, r.created_at, u.name as approved_by, p.name as project,"
        " o.name as organization from atlas.investigations i"
        f" {LATEST_REPORT} join atlas.projects p on p.id = i.project_id"
        " join atlas.organizations o on o.id = i.organization_id"
        " left join atlas.users u on u.id = r.approved_by where i.id = %s",
        (investigation_id,),
    ).fetchone()
    blocks = document.build(meta, investigation["citations"])
    if kind == "html":
        body, media = html.render(blocks), "text/html; charset=utf-8"
    else:
        body, media = pdf.render(blocks), "application/pdf"
    db.audit("report.exported", "investigation", investigation_id)
    name = f"friction-report-{str(investigation_id)[:8]}-v{meta['version']}.{kind}"
    return Response(
        body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
