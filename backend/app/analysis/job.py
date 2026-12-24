"""One analysis run of a project: extract what is new, then rebuild its patterns."""

import hashlib
import json
import logging
import time
from uuid import UUID

import numpy as np
from billiard.exceptions import SoftTimeLimitExceeded
from psycopg.types.json import Jsonb

from app import limits
from app.agents import extraction
from app.agents.client import SETUP, AgentError, Claude, Reply, is_configured
from app.analysis.embeddings import embed
from app.analysis.pipeline import Analyzed, Pattern, discover
from app.core.config import settings as config
from app.db.context import audit, transaction

log = logging.getLogger(__name__)

MAX_RECORDS = 10_000
MAX_ATTEMPTS = 3
# A job hands over to a new one after this long. Well under the task's soft time limit, which
# cannot be relied on: the SDK catches it during a request and retries.
DEADLINE = 45 * 60
CATEGORIES = [
    "permit_applications",
    "public_transportation",
    "utility_services",
    "housing_services",
    "public_information",
    "municipal_administration",
    "other",
]

FAILED = "The analysis failed. Run it again, and contact support if it happens again."
TOO_SLOW = "The analysis took too long. Run it again to continue where it stopped."
GAVE_UP = "The analysis stopped unexpectedly several times."
TOO_MANY = f"A project can be analyzed up to {MAX_RECORDS} records. Split it into projects."
NOTHING_READ = "None of the records could be analyzed. Check them, then retry."


def make_claude() -> Claude:
    if not is_configured():  # the worker may not see what the API sees
        raise AgentError(SETUP)
    return Claude.from_settings()


class Superseded(Exception):
    """A newer run has replaced this one; it must write nothing more."""


class Continue(Exception):
    """This job's time is up; another picks up from what is saved."""


class Run:
    def __init__(self, row: dict):
        self.id, self.project_id = row["id"], row["project_id"]
        self.org_id, self.user_id = row["organization_id"], row["started_by"]

    def transaction(self):
        return transaction(self.org_id, self.user_id)

    def set(self, **values) -> None:
        assignments = "".join(f"{key} = %({key})s, " for key in values)
        with self.transaction() as conn:
            updated = conn.execute(
                f"update atlas.analysis_runs set {assignments}updated_at = now()"
                " where id = %(id)s and status = 'running' returning id",
                {**values, "id": self.id},
            ).fetchone()
        if updated is None:
            raise Superseded


class Recorded:
    """Writes every model call to agent_runs, and repeats a saved answer to a repeated request."""

    def __init__(self, claude, run: Run):
        self.claude, self.run = claude, run
        self.model = ""  # whichever answered last; a fallback may differ from the one asked
        self.calls = 0
        self.started = time.monotonic()

    def parse(self, agent, system, payload, schema, effort) -> Reply:
        request = json.dumps(
            [config.analysis_model, agent, system, payload, schema.__name__, effort],
            sort_keys=True,
        )
        digest = hashlib.sha256(request.encode()).hexdigest()
        with self.run.transaction() as conn:
            saved = conn.execute(
                "select model, output from atlas.agent_runs where project_id = %s"
                " and request_hash = %s and status = 'ok' limit 1",
                (self.run.project_id, digest),
            ).fetchone()
        if saved:
            self.model = saved["model"]
            return Reply(schema.model_validate(saved["output"]), saved["model"], 0, 0)

        # Only before a new call, and never before the first, so every job makes progress.
        if self.calls and time.monotonic() - self.started >= DEADLINE:
            raise Continue
        with self.run.transaction() as conn:
            if limits.budget_spent(conn):
                raise AgentError(limits.SPENT)
        self.calls += 1
        ids = [r["record_id"] for r in payload.get("records", [])]
        try:
            reply = self.claude.parse(agent, system, payload, schema, effort)
        except AgentError as exc:
            model = getattr(self.claude, "model", "")
            self._record(agent, model, "failed", ids, digest, error=str(exc))
            raise
        self._record(agent, reply.model, "ok", ids, digest, reply=reply)
        self.model = reply.model
        return reply

    def _record(self, agent, model, status, ids, digest, reply: Reply | None = None, error=None):
        tokens = (reply.input_tokens, reply.output_tokens) if reply else (0, 0)
        output = Jsonb(reply.data.model_dump()) if reply else None
        with self.run.transaction() as conn:
            # Locked so a deletion cannot fail the run between this check and the insert.
            if not conn.execute(
                "select 1 from atlas.analysis_runs where id = %s and status = 'running' for update",
                (self.run.id,),
            ).fetchone():
                raise Superseded
            conn.execute(
                "insert into atlas.agent_runs (organization_id, project_id, run_id, agent, model,"
                " status, input_ids, output, error, input_tokens, output_tokens, request_hash)"
                " values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    self.run.org_id,
                    self.run.project_id,
                    self.run.id,
                    agent,
                    model,
                    status,
                    Jsonb(ids),
                    output,
                    error,
                    *tokens,
                    digest,
                ),
            )
            conn.execute(
                "update atlas.analysis_runs set input_tokens = input_tokens + %s,"
                " output_tokens = output_tokens + %s, updated_at = now() where id = %s",
                (*tokens, self.run.id),
            )


