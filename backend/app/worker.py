"""Background processing of uploads and analyses.

uv run celery -A app.worker worker -Q celery --concurrency 2      # uploads
uv run celery -A app.worker worker -Q analysis --concurrency 1    # analyses
"""

import logging
from datetime import timedelta
from uuid import UUID

from billiard.exceptions import SoftTimeLimitExceeded
from celery import Celery
from psycopg.types.json import Jsonb

from app import deletion, records, storage
from app.analysis import job
from app.core.config import settings
from app.db.context import audit, transaction
from app.ingestion import IngestError, parse
from app.investigation import job as investigation_job
from app.opportunity import job as opportunity_job

log = logging.getLogger(__name__)

celery = Celery("friction_atlas", broker=settings.redis_url)
celery.conf.update(
    # A job whose worker is killed is delivered again; writing is idempotent, attempts are capped.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Below the 10 minutes after which the API treats a silent job as lost.
    task_soft_time_limit=480,
    task_time_limit=540,
    worker_max_memory_per_child=1_500_000,  # KiB
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    # Analyses are long. On their own queue they cannot hold up anyone's uploads.
    task_routes={
        "analyze_project": {"queue": "analysis"},
        "investigate_pattern": {"queue": "analysis"},
        "propose_opportunities": {"queue": "analysis"},
    },
    # Run by `celery -B` on the uploads worker.
    beat_schedule={"retention": {"task": "apply_retention", "schedule": timedelta(hours=1)}},
    broker_connection_timeout=2,
    broker_transport_options={
        "socket_connect_timeout": 2,
        "socket_timeout": 5,
        # Longer than any job, or Redis hands a running one to a second worker.
        "visibility_timeout": 7200,
    },
)

FAILED = "Processing failed. Retry, and contact support if it happens again."
TOO_SLOW = "Processing took too long. Split the file and retry."
GAVE_UP = "Processing stopped unexpectedly several times. Check the file, then retry."
MAX_ATTEMPTS = 3


def _set(org_id, user_id, source_id, **values) -> None:
    assignments = ", ".join(f"{key} = %({key})s" for key in values)
    with transaction(org_id, user_id) as conn:
        conn.execute(
            f"update atlas.data_sources set {assignments}, updated_at = now() where id = %(id)s",
            {**values, "id": source_id},
        )


def process_source(source_id: str, org_id: str, user_id: str) -> None:
    with transaction(org_id, user_id) as conn:
        source = conn.execute(
            "update atlas.data_sources set processing_status = 'processing', error = null,"
            " processed = 0, attempts = attempts + 1, updated_at = now() where id = %s"
            # A second delivery of a finished job would give the records new ids.
            " and processing_status in ('queued', 'processing') returning *",
            (source_id,),
        ).fetchone()
    if source is None:
        return
    if source["attempts"] > MAX_ATTEMPTS:
        _set(org_id, user_id, source_id, processing_status="failed", error=GAVE_UP)
        return
    try:
        _ingest(source, UUID(str(org_id)), user_id)
    except IngestError as exc:
        message = str(exc)
        if exc.columns:
            message += f" Columns in this file: {', '.join(records.safe_columns(exc.columns))}."
        _set(org_id, user_id, source_id, processing_status="failed", error=message)
    except SoftTimeLimitExceeded:
        _set(org_id, user_id, source_id, processing_status="failed", error=TOO_SLOW)
    except Exception:
        log.exception("processing source %s failed", source_id)
        _set(org_id, user_id, source_id, processing_status="failed", error=FAILED)


def _ingest(source: dict, org_id: UUID, user_id: str) -> None:
    data = storage.get(source["storage_path"])
    name = f"upload.{source['source_type']}"
    parsed = parse(name, data, source["kind"], source["text_column"])
    _set(org_id, user_id, source["id"], total=len(parsed.items))

    found: dict[str, int] = {}
    rows = records.redact_rows(
        org_id,
        source["kind"],
        parsed.items,
        found,
        lambda done: _set(org_id, user_id, source["id"], processed=done),
    )

    with transaction(org_id, user_id) as conn:
        # Serializes two deliveries of the same job.
        current = conn.execute(
            "select processing_status from atlas.data_sources where id = %s for update",
            (source["id"],),
        ).fetchone()
        if current is None or current["processing_status"] != "processing":
            return
        records.write(conn, source, rows)
        conn.execute(
            "update atlas.data_sources set processing_status = 'ready', processed = %s,"
            " skipped_count = %s, ignored_columns = %s, warnings = %s, redactions = %s,"
            " updated_at = now() where id = %s",
            (
                len(rows),
                parsed.skipped,
                # A file without a header row has data here.
                Jsonb(records.safe_columns(parsed.ignored_columns)),
                Jsonb(parsed.warnings),
                Jsonb(found),
                source["id"],
            ),
        )
        audit(conn, org_id, user_id, "source.processed", "data_source", source["id"])


task = celery.task(name="process_source")(process_source)


def enqueue(source_id: str, org_id: str, user_id: str) -> None:
    """Raises if the queue cannot be reached, instead of blocking the request."""
    task.apply_async((source_id, org_id, user_id), retry=False)


def analyze_project(run_id: str, org_id: str, user_id: str) -> None:
    if job.analyze(run_id, org_id, user_id):
        enqueue_analysis(run_id, org_id, user_id)


# Every answer is saved, so a run cut off by these limits repeats no paid call when started again.
analysis_task = celery.task(name="analyze_project", soft_time_limit=3600, time_limit=3660)(
    analyze_project
)


def enqueue_analysis(run_id: str, org_id: str, user_id: str) -> None:
    analysis_task.apply_async((run_id, org_id, user_id), retry=False)


investigate_pattern = investigation_job.run
investigation_task = celery.task(name="investigate_pattern", soft_time_limit=3600, time_limit=3660)(
    investigate_pattern
)


def enqueue_investigation(investigation_id: str, org_id: str, user_id: str) -> None:
    investigation_task.apply_async((investigation_id, org_id, user_id), retry=False)


# Stands in as the actor when an organization has no admin left.
SYSTEM_USER = "00000000-0000-0000-0000-000000000000"


def apply_retention() -> None:
    """Delete sources older than their organization allows, with all that was made from them."""
    with transaction(None, SYSTEM_USER) as conn:
        expired = conn.execute("select * from atlas.expired_sources()").fetchall()
    for row in expired:
        org, user = row["organization_id"], row["admin_id"] or SYSTEM_USER
        try:
            with transaction(org, user) as conn:
                source = conn.execute(
                    # Asked again here: an admin may have changed the period since the list.
                    "select s.project_id from atlas.data_sources s"
                    " join atlas.organizations o on o.id = s.organization_id where s.id = %s"
                    " and s.created_at < now() - make_interval(days => o.retention_days)",
                    (row["source_id"],),
                ).fetchone()
                if source:
                    deletion.delete(conn, source["project_id"], [row["source_id"]])
                    audit(conn, org, user, "source.expired", "data_source", row["source_id"])
        except deletion.Busy:
            log.info("source %s is in use; it will be deleted next time", row["source_id"])
        except Exception:
            log.exception("could not apply retention to source %s", row["source_id"])


retention_task = celery.task(name="apply_retention")(apply_retention)


propose_opportunities = opportunity_job.run
opportunity_task = celery.task(name="propose_opportunities")(propose_opportunities)


def enqueue_opportunities(investigation_id: str, org_id: str, user_id: str) -> None:
    opportunity_task.apply_async((investigation_id, org_id, user_id), retry=False)
