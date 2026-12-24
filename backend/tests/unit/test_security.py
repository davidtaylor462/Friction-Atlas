"""Regressions from the security review."""

import io
import zipfile

import pytest

from app.ingestion import IngestError, parse
from app.redaction import redact
from tests import files
from tests.unit.test_claude_client import Out, client_returning, response


@pytest.mark.parametrize(
    "text, name",
    [
        ("My name is Susan Park", "Susan Park"),
        ("I am Robert Hall", "Robert Hall"),
        ("I am Kim Park.", "Kim Park"),
        ("Mr. Hall helped me", "Hall"),
        ("Maria Gonzalez office visit", "Maria Gonzalez"),
        ("Regards,\nJohn Smith\nLibrary user since 2010", "John Smith"),
    ],
)
def test_a_person_is_not_taken_for_a_place(text, name):
    assert name not in redact(text).text


def test_a_docx_made_of_endless_elements_is_refused():
    source = io.BytesIO(files.docx("hello"))
    packed = io.BytesIO()
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as new:
        for entry in old.infolist():
            data = old.read(entry)
            if entry.filename == "word/document.xml":
                data = data.replace(b"<w:body>", b"<w:body>" + b"<w:p/>" * 600_000)
            new.writestr(entry, data)
    with pytest.raises(IngestError, match="too large"):
        parse("a.docx", packed.getvalue(), "document", None)


def test_a_csv_with_absurdly_many_columns_is_refused():
    data = ("text," + "," * 500 + "\nhello\n").encode()
    with pytest.raises(IngestError, match="columns"):
        parse("a.csv", data, "experiences", None)


def test_a_nul_character_in_an_answer_is_removed():
    claude, _ = client_returning(response(text='{"answer": "a\\u0000b"}'))
    assert claude.parse("test", "s", {}, Out, "low").data.answer == "ab"
