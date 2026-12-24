"""Interpretable scores. Evidence strength is kept apart from how bad the problem is."""

DEFAULT_WEIGHTS = {
    "frequency": 0.2,
    "severity": 0.25,
    "reach": 0.2,
    "persistence": 0.15,
    "actionability": 0.2,
    "equity": 0.0,
}
HIGH_PRIORITY = 0.6


def score(members: list, actionability: int) -> dict[str, float | None]:
    """Each component is 0 to 1, or None when the data cannot support it."""
    months = {(m.occurred_on.year, m.occurred_on.month) for m in members if m.occurred_on}
    services = {m.service.strip().lower() for m in members if m.service}
    return {
        "frequency": round(min(len(members) / 20, 1), 3),
        "severity": round((sum(m.severity for m in members) / len(members) - 1) / 4, 3),
        "reach": round(min(len(services) / 4, 1), 3) if services else None,
        "persistence": round(min(len(months) / 6, 1), 3) if months else None,
        "actionability": round((actionability - 1) / 4, 3),
        # Needs group fields supplied by the organization; never inferred.
        "equity": None,
    }


def priority(scores: dict, weights: dict) -> float:
    assessed = {k: v for k, v in scores.items() if v is not None}
    total = sum(weights.get(k, 0) for k in assessed)
    return (
        round(sum(weights.get(k, 0) * v for k, v in assessed.items()) / total, 3) if total else 0.0
    )


def evidence(
    independent: int, unknown: int, duplicates: int, sources: int, coherence: str, minimum: int
) -> tuple[str, str, list[str]]:
    """(evidence strength, confidence that this is one recurring problem, reasons)."""
    if independent >= 2 * minimum and sources >= 2:
        strength = "high"
    elif independent >= minimum:
        strength = "moderate"
    else:
        strength = "low"
    reasons = [
        f"{independent} independent submitter(s); {minimum} are needed to call it recurring.",
        f"Reports come from {sources} data source(s).",
        f"The AI model judged the grouping's coherence as {coherence}.",
    ]
    if unknown:
        reasons.append(f"{unknown} report(s) have no submitter ID, so may repeat the same people.")
    if duplicates:
        reasons.append(f"{duplicates} duplicate submission(s) are not counted.")
    reasons.append("Reports are volunteered and may not represent the whole population.")
    levels = ["low", "moderate", "high"]
    confidence = levels[min(levels.index(strength), levels.index(coherence))]
    return strength, confidence, reasons
