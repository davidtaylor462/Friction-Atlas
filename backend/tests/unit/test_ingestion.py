from datetime import date

import pytest

from app.ingestion import IngestError, parse
from tests import files


def rows(data: bytes, **kwargs):
    return parse("a.csv", data, "experiences", **kwargs)


def test_csv_maps_known_columns_and_drops_the_rest():
    data = (
        b"Feedback,Submitter ID,Date,Service,Reference,Home Address\n"
        b"Permit form unclear,u1,2026-03-04,Permits,T-1,12 Elm Street\n"
    )
    parsed = rows(data)
    item = parsed.items[0]
    assert (item.text, item.submitter, item.service, item.reference) == (
        "Permit form unclear",
        "u1",
        "Permits",
        "T-1",
    )
    assert (item.occurred_on, item.location) == (date(2026, 3, 4), "row 2")
    assert parsed.ignored_columns == ["Home Address"]


@pytest.mark.parametrize(
    "data",
    [
        '\ufefftext;service\n"Queue, very long";Caf\u00e9\n'.encode(),
        'text;service\n"Queue, very long";Caf\u00e9\n'.encode("cp1252"),
        "text\tservice\nQueue, very long\tCaf\u00e9\n".encode(),
    ],
)
def test_excel_style_csv(data):
    item = rows(data).items[0]
    assert (item.text, item.service) == ("Queue, very long", "Caf\u00e9")


def test_quoted_newlines_and_blank_rows():
    parsed = rows(b'text,service\n"line one\nline two",A\n\n,B\nlast,C\n')
    assert [i.text for i in parsed.items] == ["line one\nline two", "last"]
    assert parsed.skipped == 1


def test_single_column_csv():
    assert rows(b"text\nhello, world\n").items[0].text == "hello, world"


def test_chosen_text_column():
    assert rows(b"notes,x\nhello,1\n", text_column="notes").items[0].text == "hello"


def test_unreadable_date_is_not_guessed():
    parsed = rows(b"text,date\nhello,03/04/2026\n")
    assert parsed.items[0].occurred_on is None
    assert any("date" in w for w in parsed.warnings)


def test_txt_experiences_split_on_blank_lines():
    parsed = parse("a.txt", b"first\nstill first\n\n\nsecond\n", "experiences")
    assert [(i.text, i.location) for i in parsed.items] == [
        ("first\nstill first", "lines 1-2"),
        ("second", "line 5"),
    ]


def test_pdf_pages_keep_page_numbers():
    parsed = parse("p.pdf", files.pdf("Permit policy", "", "Appeals"), "document")
    assert [(i.text, i.location) for i in parsed.items] == [
        ("Permit policy", "page 1"),
        ("Appeals", "page 3"),
    ]


def test_docx_paragraphs_and_tables():
    parsed = parse("d.docx", files.docx("Intro", table=[["Fee", "10"]]), "document")
    text = " ".join(i.text for i in parsed.items)
    assert "Intro" in text and "Fee" in text and "10" in text


@pytest.mark.parametrize(
    "name,data,kind,message",
    [
        ("a.csv", b"", "experiences", "empty"),
        ("a.csv", b"text\n", "experiences", "No records"),
        ("a.csv", b"name,age\nx,1\n", "experiences", "No text column"),
        ("a.csv", b"PK\x03\x04\x00\x00binary", "experiences", "not a text file"),
        ("a.csv", b"text\n" + b"x\n" * 5001, "experiences", "5,000"),
        ("a.csv", b"text\n" + b"x" * 20001 + b"\n", "experiences", "20,000"),
        ("a.csv", b"text\n" + b"x" * 200_000 + b"\n", "experiences", "20,000"),
        ("a.exe", b"x", "experiences", "CSV or TXT"),
        ("a.csv", b"text\nx", "document", "TXT, PDF or DOCX"),
        ("a.pdf", b"not a pdf", "document", "could not be read"),
        ("a.pdf", b"%PDF-1.4 truncated", "document", "could not be read"),
        ("a.pdf", files.encrypted_pdf(), "document", "password"),
        ("a.pdf", files.pdf(""), "document", "no selectable text"),
        ("a.docx", b"not a zip", "document", "could not be read"),
        ("a.docx", files.zip_bomb(), "document", "too large"),
    ],
    ids=lambda v: v[:20] if isinstance(v, str) else None,
)
def test_bad_files_get_a_clear_message(name, data, kind, message):
    with pytest.raises(IngestError, match=message):
        parse(name, data, kind)


def test_missing_text_column_reports_the_headers_separately():
    with pytest.raises(IngestError) as caught:
        parse("a.csv", b"name,age\nx,1\n", "experiences")
    assert caught.value.columns == ["name", "age"] and "age" not in str(caught.value)
