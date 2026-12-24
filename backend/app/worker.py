"""Background processing of uploads and analyses.

uv run celery -A app.worker worker -Q celery --concurrency 2      # uploads
uv run celery -A app.worker worker -Q analysis --concurrency 1    # analyses
"""

import logging
from uuid import UUID

from billiard.exceptions import SoftTimeLimitExceeded
from celery import Celery
from psycopg.types.json import Jsonb

from app import records, storage
from app.analysis import job
from app.core.config import settings
from app.db.context import audit, transaction
from app.ingestion import IngestError, parse
from app.investigation import job as investigation_job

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
    },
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
            " processed = 0, attempts = attempts + 1, updated_at = now() where id = %s returning *",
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
        conn.execute("select 1 from atlas.data_sources where id = %s for update", (source["id"],))
        records.write(conn, source, rows)
        conn.execute(
            "update atlas.data_sources set processing_status = 'ready', processed = %s,"
            " skipped_count = %s, ignored_columns = %s, warnings = %s, redactions = %s,"
            " updated_at = now() where id = %s",
            (
                len(rows),
                parsed.skipped,
                Jsonb(parsed.ignored_columns),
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
