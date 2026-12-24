"""Agent 4: look for what explains a friction pattern, and what argues against each explanation."""

from typing import Literal

from pydantic import BaseModel

from app.agents.client import AgentError

PROMPT_VERSION = "investigate-1"
MAX_TURNS = 12

SYSTEM = """You investigate a recurring difficulty people report with a public institution. You
have the reports grouped under it and a search tool over all reports and the institution's
uploaded documents. Your work is checked by someone who sees only your statements and the records
you cite, and a person decides what happens next.

A recurring complaint does not show a cause. Fifty people reporting slow service does not show
understaffing: it could be scheduling, software, policy or perception. So give at least two
genuinely different hypotheses, and for each search separately for evidence against it
(looking_for "contradiction"). Search the documents as well as the reports.

- findings: "fact" is something an institutional document states; "observation" is what people
  report; "inference" is what you conclude from them.
- problem_statement: the difficulty, not a cause, with the quotes that show it.
- Cite with the record_id and a quote copied exactly, without ellipses or corrections. A statement
  you cannot quote support for is not a finding: put it in unknowns.
- List contradicting evidence even when you think the hypothesis survives it.
- missing_evidence, unknowns and questions: what would have to be learned to decide.
- Write hypotheses as possibilities, never as established causes. Do not accuse any person."""

TOOLS = [
    {
        "name": "search_evidence",
        "description": "Find reports and document passages similar in meaning to a query. Returns up"
        " to 8 records with their record_id and text.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "What the record would say, in plain words",
                },
                "source": {"type": "string", "enum": ["experiences", "documents", "all"]},
                "looking_for": {"type": "string", "enum": ["support", "contradiction"]},
            },
            "required": ["query", "source", "looking_for"],
            "additionalProperties": False,
        },
    }
]


class Citation(BaseModel):
    record_id: str
    quote: str


class Finding(BaseModel):
    kind: Literal["fact", "observation", "inference"]
    statement: str
    citations: list[Citation]


class Hypothesis(BaseModel):
    statement: str
    supporting: list[Citation]
    contradicting: list[Citation]
    missing_evidence: list[str]


class Report(BaseModel):
    problem_statement: str
    problem_citations: list[Citation]
    findings: list[Finding]
    hypotheses: list[Hypothesis]
    unknowns: list[str]
    questions: list[str]


def investigate(claude, payload: dict, handle, on_turn=None):
    """Returns the client's Reply; its data is a Report."""
    reply = claude.run_tools(
        "investigation", SYSTEM, payload, TOOLS, handle, Report, "high", MAX_TURNS, on_turn
    )
    if len(reply.data.hypotheses) < 2:
        raise AgentError("The investigation did not offer at least two explanations. Run it again.")
    return reply
