"""Does the analysis find the planted problems in the SYNTHETIC demo data, and only those?

Calls the real Claude API, which costs money. Run it on purpose:

    uv run python -m evals.run
"""

import json
import sys
from collections import Counter
from pathlib import Path
from uuid import UUID

from app.agents import extraction
from app.agents.client import SETUP, Claude, is_configured
from app.analysis.embeddings import embed
from app.analysis.job import CATEGORIES
from app.analysis.pipeline import Analyzed, discover
from app.ingestion import parse
from app.records import redact_item

DEMO = Path(__file__).resolve().parents[2] / "demo"
# Share of a planted problem's reports that one pattern must hold, and share of it that must be them.
RECALL = PRECISION = 0.6


def load_demo() -> list[dict]:
    """The demo CSV exactly as an upload would store it. Its reference column is the record id."""
    data = (DEMO / "synthetic-demo-experiences.csv").read_bytes()
    organization = UUID(int=0)
    records = []
    for item in parse("demo.csv", data, "experiences", None).items:
        row = redact_item(organization, item, {})
        records.append({**row, "id": item.reference})
    return records


def check(patterns, key: dict) -> list[str]:
    """Every way the patterns differ from what was planted."""
    problems = []
    recurring = [p for p in patterns if p.status == "recurring"]
    held = [{m.record_id for m in p.members if m.kind == "member"} for p in recurring]
    for name, references in key["must_find"].items():
        planted = set(references)
        if not any(
            len(ids & planted) >= RECALL * len(planted)
            and len(ids & planted) >= PRECISION * len(ids)
            for ids in held
        ):
            problems.append(f"not found: {name}")
    wrong = {r: name for name, refs in key["must_not_be_recurring"].items() for r in refs}
    planted = {r for refs in key["must_find"].values() for r in refs}
    for pattern, ids in zip(recurring, held, strict=True):
        if len(ids - planted) > len(ids) / 2:
            kinds = Counter(wrong.get(i, "other") for i in ids - planted)
            problems.append(
                f"should not be recurring: {pattern.title} {sorted(ids)[:8]} {dict(kinds)}"
            )
    return problems


def analyze(claude, records: list[dict]):
    found: dict = {}
    for start in range(0, len(records), extraction.BATCH):
        batch = records[start : start + extraction.BATCH]
        found |= extraction.extract(claude, batch, CATEGORIES)
        print(f"extracted {len(found)}/{len(records)}", flush=True)
    vectors = embed([found[r["id"]].experience_summary for r in records if r["id"] in found])
    analyzed = [
        Analyzed(
            id=r["id"],
            text=r["text"],
            summary=found[r["id"]].experience_summary,
            submitter_key=r["submitter_key"],
            service=r["service"],
            source_id="demo",
            severity=found[r["id"]].severity,
            journey_stage=found[r["id"]].journey_stage,
            occurred_on=r["occurred_on"],
            vector=vector,
            is_friction=found[r["id"]].is_friction,
        )
        for r, vector in zip((r for r in records if r["id"] in found), vectors, strict=True)
    ]
    return discover(claude, analyzed, {})


class Counted:
    def __init__(self, claude):
        self.claude, self.input, self.output, self.models = claude, 0, 0, set()

    def parse(self, *args):
        reply = self.claude.parse(*args)
        self.input += reply.input_tokens
        self.output += reply.output_tokens
        self.models.add(reply.model)
        return reply


def main() -> int:
    if not is_configured():
        print(SETUP)
        return 2
    claude = Counted(Claude.from_settings())
    patterns = analyze(claude, load_demo())
    for p in patterns:
        print(f"[{p.status}] {p.title}: {p.frequency} reports, {p.independent_submitters} people")
    problems = check(patterns, json.loads((DEMO / "answer_key.json").read_text()))
    print(f"\nmodels {sorted(claude.models)}; tokens in {claude.input:,}, out {claude.output:,}")
    print("PASS" if not problems else "FAIL\n  " + "\n  ".join(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
