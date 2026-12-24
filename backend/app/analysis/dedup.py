"""Find resubmissions, so they are not counted as more people."""

import re

# Identical text this long is copied, not coincidence.
COPIED_CHARS = 80
SAME_PERSON_SIMILARITY = 0.95


def _normal(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def find_duplicates(records) -> dict[str, str]:
    """{duplicate id: id of the first copy}. Records are taken in the given order,
    identified ones first."""
    duplicates: dict[str, str] = {}
    by_text: dict[str, list] = {}
    by_person: dict[str, list] = {}
    # Copies with an ID first, so that one without cannot turn known people into duplicates.
    for record in sorted(records, key=lambda r: r.submitter_key is None):
        key, person = _normal(record.text), record.submitter_key
        original = None
        for other in by_text.get(key, []):
            unknown = person is None or other.submitter_key is None
            same_person = person is not None and person == other.submitter_key
            if same_person or (unknown and len(key) >= COPIED_CHARS):
                original = other
                break
        if not original and person is not None:
            original = next(
                (
                    o
                    for o in by_person.get(person, [])
                    if float(o.vector @ record.vector) >= SAME_PERSON_SIMILARITY
                ),
                None,
            )
        if original:
            duplicates[record.id] = original.id
            continue
        by_text.setdefault(key, []).append(record)
        if person is not None:
            by_person.setdefault(person, []).append(record)
    return duplicates
