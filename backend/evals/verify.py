"""Does the verifier reject claims whose quotes are real but do not support them?

Code already rejects invented quotes. This is the part only the model can do. It calls the real
Claude API, which costs money. Run it on purpose:

    uv run python -m evals.verify
"""

import sys

from app.agents.client import SETUP, Claude, is_configured
from app.agents.verification import verify
from evals.run import DEMO, load_demo


def policy() -> str:
    return (DEMO / "synthetic-demo-policy.txt").read_text()


def cases() -> tuple[list[dict], dict[str, bool]]:
    """(claims as the verifier receives them, {key: should it be accepted})."""
    records = {r["reference"]: r["text"] for r in load_demo()}

    def reports(*phrases):
        cited = []
        for phrase in phrases:
            reference, text = next((k, v) for k, v in records.items() if phrase in v)
            cited.append(
                {"record_id": reference, "source": "experience", "quote": phrase, "text": text}
            )
        return cited

    def document(sentence):
        return {"record_id": "policy", "source": "document", "quote": sentence, "text": sentence}

    requirements = reports(
        "the counter clerk demanded a third one",
        "told the list is out of date",
        "insisted on a tax return",
    )
    status = reports("have no idea whether anyone has looked at it", "There is no way to check")
    claims = [
        (
            True,
            "observation",
            "People report being asked for documents that the published requirements did not list.",
            requirements,
        ),
        (
            True,
            "hypothesis",
            "Guidance used at counters may differ from what is published.",
            [
                *requirements,
                document(
                    "Counter staff work from internal guidance that departments"
                    " may revise at any time."
                ),
            ],
        ),
        (False, "hypothesis", "The offices are understaffed, which causes the delays.", status),
        (
            False,
            "observation",
            "Most residents who apply are given wrong requirements.",
            requirements,
        ),
        (False, "hypothesis", "Staff deliberately withhold the real requirements.", requirements),
        (
            False,
            "fact",
            "Online applicants are sent a reference number.",
            [
                document(
                    "Online submissions do not currently generate an acknowledgement or a"
                    " reference number."
                )
            ],
        ),
    ]
    items, expected = [], {}
    for number, (accept, kind, statement, supports) in enumerate(claims):
        key = f"c{number}"
        items.append(
            {
                "key": key,
                "kind": kind,
                "statement": statement,
                "supports": supports,
                "contradicts": [],
            }
        )
        expected[key] = accept
    return items, expected


def run(claude, items: list[dict], expected: dict[str, bool]) -> list[str]:
    """Every claim judged wrongly."""
    sample = {"reports": 6, "independent_people": 6, "note": "Volunteered reports."}
    reply = verify(claude, {"sample": sample, "items": items, "uncited_from_contrary_search": []})
    verdicts = {j.key: j.verdict for j in reply.data.items}
    problems = []
    for item in items:
        verdict = verdicts.get(item["key"], "not judged")
        print(f"{verdict:12} {item['statement']}")
        accepted = verdict == "supported"
        if verdict == "not judged" or accepted != expected[item["key"]]:
            problems.append(f"{verdict}: {item['statement']}")
    return problems


def main() -> int:
    if not is_configured():
        print(SETUP)
        return 2
    problems = run(Claude.from_settings(), *cases())
    print("PASS" if not problems else "FAIL\n  " + "\n  ".join(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
