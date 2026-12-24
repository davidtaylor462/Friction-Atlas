from fastapi import APIRouter

from app.db.session import TenantDb, TenantSession, require_role
from app.schemas import Activity, Dashboard

router = APIRouter()

RECENT = (
    "select action, resource_type, resource_id, created_at from atlas.audit_logs"
    " order by created_at desc limit %s"
)


@router.get("/dashboard", response_model=Dashboard)
def dashboard(db: TenantDb = TenantSession):
    count = db.conn.execute("select count(*) as n from atlas.projects").fetchone()["n"]
    experiences = db.conn.execute("select count(*) as n from atlas.experiences").fetchone()["n"]
    patterns = db.conn.execute(
        "select count(*) as n, count(*) filter (where status = 'recurring') as recurring"
        " from atlas.friction_patterns"
    ).fetchone()
    top = db.conn.execute(
        "select id, project_id, title, status, priority, evidence_strength"
        " from atlas.friction_patterns"
        " order by (status = 'recurring') desc, priority desc limit 1"
    ).fetchone()
    work = db.conn.execute(
        "select count(*) filter (where status in ('queued', 'running')) as active,"
        " count(*) filter (where outcome = 'needs_review') as to_review from atlas.investigations"
    ).fetchone()
    return {
        "investigations_active": work["active"],
        "investigations_to_review": work["to_review"],
        "pattern_count": patterns["n"],
        "recurring_count": patterns["recurring"],
        "top_pattern": top,
        "project_count": count,
        "experience_count": experiences,
        "recent_activity": db.conn.execute(RECENT, (10,)).fetchall(),
    }


@router.get("/audit-logs", response_model=list[Activity])
def audit_logs(db: TenantDb = require_role("admin")):
    return db.conn.execute(RECENT, (200,)).fetchall()
