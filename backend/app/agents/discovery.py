"""Agent 2: decide which similar records really describe the same problem."""

from typing import Literal

from pydantic import BaseModel

PROMPT_VERSION = "discover-1"

SYSTEM = """You review records that a similarity search placed together. Split them into groups
that each describe one recurring obstacle. A group is the same obstacle only if one change by the
institution could plausibly address all of its members. Shared words or the same service are not
enough, and the same obstacle may appear in different services.

- Leave out records that do not belong to any group, and groups that only one record supports.
- Contradictory reports about a thing are not one problem unless they share a difficulty.
- title and description state the observed difficulty. Do not claim a cause.
- coherence: how clearly the members share one obstacle.
- actionability: 1 to 5, how realistically an institution could change it.
Use only the record_id values given, each in at most one group."""

MERGE_SYSTEM = """You are given problem groups found separately. List the sets of groups that
describe the same underlying obstacle, so one change by the institution would address them. Be
strict: related topics are not the same obstacle. Return an empty list if none match."""


class Group(BaseModel):
    title: str
    description: str
    category: str
    member_ids: list[str]
    coherence: Literal["low", "moderate", "high"]
    actionability: Literal[1, 2, 3, 4, 5]


class Judged(BaseModel):
    groups: list[Group]


class Merged(BaseModel):
    same_problem: list[list[int]]


def judge(claude, records) -> list[Group]:
    payload = {
        "records": [
            {"record_id": r.id, "service": r.service, "summary": r.summary} for r in records
        ]
    }
    reply = claude.parse("discovery", SYSTEM, payload, Judged, "medium")
    free = [r.id for r in records]
    groups = []
    for group in reply.data.groups:
        members = [i for i in dict.fromkeys(group.member_ids) if i in free]
        free = [i for i in free if i not in members]
        if len(members) > 1:
            groups.append(group.model_copy(update={"member_ids": members}))
    return groups


def merge(claude, groups: list[Group]) -> list[list[int]]:
    """Disjoint sets of group positions that are one problem."""
    if len(groups) < 2:
        return []
    payload = {
        "groups": [
            {"index": i, "title": g.title, "description": g.description}
            for i, g in enumerate(groups)
        ]
    }
    reply = claude.parse("merge", MERGE_SYSTEM, payload, Merged, "medium")
    used: set[int] = set()
    result = []
    for indexes in reply.data.same_problem:
        fresh = [i for i in dict.fromkeys(indexes) if 0 <= i < len(groups) and i not in used]
        if len(fresh) > 1:
            used.update(fresh)
            result.append(sorted(fresh))
    return result


ATTACH_SYSTEM = """You are given problem groups and records that are not in any of them. For each
record that clearly describes the same obstacle as a group, give the group's index. One change by
the institution must plausibly address both. Most records may match nothing: leave those out."""


class Match(BaseModel):
    record_id: str
    group: int


class Attached(BaseModel):
    matches: list[Match]


def attach(claude, groups: list[Group], records) -> dict[str, int]:
    """For records read in a different batch from their group. {record id: group position}."""
    payload = {
        "groups": [
            {"index": i, "title": g.title, "description": g.description}
            for i, g in enumerate(groups)
        ],
        "records": [{"record_id": r.id, "summary": r.summary} for r in records],
    }
    reply = claude.parse("attach", ATTACH_SYSTEM, payload, Attached, "medium")
    wanted = {r.id for r in records}
    return {
        m.record_id: m.group
        for m in reply.data.matches
        if m.record_id in wanted and 0 <= m.group < len(groups)
    }
