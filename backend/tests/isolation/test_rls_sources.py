import uuid

import psycopg
import pytest

from tests.conftest import make_tenant
from tests.isolation.test_rls import as_app

TABLES = [
    "data_sources",
    "experiences",
    "experience_originals",
    "document_chunks",
    "chunk_originals",
]


def add_data(admin, t: dict) -> None:
    source = uuid.uuid4()
    admin.execute(
        "insert into atlas.data_sources (id, organization_id, project_id, kind, source_type,"
        " source_name, attested_by) values (%s,%s,%s,'experiences','csv','a.csv',%s)",
        (source, t["org"], t["project"], t["user"]),
    )
    record, chunk = uuid.uuid4(), uuid.uuid4()
    admin.execute(
        "insert into atlas.experiences (id, organization_id, project_id, data_source_id, position,"
        " sanitized_text, source_reference) values (%s,%s,%s,%s,1,'[NAME]','row 2')",
        (record, t["org"], t["project"], source),
    )
    admin.execute(
        "insert into atlas.experience_originals (experience_id, organization_id, text)"
        " values (%s,%s,'Jane')",
        (record, t["org"]),
    )
    admin.execute(
        "insert into atlas.document_chunks (id, organization_id, project_id, data_source_id,"
        " position, sanitized_text, location) values (%s,%s,%s,%s,1,'x','page 1')",
        (chunk, t["org"], t["project"], source),
    )
    admin.execute(
        "insert into atlas.chunk_originals (chunk_id, organization_id, text) values (%s,%s,'x')",
        (chunk, t["org"]),
    )
    t["source"] = source


@pytest.fixture
def two_orgs(admin):
    a, b = make_tenant(admin, "a"), make_tenant(admin, "b")
    add_data(admin, a)
    add_data(admin, b)
    return a, b


def visible_orgs(table, tenant, role):
    with as_app(tenant["user"], tenant["org"]) as conn:
        conn.execute("select set_config('app.role', %s, true)", (role,))
        return {row[0] for row in conn.execute(f"select organization_id from atlas.{table}")}


@pytest.mark.parametrize("table", TABLES)
def test_only_own_rows_are_visible(two_orgs, table):
    a, _ = two_orgs
    assert visible_orgs(table, a, "admin") == {a["org"]}


@pytest.mark.parametrize("table", ["experience_originals", "chunk_originals"])
@pytest.mark.parametrize("role", ["analyst", "viewer", ""])
def test_originals_are_admin_only(two_orgs, table, role):
    assert visible_orgs(table, two_orgs[0], role) == set()


def test_source_cannot_point_at_another_orgs_project(two_orgs):
    a, b = two_orgs
    with as_app(a["user"], a["org"]) as conn, pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute(
            "insert into atlas.data_sources (organization_id, project_id, kind, source_type,"
            " source_name, attested_by) values (%s,%s,'experiences','csv','x',%s)",
            (a["org"], b["project"], a["user"]),
        )


def test_record_cannot_point_at_another_orgs_source(two_orgs):
    a, b = two_orgs
    with as_app(a["user"], a["org"]) as conn, pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute(
            "insert into atlas.experiences (organization_id, project_id, data_source_id, position,"
            " sanitized_text, source_reference) values (%s,%s,%s,9,'x','row 9')",
            (a["org"], a["project"], b["source"]),
        )
