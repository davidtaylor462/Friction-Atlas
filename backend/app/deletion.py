"""Removing data, and everything that was made from it."""

from uuid import UUID

from psycopg import Connection

from app import storage


class Busy(Exception):
    """A job is reading or writing this project; deleting now could leave words behind."""


# Matches the ages after which each job is treated as lost elsewhere.
_JOBS = """
select 1 from atlas.analysis_runs where project_id = %(project)s
    and ((status = 'running' and updated_at > now() - interval '15 minutes')
      or (status = 'queued' and updated_at > now() - interval '3 hours'))
union all
select 1 from atlas.investigations where project_id = %(project)s
    and ((status = 'running' and updated_at > now() - interval '20 minutes')
      or (status = 'queued' and updated_at > now() - interval '3 hours'))
union all
select 1 from atlas.investigations where project_id = %(project)s
    and ((opportunity_status = 'running'
          and opportunity_updated_at > now() - interval '20 minutes')
      or (opportunity_status = 'queued' and opportunity_updated_at > now() - interval '3 hours'))
union all
select 1 from atlas.data_sources where id = any(%(sources)s)
    and processing_status = 'processing' and updated_at > now() - interval '10 minutes'
limit 1
"""


def plan(conn: Connection, project_id: UUID, source_ids: list[UUID] | None = None) -> dict:
    """What deleting these sources (None: the whole project) would remove."""
    every = source_ids is None
    sources = conn.execute(
        "select id, storage_path from atlas.data_sources where project_id = %s"
        " and (%s or id = any(%s))",
        (project_id, every, source_ids or []),
    ).fetchall()
    ids = [s["id"] for s in sources]
    records = [
        r["id"]
        for r in conn.execute(
            "select id from atlas.experiences where data_source_id = any(%(s)s)"
            " union all select id from atlas.document_chunks where data_source_id = any(%(s)s)",
            {"s": ids},
        )
    ]
    patterns = conn.execute(
        "select id from atlas.friction_patterns f where project_id = %s and (%s or exists ("
        "select 1 from atlas.pattern_experiences p where p.pattern_id = f.id"
        " and p.experience_id = any(%s)))",
        (project_id, every, records),
    ).fetchall()
    # Without a list of what it read (unfinished, or older), an investigation may hold anything.
    investigations = conn.execute(
        "select id from atlas.investigations where project_id = %s and (%s"
        " or cardinality(read_ids) = 0 or experience_ids && %s or read_ids && %s)",
        (project_id, every, records, records),
    ).fetchall()
    investigation_ids = [i["id"] for i in investigations]
    reports = conn.execute(
        "select count(distinct investigation_id) as n from atlas.reports"
        " where investigation_id = any(%s)",
        (investigation_ids,),
    ).fetchone()["n"]
    return {
        "sources": sources,
        "records": records,
        "patterns": [p["id"] for p in patterns],
        "investigations": investigation_ids,
        "reports": reports,
    }


def counts(found: dict) -> dict:
    return {k: v if isinstance(v, int) else len(v) for k, v in found.items()}


def delete(conn: Connection, project_id: UUID, source_ids: list[UUID] | None = None) -> dict:
    """Delete sources, or with None the project. Returns what went. The caller commits."""
    # Starting a job takes a shared lock on the project, so none can begin meanwhile.
    conn.execute("select 1 from atlas.projects where id = %s for update", (project_id,))
    found = plan(conn, project_id, source_ids)
    ids = [s["id"] for s in found["sources"]]
    if conn.execute(_JOBS, {"project": project_id, "sources": ids}).fetchone():
        raise Busy
    # Files first: if storage is down nothing is deleted, and no file is left without its row.
    for source in found["sources"]:
        if source["storage_path"]:
            storage.delete(source["storage_path"])
    # A job too old to count as running must still not write afterwards.
    conn.execute(
        "update atlas.analysis_runs set status = 'failed', error = 'Data was deleted.'"
        " where project_id = %s and status in ('queued', 'running')",
        (project_id,),
    )
    conn.execute("delete from atlas.investigations where id = any(%s)", (found["investigations"],))
    if source_ids is None:
        conn.execute("delete from atlas.projects where id = %s", (project_id,))
        return counts(found)
    # Saved model answers: grouping saw every record; extraction only its own batch.
    conn.execute(
        "update atlas.agent_runs set output = null, request_hash = '', error = null"
        " where project_id = %s and run_id is not null"
        " and (agent <> 'extraction' or input_ids ?| %s::text[])",
        (project_id, [str(r) for r in found["records"]]),
    )
    conn.execute("delete from atlas.friction_patterns where id = any(%s)", (found["patterns"],))
    conn.execute("delete from atlas.data_sources where id = any(%s)", (ids,))
    return counts(found)
