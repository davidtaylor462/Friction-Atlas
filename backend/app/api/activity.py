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
    return {
        "project_count": count,
        "experience_count": experiences,
        "recent_activity": db.conn.execute(RECENT, (10,)).fetchall(),
    }


@router.get("/audit-logs", response_model=list[Activity])
def audit_logs(db: TenantDb = require_role("admin")):
    return db.conn.execute(RECENT, (200,)).fetchall()
