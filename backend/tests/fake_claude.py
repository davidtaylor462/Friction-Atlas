"""A stand-in for the Claude client. Tests only: the application never uses it."""

from app.agents.client import AgentError, Reply
from app.agents.discovery import Attached, Judged
from app.agents.extraction import Batch
from app.agents.investigation import Report
from app.agents.opportunity import Proposals
from app.agents.verification import Review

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
    """Extracts by echoing the text; groups by topic word. `edit` can corrupt a reply.

    Investigating, it proposes one cause it can quote and one it cannot ("understaffed").
    """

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
        elif schema is Review:
            data = {
                "items": [
                    {"key": i["key"], "verdict": "supported", "note": "Stand-in judgment."}
                    for i in payload["items"]
                ],
                "contradictions_ignored": False,
                "contradiction_note": "",
                "alternatives_considered": True,
                "sample_note": "Stand-in.",
                "decision": "accept",
            }
        elif schema is Proposals:
            proposal = {
                "title": "One shared list of requirements",
                "action": "Publish one list and date every change.",
                "expected_benefit": "Fewer repeat visits.",
                "responsible": "Permit office",
                "resources": "Staff time",
                "risks": "The list can go out of date.",
                "measurement": "Reports of wrong requirements per month.",
                "impact": "high",
                "complexity": "low",
                "cost": "low",
                "time": "moderate",
            }
            data = {
                "opportunities": [
                    {**proposal, "based_on": ["h0"]},
                    {**proposal, "title": "Hire more staff", "based_on": ["h1"]},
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

    def run_tools(
        self, agent, system, payload, tools, handle, schema, effort, max_turns, on_turn=None
    ):
        self.calls.append((agent, payload))
        if self.fail == agent:
            raise AgentError("The model declined the request.")
        for purpose in ("support", "contradiction"):
            if on_turn:
                on_turn()
            handle(
                "search_evidence",
                {"query": "requirements", "source": "all", "looking_for": purpose},
            )
        first = payload["records"][0]
        quoted = [{"record_id": first["record_id"], "quote": first["text"]}]
        invented = [{"record_id": first["record_id"], "quote": "there are not enough staff"}]
        data = {
            "problem_statement": "Stand-in problem statement.",
            "problem_citations": quoted,
            "findings": [
                {"kind": "observation", "statement": "People report this.", "citations": quoted}
            ],
            "hypotheses": [
                {
                    "statement": "Guidance differs between places",
                    "supporting": quoted,
                    "contradicting": [],
                    "missing_evidence": ["Dates of guidance changes"],
                },
                {
                    "statement": "The offices are understaffed",
                    "supporting": invented,
                    "contradicting": [],
                    "missing_evidence": [],
                },
            ],
            "unknowns": ["How many were affected"],
            "questions": ["Who updates the guidance?"],
        }
        if self.edit:
            data = self.edit(agent, data)
        return Reply(Report.model_validate(data), "fake", 10, 5)
