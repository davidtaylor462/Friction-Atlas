"""How friction patterns connect, computed from what they share. A link is not a cause."""

from dataclasses import dataclass

import numpy as np

# Cosine similarity of the average reports. Unrelated text in this embedding model sits well below.
SIMILAR = 0.75
SHOWN = 5


@dataclass
class Profile:
    id: str
    title: str
    status: str
    people: set
    services: set
    stages: set
    vector: np.ndarray


def related(base: Profile, others: list[Profile]) -> list[dict]:
    found = []
    for other in others:
        if other.id == base.id:
            continue
        reasons = []
        people = len(base.people & other.people)
        if people:
            noun = "person reports" if people == 1 else "people report"
            reasons.append(f"{people} identified {noun} both.")
        services = sorted(base.services & other.services)
        stages = sorted(base.stages & other.stages)
        if services and stages:
            stage = stages[0].replace("_", " ")
            reasons.append(f"Same service and journey stage: {services[0]}, {stage}.")
        norm = np.linalg.norm(base.vector) * np.linalg.norm(other.vector)
        similarity = float(base.vector @ other.vector / norm) if norm else 0.0
        if similarity >= SIMILAR:
            reasons.append("The reports use similar wording.")
        if reasons:
            entry = {"id": other.id, "title": other.title, "status": other.status}
            found.append(((people, len(reasons), similarity), {**entry, "reasons": reasons}))
    found.sort(key=lambda pair: pair[0], reverse=True)
    return [entry for _, entry in found[:SHOWN]]
