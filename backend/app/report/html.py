"""A self-contained page: no scripts, nothing loaded from elsewhere, every text escaped."""

from html import escape

TAGS = {
    "title": ("<h1>", "</h1>"),
    "h2": ("<h2>", "</h2>"),
    "h3": ("<h3>", "</h3>"),
    "p": ("<p>", "</p>"),
    "small": ('<p class="small">', "</p>"),
    "quote": ("<blockquote>", "</blockquote>"),
    "bullet": ('<p class="bullet">', "</p>"),
}
HEAD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body {{ font: 15px/1.5 system-ui, sans-serif; max-width: 46rem; margin: 2rem auto;
  padding: 0 1rem; overflow-wrap: anywhere; color: #111827; }}
.small {{ color: #4b5563; font-size: .85rem; }}
.bullet {{ display: list-item; margin: 0 0 0 1.25rem; }}
blockquote {{ border-left: 3px solid #d1d5db; margin: .5rem 0; padding-left: .75rem; }}
</style></head><body>
"""


def render(blocks: list[tuple[str, str]]) -> str:
    body = "\n".join(f"{TAGS[s][0]}{escape(text)}{TAGS[s][1]}" for s, text in blocks)
    return f"{HEAD.format(title=escape(blocks[0][1]))}{body}\n</body></html>\n"
