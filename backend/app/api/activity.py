from fastapi import APIRouter

from app.api.investigations import EVIDENCE_LOST, SELECT, STALE
from app.api.reviews import LATEST_REPORT
from app.db.session import TenantDb, TenantSession, require_role
from app.schemas import Activity, Dashboard

router = APIRouter()

RECENT = (
    "select action, resource_type, resource_id, created_at from atlas.audit_logs"
    " order by created_at desc limit %s"
)
PATTERNS = (
    "select id, project_id, title, status, priority, evidence_strength from atlas.friction_patterns"
)


@router.get("/dashboard", response_model=Dashboard)
def dashboard(db: TenantDb = TenantSession):
    def one(sql: str) -> dict:
        return db.conn.execute(sql).fetchone()

    def all_(sql: str) -> list[dict]:
        return db.conn.execute(sql).fetchall()

    totals = one(
        "select (select count(*) from atlas.projects) as project_count,"
        " (select count(*) from atlas.experiences) as experience_count,"
        " (select count(*) from atlas.experience_analyses) as analyzed_count,"
        " (select count(*) from atlas.friction_patterns) as pattern_count,"
        " (select count(*) from atlas.friction_patterns where status = 'recurring')"
        " as recurring_count"
    )
    work = one(
        f"select count(*) filter (where status in ('queued', 'running') and not {STALE})"
        " as active, count(*) filter (where outcome = 'needs_review'"
        " and coalesce(review_status, 'in_review') = 'in_review') as to_review"
        " from atlas.investigations"
    )
    # Causes and findings in approved reports; a problem statement is not a finding.
    approved = one(
        "select coalesce(sum(jsonb_array_length(jsonb_path_query_array(r.content,"
        " '$.items[*] ? (@.kind != \"problem\")'))), 0) as n from atlas.investigations i"
        f" {LATEST_REPORT} where i.review_status = 'approved' and not {EVIDENCE_LOST}"
    )
    return {
        **totals,
        "investigations_active": work["active"],
        "investigations_to_review": work["to_review"],
        "approved_findings": approved["n"],
        "top_patterns": all_(
            f"{PATTERNS} order by (status = 'recurring') desc, priority desc limit 5"
        ),
        "emerging_patterns": all_(
            f"{PATTERNS} where status = 'emerging' order by priority desc limit 5"
        ),
        "recent_investigations": all_(f"{SELECT} order by created_at desc limit 5"),
        "recent_activity": db.conn.execute(RECENT, (10,)).fetchall(),
    }


@router.get("/audit-logs", response_model=list[Activity])
def audit_logs(db: TenantDb = require_role("admin")):
    return db.conn.execute(RECENT, (200,)).fetchall()
