"""Regressions from the milestone 2 review."""

import time

import pytest

from app import ingestion
from app.core.config import Settings
from app.ingestion import IngestError, parse
from app.records import redact_file_name, redact_item, safe_columns
from app.redaction import redact, redact_document
from tests import files


@pytest.mark.parametrize("unit", ["!?", "=", "=!", "a.", "!? ", "1-", "x"])
def test_pathological_text_is_redacted_quickly(unit):
    redact("warm up")
    text = (unit * 20_000)[:20_000]
    started = time.monotonic()
    redact(text)
    assert time.monotonic() - started < 5


def test_column_names_are_redacted_and_data_rows_are_not_echoed():
    headers = [
        "Notes from Jane Doe 415-867-5309",
        "service",
        "I was evicted and nobody at the office would help me",
    ]
    shown = safe_columns(headers)
    assert "Jane" not in str(shown) and "867" not in str(shown) and "evicted" not in str(shown)
    assert "service" in shown


@pytest.mark.parametrize("filler", ["x " * 741, "word " * 297])
@pytest.mark.parametrize("secret", ["(415) 867-5309", "123 Main Street", "jane.doe@example.org"])
def test_identifiers_are_not_split_across_document_chunks(filler, secret):
    for shift in range(0, 24, 3):
        text = filler + "y" * shift + f" call {secret} today " + filler
        pieces = redact_document(text, {})
        assert len(pieces) > 1
        clean = " ".join(p for p, _ in pieces)
        for part in secret.split():
            assert part not in clean, (shift, part)
        assert " ".join(original for _, original in pieces).split() == text.split()


@pytest.mark.parametrize(
    "name",
    [
        "complaint_123-45-6789.csv",
        "complaint_415-867-5309_123-45-6789.csv",
        "JaneDoe415-867-5309.csv",
        "jane_doe@example.org.csv",
    ],
)
def test_file_names(name):
    shown = redact_file_name(name)
    for secret in ("123-45-6789", "867-5309", "jane", "Jane"):
        assert secret not in shown, shown
    assert shown.endswith(".csv")


def test_ordinary_file_name_is_kept():
    assert redact_file_name("permit-feedback_2026.csv") == "permit-feedback_2026.csv"


@pytest.mark.parametrize(
    "secret",
    [
        "1200 5th Avenue",
        "42 elm street",
        "12B Baker Street, Apt 4",
        "742 Evergreen Terrace",
        "88 Oak Hill Circle",
        "15 N. 3rd St, Apt 2B",
        "PO Box 1123",
        "123 45 6789",
        "03/14/1961",
        "D123-4567-8901",
        "0045-7781-22",
        "555-0132",
    ],
)
def test_more_identifier_formats(secret):
    lead = {"03/14/1961": "DOB ", "D123-4567-8901": "driver licence ", "0045-7781-22": "account "}
    text = f"Please note {lead.get(secret, '')}{secret} on file."
    assert secret not in redact(text).text, redact(text).text


@pytest.mark.parametrize(
    "text",
    [
        "After 45 Minutes At The Drive through window I left.",
        "30 Days After The Court hearing nothing happened.",
        "It was 3 times to get there by the way.",
        "We met at 10::30 and again at 11::00.",
        "I went to the Martin Luther King Library for help.",
        "The queue at the Parks office took 45 minutes.",
    ],
)
def test_not_over_redacted(text):
    assert redact(text).text == text


def test_service_and_reference_keep_their_meaning():
    from uuid import uuid4

    for service, reference in [("Parks", "20260012345"), ("Martin Luther King Library", "T-1")]:
        item = ingestion.Item("x", "row 2", service=service, reference=reference)
        row = redact_item(uuid4(), item, {})
        assert (row["service"], row["reference"]) == (service, reference)
    item = ingestion.Item("x", "row 2", service="ask bob@example.org", reference="Jane Doe 12")
    row = redact_item(uuid4(), item, {})
    assert "bob@" not in row["service"] and "Jane" not in row["reference"]


def test_docx_with_huge_merged_cell_is_read_quickly():
    import io

    from docx import Document
    from docx.oxml.ns import qn

    document = Document()
    cell = document.add_table(rows=1, cols=1).cell(0, 0)
    cell.text = "Fee"
    span = cell._tc.get_or_add_tcPr().makeelement(qn("w:gridSpan"), {qn("w:val"): "50000000"})
    cell._tc.get_or_add_tcPr().append(span)
    out = io.BytesIO()
    document.save(out)
    started = time.monotonic()
    assert parse("d.docx", out.getvalue(), "document").items[0].text == "Fee"
    assert time.monotonic() - started < 5


def test_slow_pdf_is_abandoned(monkeypatch):
    monkeypatch.setattr(ingestion, "MAX_PARSE_SECONDS", 0)
    with pytest.raises(IngestError, match="too long"):
        parse("p.pdf", files.pdf("a", "b"), "document")


def test_huge_document_text_is_refused(monkeypatch):
    monkeypatch.setattr(ingestion, "MAX_DOCUMENT_CHARS", 100)
    for name, data in [("a.txt", b"word " * 100), ("p.pdf", files.pdf("x" * 60, "y" * 60))]:
        with pytest.raises(IngestError, match="too much text"):
            parse(name, data, "document")


def test_unquoted_commas_are_reported():
    parsed = parse("a.csv", b"text,submitter\nI waited, then left,u1\nfine,u2,,\n", "experiences")
    assert any("1 row(s) had more values than columns" in w for w in parsed.warnings)


@pytest.mark.parametrize(
    "values",
    [
        {"submitter_hash_secret": ""},
        {
            "supabase_url": "https://abc.supabase.co",
            "submitter_hash_secret": "local-development-only",
        },
    ],
)
def test_unsafe_hash_secret_is_refused(values):
    with pytest.raises(ValueError, match="SUBMITTER_HASH_SECRET"):
        Settings(_env_file=None, **values)
