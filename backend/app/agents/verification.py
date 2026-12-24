"""Agent 5: judge an investigation without having seen how it was reasoned."""

from typing import Literal

from pydantic import BaseModel

PROMPT_VERSION = "verify-1"

SYSTEM = """You check another analyst's claims about why people struggle with a public service.
You see each claim, the records cited for and against it, records that turned up in a search for
contrary evidence but were not cited, and the size of the sample. Judge each claim only from that
text, not from what you find plausible.

- supported: the cited records show what is claimed.
- overstated: they point that way, but the claim says more (a cause where only a pattern is shown,
  "all" where some, certainty where possibility).
- unsupported: they do not show it, even if it may be true.
The claim with key "p" is the problem statement. contradicts_unchecked lists contrary quotes that
did not match their record exactly: read the record's text and weigh it.
For a hypothesis, "supported" means the records make it a reasonable possibility to look into, not
that it is proven.
Then say whether contrary evidence was passed over, whether genuinely different explanations were
considered, what the sample can and cannot show, and decide: accept, revise, or reject when the
central explanations do not stand."""


class Judgment(BaseModel):
    key: str
    verdict: Literal["supported", "overstated", "unsupported"]
    note: str


class Review(BaseModel):
    items: list[Judgment]
    contradictions_ignored: bool
    contradiction_note: str
    alternatives_considered: bool
    sample_note: str
    decision: Literal["accept", "revise", "reject"]


def verify(claude, payload: dict):
    return claude.parse("verification", SYSTEM, payload, Review, "high")
