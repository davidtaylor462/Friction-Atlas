"""What every database transaction needs, shared by the API and the worker."""

from contextlib import contextmanager

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row

from app.core.config import settings


@contextmanager
def transaction(org_id, user_id):
    """For background jobs: its own connection, committed on exit."""
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        set_context(conn, user_id, org_id, role="")
        yield conn


def set_context(conn: Connection, user_id, org_id, role: str) -> None:
    """Scope the current transaction, so row-level security applies to the caller."""
    conn.execute(
        "select set_config('app.user_id', %s, true), set_config('app.org_id', %s, true),"
        " set_config('app.role', %s, true)",
        (str(user_id), str(org_id or ""), role or ""),
    )


def audit(conn: Connection, org_id, user_id, action: str, resource_type: str, resource_id) -> None:
    conn.execute(
        "insert into atlas.audit_logs (organization_id, user_id, action, resource_type,"
        " resource_id) values (%s, %s, %s, %s, %s)",
        (org_id, user_id, action, resource_type, resource_id),
    )
