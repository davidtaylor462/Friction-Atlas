import io

from pypdf import PdfReader

from app.report import pdf


def text_of(*blocks):
    data = pdf.render([("title", "Report"), *blocks])
    pages = PdfReader(io.BytesIO(data)).pages
    return " ".join(" ".join(page.extract_text() for page in pages).split())


def test_characters_the_font_lacks_are_marked_not_dropped():
    text = text_of(("quote", "“日本語” — a.csv, row 1"))
    assert "\ufffd\ufffd\ufffd" in text
    assert "HTML export shows them" in text


def test_quoted_text_is_not_rewritten():
    text = text_of(("quote", "total {nb} pages"), ("p", "two\tthree"))
    assert "total {nb} pages" in text
    assert "two three" in text
    assert "HTML export" not in text