def analyze(run_id: str, org_id: str, user_id: str) -> bool:
    """True if the run has to be queued again to finish."""
    with transaction(org_id, user_id) as conn:
        row = conn.execute(
            "update atlas.analysis_runs set status = 'running', attempts = attempts + 1,"
            " error = null, updated_at = now() where id = %s and status in ('queued', 'running')"
            " returning *",
            (run_id,),
        ).fetchone()
    if row is None:
        return False
    run = Run(row)
    try:
        if row["attempts"] > MAX_ATTEMPTS:
            _fail(run, GAVE_UP)
            return False
        _analyze(run)
    except Continue:
        try:
            run.set(status="queued", attempts=0)
        except Superseded:
            return False
        return True
    except Superseded:
        log.info("analysis run %s was replaced", run_id)
    except AgentError as exc:
        _fail(run, str(exc))
    except SoftTimeLimitExceeded:
        _fail(run, TOO_SLOW)
    except Exception:
        log.exception("analysis run %s failed", run_id)
        _fail(run, FAILED)
    return False


def _fail(run: Run, message: str) -> None:
    try:
        run.set(status="failed", error=message)
    except Superseded:
        pass


def _analyze(run: Run) -> None:
    with run.transaction() as conn:
        project = conn.execute(
            "select project_settings from atlas.projects where id = %s", (run.project_id,)
        ).fetchone()
        count = conn.execute(
            "select count(*) as n from atlas.experiences where project_id = %s", (run.project_id,)
        ).fetchone()["n"]
        pending = conn.execute(
            "select e.id::text as id, e.sanitized_text as text, e.affected_service as service"
            " from atlas.experiences e left join atlas.experience_analyses a"
            " on a.experience_id = e.id where e.project_id = %s and a.experience_id is null"
            " order by e.created_at, e.data_source_id, e.position",
            (run.project_id,),
        ).fetchall()
    if count > MAX_RECORDS:
        run.set(status="failed", error=TOO_MANY)
        return
    settings = project["project_settings"]
    claude = Recorded(make_claude(), run)

    skipped = _extract(run, claude, pending, settings.get("categories") or CATEGORIES)
    if pending and skipped == len(pending) == count:
        run.set(status="failed", error=NOTHING_READ, skipped_count=skipped)
        return

    run.set(stage="grouping", processed=0, total=0, skipped_count=skipped)
    warnings: list[str] = []
    patterns = discover(
        claude,
        _load(run),
        settings,
        progress=lambda done, total: run.set(processed=done, total=total),
        warnings=warnings,
    )
    run.set(warnings=Jsonb(warnings))
    _replace(run, patterns)


