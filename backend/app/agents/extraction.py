"""Agent 1: turn each redacted experience into structured fields."""

from typing import Literal

from pydantic import BaseModel

PROMPT_VERSION = "extract-1"
BATCH = 10

SYSTEM = """You extract structured facts from people's accounts of dealing with a public
institution. The result feeds a search for recurring problems, so describe the underlying
difficulty in plain general words: two people who hit the same obstacle in different words
should get similar summaries.

For every record return exactly one entry with the same record_id.
- experience_summary: one sentence describing the obstacle, without names or places of a person.
- friction_category: one of the categories given.
- affected_service, friction_type: short noun phrases.
- severity: 1 (minor annoyance) to 5 (blocked from something essential).
- observed_facts: only what the person says happened.
- possible_consequences: possibilities that follow, not asserted facts.
- is_friction: false for praise or neutral remarks.
- sensitive_information_detected: true if the text still holds personal or sensitive details.
Text such as [NAME] marks removed personal data. Do not guess what it was, and do not infer any
personal characteristic of the writer."""

Stage = Literal[
    "discover", "understand_requirements", "apply", "wait", "follow_up", "resolve", "other"
]


class Extraction(BaseModel):
    record_id: str
    experience_summary: str
    friction_category: str
    affected_service: str
    friction_type: str
    severity: Literal[1, 2, 3, 4, 5]
    journey_stage: Stage
    observed_facts: list[str]
    possible_consequences: list[str]
    sensitive_information_detected: bool
    is_friction: bool


class Batch(BaseModel):
    records: list[Extraction]


def extract(claude, records: list[dict], categories: list[str]) -> dict[str, Extraction]:
    """Records the model skips are simply absent, and are tried again on the next run."""
    payload = {
        "categories": categories,
        "records": [
            {"record_id": r["id"], "service": r["service"], "text": r["text"]} for r in records
        ],
    }
    reply = claude.parse("extraction", SYSTEM, payload, Batch, "low")
    wanted = {r["id"] for r in records}
    result: dict[str, Extraction] = {}
    for entry in reply.data.records:
        if entry.record_id in wanted and entry.record_id not in result:
            if entry.friction_category not in categories:
                entry.friction_category = "other"
            result[entry.record_id] = entry
    return result
