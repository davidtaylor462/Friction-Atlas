"""The background job that proposes interventions for an approved report."""

import logging

from billiard.exceptions import SoftTimeLimitExceeded
from psycopg.types.json import Jsonb

from app.agents.client import SETUP, AgentError, Claude, is_configured
from app.agents.opportunity import propose
from app.db.context import audit, transaction
from app.opportunity import rank

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
FAILED = "Writing proposals failed. Retry, and contact support if it happens again."
CHANGED = "The report changed while proposals were being written. Approve it, then retry."
UNTIED = "The model tied no proposal to an approved finding. Retry."
# The approved report, only while the approval still stands.
APPROVED = (
    "select r.content, r.version from atlas.investigations i join atlas.reports r"
    " on r.investigation_id = i.id where i.id = %s and i.review_status = 'approved'"
    " order by r.version desc limit 1"
)


def make_claude() -> Claude:
    if not is_configured():
        raise AgentError(SETUP)
    return Claude.from_settings()


def run(investigation_id: str, org_id: str, user_id: str) -> None:
    with transaction(org_id, user_id) as conn:
        row = conn.execute(
            "update atlas.investigations set opportunity_status = 'running',"
            " opportunity_attempts = opportunity_attempts + 1, opportunity_updated_at = now()"
            " where id = %s and opportunity_status in ('queued', 'running')"
            " returning project_id, opportunity_attempts",
            (investigation_id,),
        ).fetchone()
        report = conn.execute(APPROVED, (investigation_id,)).fetchone() if row else None
    if row is None:
        return
    job = (investigation_id, org_id, user_id)
    try:
        if row["opportunity_attempts"] > MAX_ATTEMPTS:
            raise AgentError(FAILED)
        if report is None:
            raise AgentError(CHANGED)
        _propose(job, row["project_id"], report)
    except AgentError as exc:
        _fail(job, str(exc))
    except SoftTimeLimitExceeded:
        _fail(job, FAILED)
    except Exception:
        log.exception("proposals for investigation %s failed", investigation_id)
        _fail(job, FAILED)


def _fail(job: tuple, message: str) -> None:
    investigation_id, org_id, user_id = job
    with transaction(org_id, user_id) as conn:
        conn.execute(
            "update atlas.investigations set opportunity_status = 'failed',"
            " opportunity_error = %s where id = %s and opportunity_status = 'running'",
            (message, investigation_id),
        )


def _propose(job: tuple, project_id, report: dict) -> None:
    investigation_id, org_id, user_id = job
    content = report["content"]
    payload = {
        "items": [
            {"key": i["key"], "kind": i["kind"], "statement": i["statement"]}
            for i in content["items"]
        ],
        "sample": content["sample"],
    }
    ids = [i["key"] for i in payload["items"]]
    claude = make_claude()
    try:
        reply = propose(claude, payload)
    except AgentError as exc:
        _record(job, project_id, ids, getattr(claude, "model", ""), error=str(exc))
        raise
    _record(job, project_id, ids, reply.model, reply=reply)

    kept = []
    for proposal in reply.data.opportunities[:5]:
        tied = [key for key in proposal.based_on if key in ids]
        if tied:
            data = {**proposal.model_dump(), "based_on": tied}
            kept.append(rank(_without_nul(data), content))
    if not kept:
        raise AgentError(UNTIED)

    with transaction(org_id, user_id) as conn:
        current = conn.execute(
            "select opportunity_status from atlas.investigations where id = %s for update",
            (investigation_id,),
        ).fetchone()
        if current is None or current["opportunity_status"] != "running":
            return
        latest = conn.execute(APPROVED, (investigation_id,)).fetchone()
        if latest is None or latest["version"] != report["version"]:
            raise AgentError(CHANGED)
        # A person's accept or dismiss is kept; undecided proposals are replaced.
        conn.execute(
            "delete from atlas.opportunities where investigation_id = %s and status = 'proposed'",
            (investigation_id,),
        )
        for data in kept:
            conn.execute(
                "insert into atlas.opportunities (organization_id, investigation_id,"
                " report_version, data, score) values (%s, %s, %s, %s, %s)",
                (org_id, investigation_id, report["version"], Jsonb(data), data["score"]),
            )
        conn.execute(
            "update atlas.investigations set opportunity_status = 'completed',"
            " opportunity_error = null where id = %s",
            (investigation_id,),
        )
        audit(conn, org_id, user_id, "opportunities.proposed", "investigation", investigation_id)


def _without_nul(data: dict) -> dict:
    return {k: v.replace("\x00", "") if isinstance(v, str) else v for k, v in data.items()}


def _record(job: tuple, project_id, ids, model, reply=None, error=None) -> None:
    investigation_id, org_id, user_id = job
    tokens = (reply.input_tokens, reply.output_tokens) if reply else (0, 0)
    with transaction(org_id, user_id) as conn:
        conn.execute(
            "insert into atlas.agent_runs (organization_id, project_id, investigation_id, agent,"
            " model, status, input_ids, output, error, input_tokens, output_tokens)"
            " values (%s,%s,%s,'opportunity',%s,%s,%s,%s,%s,%s,%s)",
            (
                org_id,
                project_id,
                investigation_id,
                model,
                "ok" if reply else "failed",
                Jsonb(ids),
                Jsonb(reply.data.model_dump()) if reply else None,
                error,
                *tokens,
            ),
        )
        conn.execute(
            "update atlas.investigations set input_tokens = input_tokens + %s,"
            " output_tokens = output_tokens + %s where id = %s",
            (*tokens, investigation_id),
        )
