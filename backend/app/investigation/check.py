"""What code, not the model, decides about an investigation."""

import re
import unicodedata

from app.agents.investigation import Report
from app.agents.verification import Review
from app.investigation.evidence import Library

MIN_QUOTE = 10
DELETED = "The source was deleted."  # set by a database trigger
_MARKS = str.maketrans(
    {"‘": "'", "’": "'", "“": '"', "”": '"', "\u00ad": None} | dict.fromkeys("‐‑‒–—―−", "-")
)
_BROKEN_WORD = re.compile(r"(\w)-[ \t]*\n\s*(\w)")
_HARSHNESS = {"unsupported": 0, "overstated": 1, "supported": 2}


def _plain(text: str) -> str:
    """The same words however a file stored them: ligatures, accents, dashes, soft hyphens."""
    return unicodedata.normalize("NFKC", text).translate(_MARKS)


def _normal(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _readings(text: str) -> list[str]:
    """A word broken at a line end may or may not have had its own hyphen."""
    plain = _plain(text)
    return [
        _normal(t)
        for t in (plain, _BROKEN_WORD.sub(r"\1\2", plain), _BROKEN_WORD.sub(r"\1-\2", plain))
    ]


def _problem(citation, library: Library) -> str:
    record = library.records.get(citation.record_id)
    if record is None or citation.record_id not in library.shown:
        return "No record with this ID was shown to the investigator."
    quote = _normal(_plain(citation.quote)).strip("\"' ").rstrip(".,;:")
    readings = _readings(record.text)
    if len(quote) < MIN_QUOTE and quote != readings[0].rstrip(".,;:"):
        return "The quote is too short to show anything."
    if not any(quote in reading for reading in readings):
        return "The quote was not found in the record."
    return ""


def _items(report: Report):
    """(key, kind, statement, supporting, contradicting) for everything that can be judged."""
    yield "p", "problem", report.problem_statement, report.problem_citations, []
    for number, f in enumerate(report.findings):
        yield f"f{number}", f.kind, f.statement, f.citations, []
    for number, h in enumerate(report.hypotheses):
        yield f"h{number}", "hypothesis", h.statement, h.supporting, h.contradicting


def prepare(report: Report, library: Library) -> tuple[list[dict], list[dict]]:
    """(claims with their checked evidence, for the verifier; every citation with its check)."""
    items, citations = [], []
    for key, kind, statement, supporting, contradicting in _items(report):
        item = {"key": key, "kind": kind, "statement": statement}
        for stance, cited in (("supports", supporting), ("contradicts", contradicting)):
            checked = []
            for citation in cited:
                problem = _problem(citation, library)
                citations.append(
                    {
                        "item_key": key,
                        "stance": stance,
                        "record_id": citation.record_id,
                        "quote": citation.quote,
                        "valid": not problem,
                        "problem": problem,
                    }
                )
                if not problem:
                    record = library.records[citation.record_id]
                    checked.append(
                        {
                            "record_id": record.id,
                            "source": record.kind,
                            "quote": citation.quote,
                            "text": record.text,
                        }
                    )
            item[stance] = checked
        # A miscopied contrary quote must not simply vanish.
        item["contradicts_unchecked"] = [
            {
                "record_id": c.record_id,
                "attempted_quote": c.quote,
                "text": library.records[c.record_id].text,
            }
            for c in contradicting
            if _problem(c, library) and c.record_id in library.shown
        ]
        items.append(item)
    return items, citations


def assess(
    report: Report, review: Review, library: Library, sample: dict, searched_contrary: bool = True
):
    """(report for display, citations, "needs_review" or "rejected")."""
    items, citations = prepare(report, library)
    judged = {}
    for j in review.items:
        if j.key not in judged or _HARSHNESS[j.verdict] < _HARSHNESS[judged[j.key].verdict]:
            judged[j.key] = j
    problem, findings, hypotheses = None, [], []
    for item in items:
        key, kind = item["key"], item["kind"]
        support, contra = item["supports"], item["contradicts"]
        judgment = judged.get(key)
        if not support:
            verdict, note = "unsupported", "No quoted evidence for this checks out."
        elif judgment:
            verdict, note = judgment.verdict, judgment.note
        else:
            verdict, note = "not_checked", "The verification did not judge this."
        entry = {"key": key, "statement": item["statement"], "verdict": verdict, "note": note}
        if kind == "problem":
            problem = entry
        elif kind != "hypothesis":
            if kind == "fact" and verdict != "supported":
                kind = "inference"
            # What people say is an observation, however firmly it is put.
            elif kind == "fact" and not any(s["source"] == "document" for s in support):
                kind = "observation"
            findings.append({**entry, "kind": kind})
        else:
            original = report.hypotheses[int(key[1:])]
            unchecked = sum(
                c["item_key"] == key and c["stance"] == "contradicts" and not c["valid"]
                for c in citations
            )
            level, reasons = _confidence(verdict, support, contra, library)
            level, reasons = _limit(level, reasons, review, searched_contrary, unchecked)
            hypotheses.append(
                {
                    **entry,
                    "confidence": level,
                    "confidence_reasons": reasons,
                    "missing_evidence": original.missing_evidence,
                }
            )
    standing = any(h["verdict"] in ("supported", "overstated") for h in hypotheses)
    outcome = "rejected" if review.decision == "reject" or not standing else "needs_review"
    result = {
        "problem": problem,
        "findings": findings,
        "hypotheses": hypotheses,
        "unknowns": report.unknowns,
        "questions": report.questions,
        "verification": review.model_dump(exclude={"items"}),
        "sample": sample,
    }
    return result, citations, outcome


def _limit(level, reasons, review: Review, searched_contrary: bool, unchecked: int):
    """Doubts about the investigation as a whole lower what any one explanation can claim."""
    levels = ["low", "moderate", "high"]
    limits = [
        (review.decision == "reject", "low", "The verification rejected the investigation."),
        (review.contradictions_ignored, "low", "The verification found contrary evidence ignored."),
        (review.decision == "revise", "moderate", "The verification asked for revision."),
        (
            not review.alternatives_considered,
            "moderate",
            "The verification found other explanations not properly considered.",
        ),
        (not searched_contrary, "moderate", "No search for contrary evidence was made."),
        (
            unchecked,
            "moderate",
            f"{unchecked} contradicting quote(s) could not be checked and may still count.",
        ),
    ]
    for applies, cap, reason in limits:
        if applies:
            level = levels[min(levels.index(level), levels.index(cap))]
            reasons = [*reasons, reason]
    return level, reasons


def withdraw(report: dict, citations: list[dict]) -> dict:
    """The report as it can still be shown after some of its sources were deleted."""
    lost = {c["item_key"] for c in citations if c["problem"] == DELETED}
    supported = {c["item_key"] for c in citations if c["valid"] and c["stance"] == "supports"}

    def revised(entry: dict) -> dict:
        if entry["key"] not in lost:
            return entry
        if entry["key"] not in supported:
            entry = {**entry, "verdict": "unsupported", "note": "Its evidence has been deleted."}
        if entry.get("kind") == "fact":
            entry = {**entry, "kind": "inference"}
        if "confidence" in entry:
            reason = "Some of its evidence has been deleted."
            entry = {**entry, "confidence": "low", "confidence_reasons": [reason]}
        return entry

    return {
        **report,
        "problem": revised(report["problem"]),
        "findings": [revised(f) for f in report["findings"]],
        "hypotheses": [revised(h) for h in report["hypotheses"]],
    }


def _confidence(verdict, support, contra, library) -> tuple[str, list[str]]:
    people = {
        library.records[s["record_id"]].submitter_key
        for s in support
        if s["source"] == "experience"
    } - {None}
    documents = sum(s["source"] == "document" for s in support)
    support_line = (
        f"Quoted support from {len(people)} different identified people and {documents}"
        " document passage(s)."
    )
    reasons = [support_line, f"{len(contra)} quoted piece(s) of contradicting evidence."]
    if verdict != "supported":
        reasons.append(f"The verification found it {verdict.replace('_', ' ')}.")
        return "low", reasons
    if len(people) >= 5 and documents and not contra:
        return "high", reasons
    if len(people) >= 2 or documents:
        return "moderate", reasons
    return "low", reasons
