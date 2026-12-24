"""The database itself must isolate tenants, even if the API has a bug."""

import uuid
from contextlib import contextmanager

import psycopg
import pytest

from tests.conftest import APP_URL, make_tenant

TABLES = ["organizations", "users", "projects", "audit_logs"]


@contextmanager
def as_app(user_id=None, org_id=None):
    with psycopg.connect(APP_URL) as conn:
        conn.execute(
            "select set_config('app.user_id', %s, true), set_config('app.org_id', %s, true)",
            (str(user_id or ""), str(org_id or "")),
        )
        yield conn
        conn.rollback()


@pytest.fixture
def two_orgs(admin):
    return make_tenant(admin, "a"), make_tenant(admin, "b")


@pytest.mark.parametrize("table", TABLES)
def test_org_cannot_read_other_orgs_rows(two_orgs, table):
    a, _ = two_orgs
    column = "id" if table == "organizations" else "organization_id"
    with as_app(a["user"], a["org"]) as conn:
        seen = {row[0] for row in conn.execute(f"select {column} from atlas.{table}")}
    assert seen == {a["org"]}


def test_cannot_insert_project_for_other_org(two_orgs):
    a, b = two_orgs
    with as_app(a["user"], a["org"]) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(
            "insert into atlas.projects (organization_id, name) values (%s, 'x')", (b["org"],)
        )


def test_cannot_update_or_delete_other_orgs_project(two_orgs, admin):
    a, b = two_orgs
    with as_app(a["user"], a["org"]) as conn:
        cur = conn.execute(
            "update atlas.projects set name = 'hijacked' where id = %s", (b["project"],)
        )
        assert cur.rowcount == 0
    with as_app(a["user"], a["org"]) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("delete from atlas.projects where id = %s", (b["project"],))


@pytest.mark.parametrize("table", TABLES)
def test_no_context_sees_nothing(two_orgs, table):
    with as_app() as conn:
        assert conn.execute(f"select count(*) from atlas.{table}").fetchone()[0] == 0


@pytest.mark.parametrize(
    "statement", ["update atlas.audit_logs set action = 'x'", "delete from atlas.audit_logs"]
)
def test_audit_log_is_append_only(two_orgs, statement):
    a, _ = two_orgs
    with as_app(a["user"], a["org"]) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(statement)


def test_second_registration_rejected(admin):
    user_id = uuid.uuid4()
    admin.execute(
        "insert into auth.users (id, email) values (%s, %s)", (user_id, f"{user_id}@example.test")
    )
    call = "select atlas.register_organization('x@example.test', 'X', 'Org X', 'municipal')"
    with psycopg.connect(APP_URL) as conn:
        conn.execute("select set_config('app.user_id', %s, true)", (str(user_id),))
        conn.execute(call)
        conn.commit()
        conn.execute("select set_config('app.user_id', %s, true)", (str(user_id),))
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(call)


def test_app_role_cannot_bypass_rls(admin):
    row = admin.execute(
        "select rolsuper, rolbypassrls from pg_roles where rolname = 'atlas_app'"
    ).fetchone()
    assert row == (False, False)
    owned = admin.execute(
        "select count(*) from pg_tables where schemaname = 'atlas' and tableowner = 'atlas_app'"
    ).fetchone()[0]
    assert owned == 0
