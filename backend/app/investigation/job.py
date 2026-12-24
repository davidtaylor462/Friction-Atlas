"""One investigation: gather the records, investigate, check the citations, verify, save."""

import json
import logging
import time

import numpy as np
from billiard.exceptions import SoftTimeLimitExceeded
from psycopg.types.json import Jsonb

from app.agents.client import AgentError, Reply
from app.agents.investigation import investigate
from app.agents.verification import verify
from app.analysis import job as analysis_job
from app.analysis.embeddings import embed
from app.analysis.pipeline import MIN_INDEPENDENT
from app.db.context import audit, transaction
from app.investigation.check import assess, prepare
from app.investigation.evidence import Library, Record

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
MAX_MEMBERS = 40  # given up front; the rest are reachable by search
DEADLINE = 45 * 60

FAILED = "The investigation failed. Run it again, and contact support if it happens again."
TOO_SLOW = "The investigation took too long. Run it again."
GAVE_UP = "The investigation stopped unexpectedly several times."
NO_RECORDS = "The records behind this pattern no longer exist. Run a new analysis."


class Superseded(Exception):
    """A newer investigation has replaced this one; it must write nothing more."""


class Job:
    def __init__(self, row: dict):
        self.row = row
        self.id, self.project_id = row["id"], row["project_id"]
        self.org_id, self.user_id = row["organization_id"], row["started_by"]
        self.started = time.monotonic()

    def transaction(self):
        return transaction(self.org_id, self.user_id)

    def set(self, **values) -> None:
        assignments = "".join(f"{key} = %({key})s, " for key in values)
        with self.transaction() as conn:
            updated = conn.execute(
                f"update atlas.investigations set {assignments}updated_at = now()"
                " where id = %(id)s and status = 'running' returning id",
                {**values, "id": self.id},
            ).fetchone()
        if updated is None:
            raise Superseded

    def heartbeat(self) -> None:
        if time.monotonic() - self.started > DEADLINE:
            raise AgentError(TOO_SLOW)
        self.set()

    def call(self, agent: str, ids: list[str], step) -> Reply:
        """Run one agent and record it, whether or not it succeeds."""
        try:
            reply = step()
        except AgentError as exc:
            self._record(agent, "failed", ids, error=str(exc))
            raise
        self._record(agent, "ok", ids, reply=reply)
        return reply

    def _record(self, agent, status, ids, reply: Reply | None = None, error=None) -> None:
        tokens = (reply.input_tokens, reply.output_tokens) if reply else (0, 0)
        with self.transaction() as conn:
            conn.execute(
                "insert into atlas.agent_runs (organization_id, project_id, investigation_id,"
                " agent, model, status, input_ids, output, error, input_tokens, output_tokens)"
                " values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    self.org_id,
                    self.project_id,
                    self.id,
                    agent,
                    reply.model if reply else "",
                    status,
                    Jsonb(ids),
                    Jsonb(reply.data.model_dump()) if reply else None,
                    error,
                    *tokens,
                ),
            )
            conn.execute(
                "update atlas.investigations set input_tokens = input_tokens + %s,"
                " output_tokens = output_tokens + %s, updated_at = now() where id = %s",
                (*tokens, self.id),
            )


def run(investigation_id: str, org_id: str, user_id: str) -> None:
    with transaction(org_id, user_id) as conn:
        row = conn.execute(
            "update atlas.investigations set status = 'running', attempts = attempts + 1,"
            " error = null, updated_at = now() where id = %s and status in ('queued', 'running')"
            " returning *",
            (investigation_id,),
        ).fetchone()
    if row is None:
        return
    job = Job(row)
    try:
        if row["attempts"] > MAX_ATTEMPTS:
            raise AgentError(GAVE_UP)
        _investigate(job)
    except Superseded:
        log.info("investigation %s was replaced", investigation_id)
    except AgentError as exc:
        _fail(job, str(exc))
    except SoftTimeLimitExceeded:
        _fail(job, TOO_SLOW)
    except Exception:
        log.exception("investigation %s failed", investigation_id)
        _fail(job, FAILED)


def _fail(job: Job, message: str) -> None:
    try:
        job.set(status="failed", error=message)
    except Superseded:
        pass


def _investigate(job: Job) -> None:
    claude = analysis_job.make_claude()
    job.set(stage="reading")
    library = Library(_experiences(job) + _passages(job), embed)
    members = [str(i) for i in job.row["experience_ids"] if str(i) in library.records]
    if not members:
        raise AgentError(NO_RECORDS)
    sample, warnings, minimum = _sample(job, library, members)

    centre = np.mean([library.records[i].vector for i in members], axis=0)
    given = sorted(members, key=lambda i: -float(library.records[i].vector @ centre))[:MAX_MEMBERS]
    payload = {
        "pattern": {
            "title": job.row["pattern_title"],
            "description": job.row["pattern_description"],
        },
        "sample": sample,
        "records": library.show(given),
    }

    def handle(name: str, arguments: dict) -> str:
        if name != "search_evidence":
            raise ValueError(f"There is no tool called {name}.")
        found = library.search(
            arguments.get("query"), arguments.get("source"), arguments.get("looking_for")
        )
        return json.dumps(found, ensure_ascii=False)

    job.set(stage="investigating")
    report = job.call(
        "investigation", given, lambda: investigate(claude, payload, handle, job.heartbeat)
    ).data

    job.set(stage="verifying")
    items, _ = prepare(report, library)
    cited = {e["record_id"] for i in items for e in [*i["supports"], *i["contradicts"]]}
    uncited = sorted(library.contradiction_hits - cited)
    check = {
        "sample": sample,
        "items": items,
        "uncited_from_contrary_search": library.show(uncited),
    }
    review = job.call("verification", uncited, lambda: verify(claude, check)).data

    if not library.searches["contradiction"]:
        warnings.append("The investigator did not search for contrary evidence.")
    if sample["independent_people"] < minimum:
        warnings.append(
            f"Only {sample['independent_people']} identified people are behind this pattern;"
            f" {minimum} are needed to call it recurring."
        )
    searched = library.searches["contradiction"] > 0
    _save(job, *assess(report, review, library, sample, searched), warnings, sorted(library.shown))


