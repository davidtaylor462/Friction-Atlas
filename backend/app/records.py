"""Redact parsed items and write them with their originals."""

import re
from collections.abc import Callable
from pathlib import PurePath
from uuid import UUID, uuid4

from psycopg import Connection

from app.ingestion import MAX_RECORDS, IngestError, Item
from app.redaction import IDENTIFIERS, redact, redact_document, submitter_key

# A reference number must survive, or a record cannot be traced back to its source system.
_REFERENCE = ["EMAIL_ADDRESS", "US_SSN", "CREDIT_CARD", "IBAN_CODE"]
MAX_COLUMNS_SHOWN = 30


def _count(found: dict[str, int], more: dict[str, int]) -> None:
    for label, count in more.items():
        found[label] = found.get(label, 0) + count


def redact_item(org_id: UUID, item: Item, found: dict[str, int]) -> dict:
    """Every free-text field is redacted; the submitter identifier is only ever hashed."""

    def clean(value: str | None, entities: list[str] | None = None) -> str | None:
        if not value:
            return None
        result = redact(value, entities)
        _count(found, result.found)
        return result.text

    reference = item.reference
    return {
        "text": clean(item.text),
        # Name detection would turn services such as "Parks" into [NAME].
        "service": clean(item.service, IDENTIFIERS),
        "reference": clean(reference, None if reference and " " in reference else _REFERENCE),
        "submitter_key": submitter_key(org_id, item.submitter),
        "occurred_on": item.occurred_on,
        "location": item.location,
        "original": item.text,
    }


def redact_rows(
    org_id: UUID,
    kind: str,
    items: list[Item],
    found: dict[str, int],
    progress: Callable[[int], None],
) -> list[dict]:
    rows: list[dict] = []
    for number, item in enumerate(items, 1):
        if kind == "experiences":
            rows.append(redact_item(org_id, item, found))
        else:
            rows += [
                {"text": text, "original": original, "location": item.location}
                for text, original in redact_document(item.text, found)
            ]
            if len(rows) > MAX_RECORDS:
                raise IngestError(
                    f"The document makes more than {MAX_RECORDS:,} records. Split it and retry."
                )
        if number % 50 == 0:
            progress(number)
    return rows


def safe_columns(headers: list[str]) -> list[str]:
    """Headers fit to display. A long one is probably a complaint in a file with no header row."""
    shown = []
    for number, header in enumerate(headers[:MAX_COLUMNS_SHOWN], 1):
        header = header.strip()
        if len(header) > 40 or len(header.split()) > 5:
            shown.append(f"(column {number})")
        else:
            shown.append(redact(header).text)
    if len(headers) > MAX_COLUMNS_SHOWN:
        shown.append(f"and {len(headers) - MAX_COLUMNS_SHOWN} more")
    return shown


def redact_file_name(name: str) -> str:
    """File names often carry people's names and numbers, joined in ways prose is not."""
    stem, suffix = PurePath(name).stem, PurePath(name).suffix
    text, hit = stem, False
    for loosen in (
        lambda t: t,
        lambda t: re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=\d)", " ", t.replace("_", " ")),
        lambda t: t.replace("-", " "),
    ):
        result = redact(loosen(text))
        text, hit = result.text, hit or bool(result.found)
    return f"{text}{suffix}" if hit else name


def write(conn: Connection, source: dict, rows: list[dict]) -> None:
    """Replace a source's records, so running a job twice cannot duplicate them."""
    experiences = source["kind"] == "experiences"
    table = "experiences" if experiences else "document_chunks"
    conn.execute(f"delete from atlas.{table} where data_source_id = %s", (source["id"],))
    ids = [uuid4() for _ in rows]
    owner = (source["organization_id"], source["project_id"], source["id"])
    with conn.cursor() as cursor:
        if experiences:
            cursor.executemany(
                "insert into atlas.experiences (id, organization_id, project_id, data_source_id,"
                " position, sanitized_text, affected_service, source_reference,"
                " external_reference, submitter_key, occurred_on)"
                " values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                [
                    (
                        i,
                        *owner,
                        n,
                        r["text"],
                        r["service"],
                        r["location"],
                        r["reference"],
                        r["submitter_key"],
                        r["occurred_on"],
                    )
                    for n, (i, r) in enumerate(zip(ids, rows, strict=True), 1)
                ],
            )
            originals = "atlas.experience_originals (experience_id, organization_id, text)"
        else:
            cursor.executemany(
                "insert into atlas.document_chunks (id, organization_id, project_id,"
                " data_source_id, position, sanitized_text, location)"
                " values (%s,%s,%s,%s,%s,%s,%s)",
                [
                    (i, *owner, n, r["text"], r["location"])
                    for n, (i, r) in enumerate(zip(ids, rows, strict=True), 1)
                ],
            )
            originals = "atlas.chunk_originals (chunk_id, organization_id, text)"
        cursor.executemany(
            f"insert into {originals} values (%s,%s,%s)",
            [(i, source["organization_id"], r["original"]) for i, r in zip(ids, rows, strict=True)],
        )
