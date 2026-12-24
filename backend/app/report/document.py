"""One description of a report, as (style, text) blocks, so both formats say the same."""

VERDICTS = {
    "supported": "AI check: supported by the quotes",
    "overstated": "AI check: says more than the quotes show",
    "unsupported": "AI check: unsupported",
    "not_checked": "AI check: not done",
}
DISCLOSURE = (
    "Findings were drafted and checked by AI, then reviewed by a person. Possible causes are"
    " hypotheses; nothing here is a proven cause."
)


def build(meta: dict, citations: list[dict]) -> list[tuple[str, str]]:
    content = meta["content"]
    blocks = [
        ("title", f"Investigation report: {content['title']}"),
        ("p", f"{meta['organization']} · {meta['project']}"),
        (
            "p",
            (
                f"Approved by {meta['approved_by'] or 'a former member'} on"
                f" {meta['created_at']:%d %B %Y} (UTC) · version {meta['version']}"
            ),
        ),
        ("small", DISCLOSURE),
    ]
    if content["reviewer_note"]:
        blocks.append(("p", f"Reviewer's note: {content['reviewer_note']}"))
    if content["outcome"] == "rejected":
        blocks.append(("p", "The AI verification rejected this investigation; a person overruled."))
    if content["removed"]:
        noun = "item" if content["removed"] == 1 else "items"
        blocks.append(("p", f"{content['removed']} {noun} removed by the reviewer."))
    blocks += [("small", warning) for warning in content["warnings"]]

    by_kind = [
        ("Problem", [i for i in content["items"] if i["kind"] == "problem"]),
        ("Findings", [i for i in content["items"] if i["kind"] not in ("problem", "hypothesis")]),
        (
            "Possible causes (hypotheses)",
            [i for i in content["items"] if i["kind"] == "hypothesis"],
        ),
    ]
    for heading, entries in by_kind:
        blocks.append(("h2", heading))
        if not entries:
            blocks.append(("p", "None approved."))
        for entry in entries:
            blocks += _item(entry, citations)

    for heading, lines in (("Unknown", content["unknowns"]), ("Questions", content["questions"])):
        blocks.append(("h2", f"{heading} (written by AI)"))
        blocks += [("bullet", line) for line in lines] or [("p", "None listed.")]

    check, sample = content["verification"], content["sample"]
    passed_over = (
        "was passed over" if check["contradictions_ignored"] else "was not found to be passed over"
    )
    considered = "were" if check["alternatives_considered"] else "were not properly"
    blocks += [
        ("h2", "Verification and limits"),
        ("bullet", f"AI verification decision: {check['decision']}."),
        ("bullet", f"Contrary evidence {passed_over}. {check['contradiction_note']}".strip()),
        ("bullet", f"Different explanations {considered} considered."),
        ("bullet", check["sample_note"]),
        (
            "bullet",
            (
                f"{sample['reports']} reports in this pattern, from {sample['independent_people']}"
                f" identified people ({sample['without_id']} without an ID), of"
                f" {sample['reports_in_project']} in the project. {sample['note']}"
            ),
        ),
    ]
    return blocks


def _item(entry: dict, citations: list[dict]) -> list[tuple[str, str]]:
    names = {"problem": "", "statement": "Reviewer's statement: "}
    label = names.get(entry["kind"], f"{entry['kind'].capitalize()}: ")
    blocks = [("h3", f"{label}{entry['statement']}")]
    if "ai_statement" in entry:
        blocks.append(("small", "Reworded by a reviewer; not checked against the quotes by AI."))
        blocks.append(("small", f"AI's wording: {entry['ai_statement']}"))
        verdict = VERDICTS[entry["verdict"]].removeprefix("AI check: ")
        blocks.append(("small", f"Verdict on the AI's wording: {verdict}. {entry['ai_note']}"))
    else:
        confidence = f" · Confidence: {entry['confidence']}" if entry["confidence"] else ""
        blocks.append(("small", f"{VERDICTS[entry['verdict']]}{confidence}. {entry['ai_note']}"))
        blocks += [("bullet", reason) for reason in entry["confidence_reasons"]]
    if entry["note"]:
        blocks.append(("small", f"Reviewer: {entry['note']}"))

    mine = [c for c in citations if c["item_key"] == entry["key"]]
    stances = [("supports", "Supporting evidence")]
    if entry["kind"] == "hypothesis":
        stances.append(("contradicts", "Contradicting evidence"))
    for stance, heading in stances:
        blocks.append(("small", heading))
        found = [c for c in mine if c["stance"] == stance and c["valid"]]
        if not found:
            blocks.append(("p", "None cited."))
        for c in found:
            kind = "document" if c["source_kind"] == "document" else "report"
            source = f"{c['source_name']}, {c['location']} ({kind})"
            blocks.append(("quote", f"“{c['quote']}” — {source}"))
    unchecked = sum(c["stance"] == "contradicts" and not c["valid"] for c in mine)
    if unchecked:
        blocks.append(("p", f"{unchecked} contradicting quote(s) could not be checked."))
    if entry["missing_evidence"]:
        blocks.append(("small", "Missing evidence"))
        blocks += [("bullet", line) for line in entry["missing_evidence"]]
    return blocks
