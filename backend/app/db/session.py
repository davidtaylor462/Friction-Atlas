"""One transaction per request, scoped to the caller so row-level security applies."""

from collections.abc import Iterator
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.auth import Identity, identity
from app.core.config import settings
from app.db.context import audit, set_context


def _check(conn: Connection) -> None:
    """Discard connections the database has dropped (restart, failover, idle timeout)."""
    try:
        ConnectionPool.check_connection(conn)
    except Exception:
        # The others are probably dead too. Replace them all now: finding them one at a time
        # costs a growing back-off delay for each.
        pool.check()
        raise


pool = ConnectionPool(
    settings.database_url,
    kwargs={"row_factory": dict_row},
    check=_check,
    min_size=2,
    max_size=settings.db_pool_size,
    timeout=5,  # fail an outage quickly instead of the 30s default
    open=False,
)


@dataclass
class UserDb:
    conn: Connection
    identity: Identity
    org_id: UUID | None
    role: str | None


@dataclass
class TenantDb(UserDb):
    org_id: UUID
    role: str

    def audit(self, action: str, resource_type: str, resource_id: UUID) -> None:
        audit(self.conn, self.org_id, self.identity.user_id, action, resource_type, resource_id)

    def set_context(self) -> None:
        """Needed again after an explicit commit, which ends the transaction's settings."""
        set_context(self.conn, self.identity.user_id, self.org_id, self.role)


def user_db(who: Identity = Depends(identity)) -> Iterator[UserDb]:
    # pool.connection() commits on success and rolls back on an exception.
    with pool.connection() as conn:
        set_context(conn, who.user_id, None, role="")
        row = conn.execute(
            "select organization_id, role from atlas.users where id = %s", (who.user_id,)
        ).fetchone()
        org_id = row["organization_id"] if row else None
        if org_id:
            set_context(conn, who.user_id, org_id, row["role"])
        yield UserDb(conn, who, org_id, row["role"] if row else None)


# scope="function" commits before the response is sent, so a client never reads stale data
# and a failed commit is never reported as success.
UserSession = Depends(user_db, scope="function")


def tenant_db(db: UserDb = UserSession) -> TenantDb:
    if db.org_id is None:
        raise HTTPException(403, "organization_required")
    return TenantDb(db.conn, db.identity, db.org_id, db.role)


TenantSession = Depends(tenant_db, scope="function")


def require_role(*roles: str):
    def check(db: TenantDb = TenantSession) -> TenantDb:
        if db.role not in roles:
            raise HTTPException(403, "insufficient_role")
        return db

    return Depends(check, scope="function")
