"""What one organization may take: AI spend, and places in the shared queues."""

from fastapi import HTTPException
from psycopg import Connection

from app.core.config import settings

SPENT = "This organization has reached its daily AI limit. Run it again tomorrow."

# The same ages after which each job is treated as lost elsewhere.
_AI_JOBS = """
select (select count(*) from atlas.analysis_runs
         where (status = 'running' and updated_at > now() - interval '15 minutes')
            or (status = 'queued' and updated_at > now() - interval '3 hours'))
     + (select count(*) from atlas.investigations
         where (status = 'running' and updated_at > now() - interval '20 minutes')
            or (status = 'queued' and updated_at > now() - interval '3 hours'))
     + (select count(*) from atlas.investigations
         where (opportunity_status = 'running'
                and opportunity_updated_at > now() - interval '20 minutes')
            or (opportunity_status = 'queued'
                and opportunity_updated_at > now() - interval '3 hours')) as n
"""
_UPLOADS = """
select count(*) as n from atlas.data_sources
 where (processing_status = 'processing' and updated_at > now() - interval '10 minutes')
    or (processing_status = 'queued' and updated_at > now() - interval '3 hours')
"""


def budget_spent(conn: Connection) -> bool:
    """Counted over the last 24 hours. Row-level security limits it to the caller's organization."""
    if not settings.ai_daily_token_limit:
        return False
    used = conn.execute(
        "select coalesce(sum(tokens), 0) as n from atlas.ai_usage"
        " where created_at > now() - interval '1 day'"
    ).fetchone()["n"]
    return used >= settings.ai_daily_token_limit


def _require_place(conn: Connection, query: str) -> None:
    if conn.execute(query).fetchone()["n"] >= settings.max_active_jobs:
        raise HTTPException(429, "too_many_jobs")


def require_ai_job(conn: Connection) -> None:
    if budget_spent(conn):
        raise HTTPException(429, "ai_limit_reached")
    _require_place(conn, _AI_JOBS)


def require_upload(conn: Connection) -> None:
    _require_place(conn, _UPLOADS)
