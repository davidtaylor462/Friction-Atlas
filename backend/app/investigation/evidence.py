"""The records an investigation can read, and which of them it has actually been shown."""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

RESULTS = 8
SOURCES = {
    "experiences": {"experience"},
    "documents": {"document"},
    "all": {"experience", "document"},
}


@dataclass
class Record:
    id: str
    kind: str  # "experience" or "document"
    text: str
    location: str
    source_name: str
    submitter_key: str | None
    vector: np.ndarray


class Library:
    def __init__(self, records: list[Record], embed: Callable):
        self.records = {r.id: r for r in records}
        self.embed = embed
        self.shown: set[str] = set()
        self.contradiction_hits: set[str] = set()
        self.searches = {"support": 0, "contradiction": 0}

    def show(self, ids: list[str]) -> list[dict]:
        self.shown.update(ids)
        return [
            {"record_id": i, "source": self.records[i].kind, "text": self.records[i].text}
            for i in ids
        ]

    def search(self, query: str, source: str, purpose: str) -> list[dict]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        if source not in SOURCES or purpose not in self.searches:
            raise ValueError("source or looking_for has an unknown value")
        self.searches[purpose] += 1
        pool = [r for r in self.records.values() if r.kind in SOURCES[source]]
        if not pool:
            return []
        scores = np.array([r.vector for r in pool]) @ self.embed([query[:1000]])[0]
        best = np.argsort(-scores, kind="stable")[:RESULTS]
        ids = [pool[i].id for i in best]
        if purpose == "contradiction":
            self.contradiction_hits.update(ids)
        return self.show(ids)
