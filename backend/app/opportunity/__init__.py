"""Ranking proposals. The model estimates; the arithmetic and the evidence are ours."""

LEVELS = {"low": 0.0, "moderate": 0.5, "high": 1.0}


def rank(proposal: dict, content: dict) -> dict:
    """The proposal with the people behind it, the strength of its evidence and a score."""
    items = {item["key"]: item for item in content["items"]}
    # Only causes carry a computed confidence; a reworded one carries none.
    levels = [
        items[key].get("confidence") or "low" for key in proposal["based_on"] if key.startswith("h")
    ]
    strength = min(levels, key=LEVELS.get, default=None)
    people = content["sample"]["independent_people"]
    score = (
        0.3 * LEVELS[proposal["impact"]]
        + 0.2 * (1 - LEVELS[proposal["complexity"]])
        + 0.15 * (1 - LEVELS[proposal["cost"]])
        + 0.1 * (1 - LEVELS[proposal["time"]])
        + 0.1 * min(people / 20, 1)
    )
    # Findings carry no confidence. Then the score rests on the other terms, not on a guess.
    score = score / 0.85 if strength is None else score + 0.15 * LEVELS[strength]
    return {
        **proposal,
        "people_affected": people,
        "evidence_strength": strength or "not rated",
        "score": round(100 * score, 1),
    }
