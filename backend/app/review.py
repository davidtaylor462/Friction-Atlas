"""The rules of human review. No database here."""


def items(report: dict) -> list[dict]:
    """Every claim a reviewer decides on, problem statement first."""
    return [
        {**report["problem"], "kind": "problem"},
        *report["findings"],
        *[{**h, "kind": "hypothesis"} for h in report["hypotheses"]],
    ]


def supported(citations: list[dict]) -> set[str]:
    return {c["item_key"] for c in citations if c["valid"] and c["stance"] == "supports"}


def blocker(report, citations, latest: dict, outcome: str, note: str) -> str | None:
    """Why the investigation cannot be approved yet, or None."""
    keys = [item["key"] for item in items(report)]
    if any(key not in latest for key in keys):
        return "undecided_items"
    if latest["p"]["decision"] == "reject":
        return "problem_required"
    backed = supported(citations)
    if any(latest[key]["decision"] != "reject" and key not in backed for key in keys):
        return "no_evidence"
    if outcome == "rejected" and not note:
        return "note_required"
    return None


def snapshot(investigation: dict, latest: dict, note: str) -> dict:
    """What a report says. Quotes are not copied: they are read from the evidence at export."""
    report = investigation["report"]
    kept, removed = [], 0
    for item in items(report):
        decision = latest[item["key"]]
        if decision["decision"] == "reject":
            removed += 1
            continue
        entry = {
            "key": item["key"],
            "kind": item["kind"],
            "statement": item["statement"],
            "note": decision["note"],
            "missing_evidence": item.get("missing_evidence", []),
        }
        if decision["decision"] == "edit":
            # The verdict was on the AI's wording, printed beside this one; the score is dropped.
            entry |= {
                "statement": decision["statement"],
                "ai_statement": item["statement"],
                "verdict": item["verdict"],
                "ai_note": item["note"],
            }
            # A person's wording is not an observation or a fact, whatever the AI's was.
            if entry["kind"] in ("fact", "observation", "inference"):
                entry["kind"] = "statement"
        else:
            entry |= {
                "verdict": item["verdict"],
                "ai_note": item["note"],
                "confidence": item.get("confidence"),
                "confidence_reasons": item.get("confidence_reasons", []),
            }
        kept.append(entry)
    return {
        "items": kept,
        "removed": removed,
        "reviewer_note": note,
        "title": investigation["pattern_title"],
        "outcome": investigation["outcome"],
        "warnings": investigation["warnings"],
        "unknowns": report["unknowns"],
        "questions": report["questions"],
        "verification": report["verification"],
        "sample": report["sample"],
    }
