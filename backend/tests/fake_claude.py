"""A stand-in for the Claude client. Tests only: the application never uses it."""

from app.agents.client import AgentError, Reply
from app.agents.discovery import Attached, Judged
from app.agents.extraction import Batch

# Words that mark which planted problem a test sentence belongs to.
TOPICS = ("requirements", "status", "hours")


def topic(text: str) -> str:
    return next((t for t in TOPICS if t in text.lower()), "other")


def extraction(identifier: str, text: str) -> dict:
    return {
        "record_id": identifier,
        "experience_summary": text,
        "friction_category": "other",
        "affected_service": "Permits",
        "friction_type": topic(text),
        "severity": 3,
        "journey_stage": "apply",
        "observed_facts": [text],
        "possible_consequences": [],
        "sensitive_information_detected": False,
        "is_friction": "thank" not in text.lower(),
    }


class FakeClaude:
    """Extracts by echoing the text; groups by topic word. `edit` can corrupt a reply."""

    def __init__(self, edit=None, fail=None):
        self.calls, self.edit, self.fail = [], edit, fail

    def parse(self, agent, system, payload, schema, effort):
        self.calls.append((agent, payload))
        if self.fail == agent:
            raise AgentError("The model declined the request.")
        if schema is Batch:
            data = {"records": [extraction(r["record_id"], r["text"]) for r in payload["records"]]}
        elif schema is Judged:
            groups: dict[str, list[str]] = {}
            for record in payload["records"]:
                groups.setdefault(topic(record["summary"]), []).append(record["record_id"])
            data = {
                "groups": [
                    {
                        "title": f"Problem: {name}",
                        "description": name,
                        "category": "other",
                        "member_ids": ids,
                        "coherence": "high",
                        "actionability": 4,
                    }
                    for name, ids in groups.items()
                    if name != "other"
                ]
            }
        elif schema is Attached:
            titles = {g["title"]: g["index"] for g in payload["groups"]}
            data = {
                "matches": [
                    {
                        "record_id": r["record_id"],
                        "group": titles[f"Problem: {topic(r['summary'])}"],
                    }
                    for r in payload["records"]
                    if f"Problem: {topic(r['summary'])}" in titles
                ]
            }
        else:
            by_title: dict[str, list[int]] = {}
            for group in payload["groups"]:
                by_title.setdefault(group["title"], []).append(group["index"])
            data = {"same_problem": [ids for ids in by_title.values() if len(ids) > 1]}
        if self.edit:
            data = self.edit(agent, data)
        return Reply(schema.model_validate(data), "fake", 10, 5)
