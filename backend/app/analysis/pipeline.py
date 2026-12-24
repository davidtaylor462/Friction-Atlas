"""From analyzed records to friction patterns. No database here, so the evaluation shares it."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import numpy as np

from app.agents.client import AgentError
from app.agents.discovery import attach, judge, merge
from app.analysis import cluster, scoring
from app.analysis.dedup import find_duplicates

MIN_INDEPENDENT = 5
ATTACH_BATCH = 120


@dataclass
class Analyzed:
    id: str
    text: str
    summary: str
    submitter_key: str | None
    service: str | None
    source_id: str
    severity: int
    journey_stage: str
    occurred_on: date | None
    vector: np.ndarray
    is_friction: bool


@dataclass
class Member:
    record_id: str
    similarity: float
    kind: str  # "member" or "duplicate"


@dataclass
class Pattern:
    title: str
    description: str
    category: str
    status: str
    frequency: int
    independent_submitters: int
    unknown_independence: int
    severity: float
    scores: dict
    priority: float
    high_priority: bool
    evidence_strength: str
    confidence: str
    confidence_reasons: list[str]
    services: list[str]
    journey_stages: list[str]
    members: list[Member]


def discover(
    claude,
    records: list[Analyzed],
    settings: dict,
    progress: Callable[[int, int], None] | None = None,
    warnings: list[str] | None = None,
) -> list[Pattern]:
    """`warnings` collects whatever had to be left out, so it can be shown with the result."""
    warnings = [] if warnings is None else warnings
    duplicates = find_duplicates(records)
    unique = [r for r in records if r.is_friction and r.id not in duplicates]
    if len(unique) < 2:
        return []
    batches = cluster.candidates(np.array([r.vector for r in unique]))
    batches = [[unique[i] for i in indexes] for indexes in batches if len(indexes) > 1]
    groups = _judge_all(claude, batches, progress, warnings)
    groups = _merge(claude, groups, warnings)
    # With one batch, the judge saw every group and record together.
    if len(batches) > 1 and groups:
        groups = _attach(claude, groups, unique, warnings)

    by_id = {r.id: r for r in records}
    patterns = [_pattern(g, by_id, duplicates, settings) for g in groups]
    return sorted(patterns, key=lambda p: (p.status != "recurring", -p.priority))


def _judge_all(claude, batches, progress, warnings) -> list:
    queue = list(batches)
    groups, unread, answered, done = [], 0, 0, 0
    refusal = None
    while queue:
        batch = queue.pop(0)
        try:
            groups += judge(claude, batch)
            answered += 1
        except AgentError as exc:
            if not exc.splittable:
                raise
            refusal = exc
            # Halving isolates the record at fault. Very small pieces cannot hold a pattern.
            if len(batch) >= 4:
                middle = len(batch) // 2
                queue[:0] = [batch[:middle], batch[middle:]]
                continue
            unread += len(batch)
        done += 1
        if progress:
            progress(done, done + len(queue))
    if refusal and not answered:
        raise refusal
    if unread:
        warnings.append(
            f"{unread} experiences could not be grouped, so some patterns may be missing them."
        )
    return groups


def _merge(claude, groups, warnings) -> list:
    try:
        together = merge(claude, groups)
    except AgentError as exc:
        if not exc.splittable:
            raise
        warnings.append("Similar groups could not be combined, so a problem may appear twice.")
        return groups
    absorbed = {i for indexes in together for i in indexes[1:]}
    for indexes in together:
        first = groups[indexes[0]]
        ids = [m for i in indexes for m in groups[i].member_ids]
        groups[indexes[0]] = first.model_copy(update={"member_ids": ids})
    return [g for i, g in enumerate(groups) if i not in absorbed]


def _attach(claude, groups, unique, warnings) -> list:
    grouped = {m for g in groups for m in g.member_ids}
    loose = [r for r in unique if r.id not in grouped]
    for start in range(0, len(loose), ATTACH_BATCH):
        try:
            matches = attach(claude, groups, loose[start : start + ATTACH_BATCH])
        except AgentError as exc:
            if not exc.splittable:
                raise
            warnings.append("Some single reports could not be matched to patterns.")
            continue
        for record_id, index in matches.items():
            members = [*groups[index].member_ids, record_id]
            groups[index] = groups[index].model_copy(update={"member_ids": members})
    return groups


def _pattern(group, by_id, duplicates, settings) -> Pattern:
    minimum = int(settings.get("min_independent", MIN_INDEPENDENT))
    weights = {**scoring.DEFAULT_WEIGHTS, **settings.get("weights", {})}
    members = [by_id[i] for i in group.member_ids]
    copies = [by_id[d] for d, original in duplicates.items() if original in group.member_ids]
    independent = len({m.submitter_key for m in members if m.submitter_key})
    unknown = sum(1 for m in members if not m.submitter_key)
    if independent >= minimum:
        status = "recurring"
    elif unknown and independent + unknown >= minimum:
        status = "independence_unknown"
    else:
        status = "emerging"
    strength, confidence, reasons = scoring.evidence(
        independent,
        unknown,
        len(copies),
        len({m.source_id for m in members}),
        group.coherence,
        minimum,
    )
    scores = scoring.score(members, group.actionability)
    total = scoring.priority(scores, weights)

    centre = np.mean([m.vector for m in members], axis=0)
    centre /= np.linalg.norm(centre) or 1
    return Pattern(
        title=group.title,
        description=group.description,
        category=group.category,
        status=status,
        frequency=len(members),
        independent_submitters=independent,
        unknown_independence=unknown,
        severity=round(sum(m.severity for m in members) / len(members), 2),
        scores=scores,
        priority=total,
        high_priority=total >= scoring.HIGH_PRIORITY and strength != "low",
        evidence_strength=strength,
        confidence=confidence,
        confidence_reasons=reasons,
        services=sorted({m.service for m in members if m.service}),
        journey_stages=sorted({m.journey_stage for m in members}),
        members=[
            Member(m.id, round(float(m.vector @ centre), 3), kind)
            for kind, group_members in (("member", members), ("duplicate", copies))
            for m in group_members
        ],
    )