def _extract(run: Run, claude, pending: list[dict], categories: list[str]) -> int:
    """Returns how many records could not be read. Each batch is saved as it finishes."""
    run.set(stage="extracting", processed=0, total=len(pending))
    queue = [pending[i : i + extraction.BATCH] for i in range(0, len(pending), extraction.BATCH)]
    done = skipped = 0
    while queue:
        batch = queue.pop(0)
        try:
            results = extraction.extract(claude, batch, categories)
        except AgentError as exc:
            if not exc.splittable:
                raise
            if len(batch) > 1:
                middle = len(batch) // 2
                queue[:0] = [batch[:middle], batch[middle:]]
                continue
            results = {}
        _save(run, results, claude.model)
        done += len(batch)
        skipped += len(batch) - len(results)
        run.set(processed=done)
    return skipped


def _save(run: Run, results: dict, model: str) -> None:
    if not results:
        return
    vectors = embed([r.experience_summary for r in results.values()])
    with run.transaction() as conn:
        for (identifier, result), vector in zip(results.items(), vectors, strict=True):
            conn.execute(
                "insert into atlas.experience_analyses (experience_id, organization_id,"
                " project_id, summary, severity, journey_stage, is_friction, data, embedding,"
                " model, prompt_version)"
                " values (%s,%s,%s,%s,%s,%s,%s,%s,%s::real[]::extensions.vector,%s,%s)"
                " on conflict (experience_id) do nothing",
                (
                    identifier,
                    run.org_id,
                    run.project_id,
                    result.experience_summary,
                    result.severity,
                    result.journey_stage,
                    result.is_friction,
                    Jsonb(result.model_dump(exclude={"record_id"})),
                    vector.tolist(),
                    model,
                    extraction.PROMPT_VERSION,
                ),
            )


def _load(run: Run) -> list[Analyzed]:
    with run.transaction() as conn:
        rows = conn.execute(
            "select e.id::text as id, e.sanitized_text as text, a.summary, e.submitter_key,"
            " e.affected_service as service,"
            " e.data_source_id::text as source_id, a.severity, a.journey_stage, e.occurred_on,"
            " a.embedding::real[] as vector, a.is_friction"
            " from atlas.experiences e join atlas.experience_analyses a on a.experience_id = e.id"
            " where e.project_id = %s order by e.created_at, e.data_source_id, e.position",
            (run.project_id,),
        ).fetchall()
    return [Analyzed(**{**row, "vector": np.array(row["vector"])}) for row in rows]


def _replace(run: Run, patterns: list[Pattern]) -> None:
    """Swap in the new patterns in one transaction, or keep the old ones."""
    with run.transaction() as conn:
        current = conn.execute(
            "select status from atlas.analysis_runs where id = %s for update", (run.id,)
        ).fetchone()
        if current["status"] != "running":
            raise Superseded
        conn.execute("delete from atlas.friction_patterns where project_id = %s", (run.project_id,))
        for p in patterns:
            pattern_id = conn.execute(
                "insert into atlas.friction_patterns (organization_id, project_id, title,"
                " description, category, status, frequency, independent_submitters,"
                " unknown_independence, severity, scores, priority, high_priority,"
                " evidence_strength, confidence, confidence_reasons, services, journey_stages)"
                " values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id",
                (
                    run.org_id,
                    run.project_id,
                    _clean(p.title),
                    _clean(p.description),
                    _clean(p.category),
                    p.status,
                    p.frequency,
                    p.independent_submitters,
                    p.unknown_independence,
                    p.severity,
                    Jsonb(p.scores),
                    p.priority,
                    p.high_priority,
                    p.evidence_strength,
                    p.confidence,
                    Jsonb(p.confidence_reasons),
                    Jsonb(p.services),
                    Jsonb(p.journey_stages),
                ),
            ).fetchone()["id"]
            for m in p.members:
                conn.execute(
                    "insert into atlas.pattern_experiences (pattern_id, experience_id,"
                    " organization_id, similarity, kind) values (%s,%s,%s,%s,%s)",
                    (pattern_id, UUID(m.record_id), run.org_id, m.similarity, m.kind),
                )
        conn.execute(
            "update atlas.analysis_runs set status = 'completed', stage = '', pattern_count = %s,"
            " updated_at = now() where id = %s",
            (len(patterns), run.id),
        )
        audit(conn, run.org_id, run.user_id, "analysis.completed", "project", run.project_id)


def _clean(text: str) -> str:
    return text.replace("\x00", "")[:2000]
