"""Turn an uploaded file into text items with their location. No I/O and no redaction here."""

import csv
import io
import time
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import PurePath

from billiard.exceptions import SoftTimeLimitExceeded
from docx import Document
from docx.oxml.ns import qn
from pypdf import PdfReader

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_RECORDS = 5_000
MAX_PAGES = 500
MAX_RECORD_CHARS = 20_000
MAX_UNZIPPED_BYTES = 20 * 1024 * 1024
# Memory grows with the number of XML elements, far more than with their size on disk.
MAX_XML_TAGS = 500_000
MAX_COLUMNS = 200
MAX_DOCUMENT_CHARS = 2_000_000
MAX_PARSE_SECONDS = 120

EXTENSIONS = {"experiences": {".csv", ".txt"}, "document": {".txt", ".pdf", ".docx"}}
TEXT_COLUMNS = ("text", "experience", "feedback", "description", "complaint", "comment", "response")
COLUMNS = {
    "submitter": ("submitter_id", "submitter", "respondent_id"),
    "occurred_on": ("date", "submitted_at"),
    "service": ("service", "affected_service"),
    "reference": ("reference", "id"),
}


class IngestError(Exception):
    """The message is shown to the user.

    Column headers may hold personal data (a file without a header row), so they travel
    separately and are redacted before anyone sees them.
    """

    def __init__(self, message: str, columns: list[str] | None = None):
        super().__init__(message)
        self.columns = columns or []


@dataclass
class Item:
    text: str
    location: str
    submitter: str | None = None
    service: str | None = None
    occurred_on: date | None = None
    reference: str | None = None


@dataclass
class Parsed:
    items: list[Item]
    ignored_columns: list[str] = field(default_factory=list)
    skipped: int = 0
    warnings: list[str] = field(default_factory=list)


def check_extension(filename: str, kind: str) -> str:
    extension = PurePath(filename).suffix.lower()
    if extension not in EXTENSIONS[kind]:
        allowed = "CSV or TXT" if kind == "experiences" else "TXT, PDF or DOCX"
        raise IngestError(f"Upload a {allowed} file for this type of data.")
    return extension


def parse(filename: str, data: bytes, kind: str, text_column: str | None = None) -> Parsed:
    extension = check_extension(filename, kind)
    if not data.strip():
        raise IngestError("The file is empty.")
    if extension == ".csv":
        parsed = _csv(_decode(data), text_column)
    elif extension == ".pdf":
        parsed = Parsed(_pdf(data))
    elif extension == ".docx":
        parsed = Parsed(_docx(data))
    elif kind == "experiences":
        parsed = Parsed([Item(t, loc) for t, loc in _paragraphs(_decode(data))])
    else:
        parsed = Parsed([Item(t, loc) for t, loc in _paragraphs(_decode(data))])

    if not parsed.items:
        raise IngestError("No records were found in the file.")
    if len(parsed.items) > MAX_RECORDS:
        raise IngestError(f"The file has more than {MAX_RECORDS:,} records. Split it and retry.")
    # Documents are split into records only after redaction, so no identifier is cut in two.
    if kind == "document":
        _check_size(sum(len(item.text) for item in parsed.items))
        return parsed
    for item in parsed.items:
        if len(item.text) > MAX_RECORD_CHARS:
            raise IngestError(
                f"The record at {item.location} is over {MAX_RECORD_CHARS:,} characters."
            )
    return parsed


def _check_size(characters: int) -> None:
    if characters > MAX_DOCUMENT_CHARS:
        raise IngestError("The document holds too much text. Split it and retry.")


