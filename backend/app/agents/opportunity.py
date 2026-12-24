"""Proposes interventions for findings a person has approved."""

from typing import Literal

from pydantic import BaseModel

PROMPT_VERSION = "opportunity-1"
SYSTEM = """You propose improvements an institution could try, for findings a person approved
about friction in its services.

- Give up to five proposals. Fewer good ones are better than many vague ones.
- based_on: the keys of the items a proposal answers. Every proposal needs at least one.
- A hypothesis is not a proven cause. For one, prefer a cheap, reversible step or a check that
  would test it, and say so in the action.
- responsible: the department or role, not a named person.
- measurement: what to count before and after. A change in that count would not by itself show
  that the proposal caused it.
- impact, complexity, cost and time are your estimates, not measurements.
- Propose nothing that targets, scores or profiles individuals."""

Level = Literal["low", "moderate", "high"]


class Proposal(BaseModel):
    title: str
    action: str
    expected_benefit: str
    responsible: str
    resources: str
    risks: str
    measurement: str
    impact: Level
    complexity: Level
    cost: Level
    time: Level
    based_on: list[str]


class Proposals(BaseModel):
    opportunities: list[Proposal]


def propose(claude, payload: dict):
    return claude.parse("opportunity", SYSTEM, payload, Proposals, "medium")