def _experiences(job: Job) -> list[Record]:
    with job.transaction() as conn:
        rows = conn.execute(
            "select e.id::text as id, e.sanitized_text as text, e.source_reference as location,"
            " s.source_name, e.submitter_key, a.embedding::real[] as vector"
            " from atlas.experiences e join atlas.experience_analyses a on a.experience_id = e.id"
            " join atlas.data_sources s on s.id = e.data_source_id where e.project_id = %s"
            " order by e.created_at, e.data_source_id, e.position",
            (job.project_id,),
        ).fetchall()
    return [Record(kind="experience", **{**r, "vector": np.array(r["vector"])}) for r in rows]


def _passages(job: Job) -> list[Record]:
    """Document passages, embedding the ones not embedded before."""
    query = (
        "select c.id::text as id, c.sanitized_text as text, c.location, s.source_name,"
        " v.embedding::real[] as vector from atlas.document_chunks c"
        " join atlas.data_sources s on s.id = c.data_source_id"
        " left join atlas.chunk_embeddings v on v.chunk_id = c.id"
        " where c.project_id = %s order by c.created_at, c.data_source_id, c.position"
    )
    with job.transaction() as conn:
        rows = conn.execute(query, (job.project_id,)).fetchall()
    missing = [r for r in rows if r["vector"] is None]
    for start in range(0, len(missing), 100):
        batch = missing[start : start + 100]
        for row, vector in zip(batch, embed([r["text"] for r in batch]), strict=True):
            row["vector"] = vector.tolist()
        with job.transaction() as conn:
            for row in batch:
                conn.execute(
                    "insert into atlas.chunk_embeddings (chunk_id, organization_id, project_id,"
                    " embedding) values (%s,%s,%s,%s::real[]::extensions.vector)"
                    " on conflict (chunk_id) do nothing",
                    (row["id"], job.org_id, job.project_id, row["vector"]),
                )
        job.set()
    return [
        Record(kind="document", submitter_key=None, **{**r, "vector": np.array(r["vector"])})
        for r in rows
    ]


def _sample(job: Job, library: Library, members: list[str]) -> tuple[dict, list[str], int]:
    records = [library.records[i] for i in members]
    with job.transaction() as conn:
        project = conn.execute(
            "select project_settings from atlas.projects where id = %s", (job.project_id,)
        ).fetchone()
        total = conn.execute(
            "select count(*) as n from atlas.experiences where project_id = %s", (job.project_id,)
        ).fetchone()["n"]
    analyzed = sum(r.kind == "experience" for r in library.records.values())
    sample = {
        "reports": len(records),
        "independent_people": len({r.submitter_key for r in records if r.submitter_key}),
        "without_id": sum(not r.submitter_key for r in records),
        "reports_in_project": total,
        "note": "Reports are volunteered and may not represent everyone who uses the service.",
    }
    warnings = []
    if not any(r.kind == "document" for r in library.records.values()):
        warnings.append("No documents are uploaded, so nothing was compared with written policy.")
    if total > analyzed:
        warnings.append(
            f"{total - analyzed} experiences have not been analyzed and were not searched."
        )
    return (
        sample,
        warnings,
        int(project["project_settings"].get("min_independent", MIN_INDEPENDENT)),
    )


def _save(
    job: Job,
    report: dict,
    citations: list[dict],
    outcome: str,
    warnings: list[str],
    read_ids: list[str],
) -> None:
    with job.transaction() as conn:
        current = conn.execute(
            "select status from atlas.investigations where id = %s for update", (job.id,)
        ).fetchone()
        if current is None or current["status"] != "running":
            raise Superseded
        conn.execute("delete from atlas.evidence_records where investigation_id = %s", (job.id,))
        # Which table each cited ID belongs to; an invented one belongs to neither.
        kinds = {
            r["id"]: r["kind"]
            for r in conn.execute(
                "select id::text as id, 'experience' as kind from atlas.experiences"
                " where project_id = %(p)s union all select id::text, 'document'"
                " from atlas.document_chunks where project_id = %(p)s",
                {"p": job.project_id},
            )
        }
        for position, c in enumerate(citations):
            cited = c["record_id"].replace("\x00", "")[:200]
            conn.execute(
                "insert into atlas.evidence_records (organization_id, investigation_id, position,"
                " item_key, stance, experience_id, chunk_id, cited_id, quote, valid, problem)"
                " values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    job.org_id,
                    job.id,
                    position,
                    c["item_key"],
                    c["stance"],
                    cited if kinds.get(cited) == "experience" else None,
                    cited if kinds.get(cited) == "document" else None,
                    cited,
                    c["quote"].replace("\x00", "")[:2000],
                    c["valid"],
                    c["problem"],
                ),
            )
        conn.execute(
            "update atlas.investigations set status = 'completed', stage = '', outcome = %s,"
            " report = %s, warnings = %s, read_ids = %s::uuid[], updated_at = now() where id = %s",
            (outcome, Jsonb(report), Jsonb(warnings), read_ids, job.id),
        )
        audit(conn, job.org_id, job.user_id, "investigation.completed", "investigation", job.id)