def _decode(data: bytes) -> str:
    if b"\x00" in data:
        raise IngestError("This is not a text file. Save it as UTF-8 text and retry.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _normal(header: str) -> str:
    return header.strip().lower().replace(" ", "_")


def _csv(text: str, text_column: str | None) -> Parsed:
    header_line = text.split("\n", 1)[0]
    delimiter = max(",;\t|", key=header_line.count)
    if delimiter not in header_line:
        delimiter = "\x1f"  # one column: commas in the text are not separators
    csv.field_size_limit(MAX_FILE_BYTES)
    try:
        table = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True))
    except csv.Error as exc:
        raise IngestError(f"The CSV could not be read: {exc}.") from exc

    headers = table[0] if table else []
    if len(headers) > MAX_COLUMNS:
        raise IngestError(f"The CSV has more than {MAX_COLUMNS} columns.")
    index = {_normal(h): i for i, h in enumerate(headers)}
    wanted = [_normal(text_column)] if text_column else list(TEXT_COLUMNS)
    text_at = next((index[n] for n in wanted if n in index), None)
    if text_at is None:
        raise IngestError(
            "No text column found. Name one column 'text', or enter the column to use.", headers
        )
    mapped = {
        key: next((index[n] for n in names if n in index), None) for key, names in COLUMNS.items()
    }
    used = {text_at, *mapped.values()}
    parsed = Parsed([], ignored_columns=[h for i, h in enumerate(headers) if i not in used])
    bad_dates = long_rows = 0

    for number, row in enumerate(table[1:], start=2):

        def cell(at, row=row):
            return row[at].strip() if at is not None and at < len(row) else ""

        if not any(value.strip() for value in row):
            continue
        if any(value.strip() for value in row[len(headers) :]):
            long_rows += 1
        if not cell(text_at):
            parsed.skipped += 1
            continue
        raw_date = cell(mapped["occurred_on"])
        occurred = None
        if raw_date:
            try:
                occurred = datetime.fromisoformat(raw_date).date()
            except ValueError:
                bad_dates += 1
        parsed.items.append(
            Item(
                cell(text_at).replace("\r\n", "\n"),
                f"row {number}",
                submitter=cell(mapped["submitter"]) or None,
                service=cell(mapped["service"]) or None,
                occurred_on=occurred,
                reference=cell(mapped["reference"]) or None,
            )
        )
    if bad_dates:
        parsed.warnings.append(
            f"{bad_dates} date(s) were not in YYYY-MM-DD form and were left out."
        )
    if long_rows:
        parsed.warnings.append(
            f"{long_rows} row(s) had more values than columns. Text with commas must be quoted,"
            " or it is cut short."
        )
    return parsed


def _lines(first: int, last: int) -> str:
    return f"line {first}" if first == last else f"lines {first}-{last}"


def _paragraphs(text: str) -> list[tuple[str, str]]:
    result, block, start = [], [], 0
    for number, line in enumerate([*text.splitlines(), ""], start=1):
        if line.strip():
            start = start or number
            block.append(line.strip())
        elif block:
            result.append(("\n".join(block), _lines(start, number - 1)))
            block, start = [], 0
    return result


def _pdf(data: bytes) -> list[Item]:
    unreadable = IngestError("The PDF could not be read. It may be damaged.")
    if not data.startswith(b"%PDF"):
        raise unreadable
    deadline = time.monotonic() + MAX_PARSE_SECONDS
    items, size = [], 0
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise IngestError("The PDF is protected by a password. Remove it and retry.")
        if len(reader.pages) > MAX_PAGES:
            raise IngestError(f"The PDF has more than {MAX_PAGES} pages.")
        for number, page in enumerate(reader.pages, 1):
            if time.monotonic() > deadline:
                raise IngestError("The PDF takes too long to read. Split it and retry.")
            text = (page.extract_text() or "").replace("\x00", "").strip()
            size += len(text)
            _check_size(size)
            if text:
                items.append(Item(text, f"page {number}"))
    except (IngestError, SoftTimeLimitExceeded):
        raise
    except Exception as exc:  # pypdf raises many types on damaged input
        raise unreadable from exc
    if not items:
        raise IngestError(
            "The PDF has no selectable text (it may be a scan). Text recognition is not supported."
        )
    return items


def _docx(data: bytes) -> list[Item]:
    unreadable = IngestError("The DOCX could not be read. It may be damaged.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > MAX_UNZIPPED_BYTES:
                raise IngestError("The DOCX is too large when unpacked.")
            xml = (e for e in archive.infolist() if e.filename.endswith((".xml", ".rels")))
            if sum(archive.read(e).count(b"<") for e in xml) > MAX_XML_TAGS:
                raise IngestError("The DOCX is too large when unpacked.")
        document = Document(io.BytesIO(data))
        texts = [p.text for p in document.paragraphs]
        # Walk the XML: python-docx's row.cells repeats a merged cell once per spanned column.
        for table in document.tables:
            for row in table._tbl.tr_lst:
                cells = (" ".join(t.text or "" for t in c.iter(qn("w:t"))) for c in row.tc_lst)
                texts.append(" | ".join(filter(None, cells)))
    except (IngestError, SoftTimeLimitExceeded):
        raise
    except Exception as exc:
        raise unreadable from exc
    return [Item(t.strip(), f"paragraph {n}") for n, t in enumerate(texts, 1) if t.strip()]
