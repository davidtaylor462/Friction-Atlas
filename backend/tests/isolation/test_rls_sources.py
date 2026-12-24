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
    "experience_analyses",
    "analysis_runs",
    "agent_runs",
    "friction_patterns",
    "pattern_experiences",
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
    run, pattern = uuid.uuid4(), uuid.uuid4()
    admin.execute(
        "insert into atlas.analysis_runs (id, organization_id, project_id, started_by)"
        " values (%s,%s,%s,%s)",
        (run, t["org"], t["project"], t["user"]),
    )
    admin.execute(
        "insert into atlas.agent_runs (organization_id, project_id, run_id, agent, model, status)"
        " values (%s,%s,%s,'extraction','x','ok')",
        (t["org"], t["project"], run),
    )
    admin.execute(
        "insert into atlas.experience_analyses (experience_id, organization_id, project_id,"
        " summary, severity, journey_stage, is_friction, data, embedding, model, prompt_version)"
        " values (%s,%s,%s,'s',1,'apply',true,'{}',array_fill(0, array[384])::real[]::extensions.vector,"
        " 'x','1')",
        (record, t["org"], t["project"]),
    )
    admin.execute(
        "insert into atlas.friction_patterns (id, organization_id, project_id, title, description,"
        " category, status, frequency, independent_submitters, unknown_independence, severity,"
        " scores, priority, high_priority, evidence_strength, confidence, confidence_reasons,"
        " services, journey_stages) values (%s,%s,%s,'t','d','other','emerging',1,1,0,1,'{}',0,"
        " false,'low','low','[]','[]','[]')",
        (pattern, t["org"], t["project"]),
    )
    admin.execute(
        "insert into atlas.pattern_experiences (pattern_id, experience_id, organization_id,"
        " similarity, kind) values (%s,%s,%s,1,'member')",
        (pattern, record, t["org"]),
    )
    t["source"], t["pattern"], t["record"] = source, pattern, record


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


def test_pattern_cannot_cite_another_orgs_record(two_orgs):
    a, b = two_orgs
    with as_app(a["user"], a["org"]) as conn, pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute(
            "insert into atlas.pattern_experiences (pattern_id, experience_id, organization_id,"
            " similarity, kind) values (%s,%s,%s,1,'member')",
            (a["pattern"], b["record"], a["org"]),
        )
