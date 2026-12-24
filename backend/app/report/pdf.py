"""The same blocks as a PDF. DejaVu covers Latin, Greek and Cyrillic, not CJK; a character it
lacks is printed as a visible mark, never dropped."""

from pathlib import Path

from fontTools.ttLib import TTFont
from fpdf import FPDF

FONTS = Path(__file__).parent / "fonts"
COVERED = set(TTFont(FONTS / "DejaVuSans.ttf").getBestCmap())
MISSING = "\ufffd"
NOTICE = f"Some characters cannot be shown in this PDF and appear as {MISSING}; the HTML export shows them."
# style: (bold, size, space before, indent)
STYLES = {
    "title": ("B", 16, 0, 0),
    "h2": ("B", 13, 5, 0),
    "h3": ("B", 11, 3, 0),
    "p": ("", 10, 1, 0),
    "small": ("", 8.5, 1, 0),
    "quote": ("", 10, 1, 6),
    "bullet": ("", 9, 0, 4),
}


def _printable(text: str) -> str:
    text = text.expandtabs(4)
    return "".join(c if c in "\n\r" or ord(c) in COVERED else MISSING for c in text)


def render(blocks: list[tuple[str, str]]) -> bytes:
    pdf = FPDF(format="A4")
    pdf.add_font("DejaVu", "", FONTS / "DejaVuSans.ttf")
    pdf.add_font("DejaVu", "B", FONTS / "DejaVuSans-Bold.ttf")
    pdf.set_title(blocks[0][1])
    pdf.alias_nb_pages(None)  # "{nb}" in a quote is the person's text, not a page count
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_page()
    shown = [(style, _printable(text)) for style, text in blocks]
    if any(MISSING in text for _, text in shown):
        shown.insert(1, ("small", NOTICE))
    for style, text in shown:
        bold, size, space, indent = STYLES[style]
        pdf.set_font("DejaVu", bold, size)
        pdf.ln(space)
        pdf.set_x(pdf.l_margin + indent)
        text = f"• {text}" if style == "bullet" else text
        pdf.multi_cell(0, size * 0.5, text, align="L", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
