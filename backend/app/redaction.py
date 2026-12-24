"""Remove direct identifiers locally. Automated redaction misses things; the UI must say so."""

import hashlib
import hmac
import re
from dataclasses import dataclass
from functools import lru_cache
from uuid import UUID

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_analyzer.predefined_recognizers import (
    CreditCardRecognizer,
    IbanRecognizer,
    PhoneRecognizer,
    SpacyRecognizer,
)

from app.core.config import settings

LABELS = {
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "PHONE",
    "US_SSN": "SSN",
    "CREDIT_CARD": "CARD",
    "IBAN_CODE": "IBAN",
    "IP_ADDRESS": "IP",
    "PERSON": "NAME",
    "STREET_ADDRESS": "ADDRESS",
    "DATE_OF_BIRTH": "DOB",
    "LONG_NUMBER": "NUMBER",
    "REMOVED": "REMOVED",
}

# Words that show "45 minutes at the drive" is a sentence, not an address.
_NOT_A_STREET_NAME = (
    r"(?:minutes?|mins?|hours?|days?|weeks?|months?|years?|times?|people|at|the|after|before|in"
    r"|on|of|to|a|an|for|and|or|is|was|were|through|by|from|with|i|we|they|my)"
)
_STREET = (
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl"
    r"|Terrace|Circle|Close|Crescent|Square|Parkway|Highway|Trail)"
)

# Own patterns: Presidio's email check fetches a suffix list online, its SSN check skips
# well-formed numbers it considers invalid, and its IP check matches times such as 10::30.
PATTERNS = [
    ("EMAIL_ADDRESS", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", 0.95),
    ("US_SSN", r"\b\d{3}([- ])\d{2}\1\d{4}\b", 0.9),
    (
        "IP_ADDRESS",
        r"\b(?:\d{1,3}\.){3}\d{1,3}\b|\b(?:[0-9a-fA-F]{1,4}:){4,7}[0-9a-fA-F]{1,4}\b",
        0.9,
    ),
    (
        "STREET_ADDRESS",
        (
            rf"(?i)\b\d{{1,6}}[a-z]?\s+(?:[NSEW]\.?\s+)?"
            rf"(?:(?!{_NOT_A_STREET_NAME}\b)(?:\d{{1,4}}(?:st|nd|rd|th)|[a-z][\w'-]*\.?)\s+){{1,4}}?"
            rf"{_STREET}\b\.?(?:,?\s*(?:Apt|Apartment|Unit|Suite)\b\.?\s*#?\w+)?"
        ),
        0.9,
    ),
    ("STREET_ADDRESS", r"(?i)\bP\.?\s?O\.?\s?Box\s+\d+", 0.9),
    (
        "DATE_OF_BIRTH",
        r"(?i)(?<=\b(?:DOB|date of birth|born(?: on)?)\b[:\s]{0,5})\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}",
        0.9,
    ),
    (
        "LONG_NUMBER",
        (
            r"(?i)(?<=\b(?:licen[cs]e|account|acct|passport)\b(?:\s*(?:no\.?|number|#))?\s*[:#]?\s*)"
            r"[a-z]?\d[\d-]{4,}"
        ),
        0.85,
    ),
    ("LONG_NUMBER", r"\b\d{8,}\b", 0.4),
    # Scored below the full phone check, so it never wins over a number with an area code.
    ("PHONE_NUMBER", r"\b\d{3}-\d{4}\b", 0.3),
]

# Enough to clean a short label without guessing at names.
IDENTIFIERS = [
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "US_SSN",
    "CREDIT_CARD",
    "IBAN_CODE",
    "IP_ADDRESS",
    "STREET_ADDRESS",
    "DATE_OF_BIRTH",
]
_FACILITY_WORD = r"(?:Library|Park|School|Hospital|Cent(?:er|re)|Building|Hall|Station|Bridge|Clinic|[Oo]ffice|[Dd]epartment|[Cc]ounter|[Dd]esk)"
# "the Martin Luther King Library" is a place, not a person. Surnames such as Park and Hall are
# common, so a facility word alone proves nothing: it takes "the" in front, on the same line.
_ARTICLE_BEFORE = re.compile(r"\b[Tt]he[ \t]+$")
_FACILITY_AFTER = re.compile(rf"[ \t]+{_FACILITY_WORD}\b")
_FACILITY_END = re.compile(rf"\b{_FACILITY_WORD}$")

# Analysis cost grows with the square of some inputs, so it is done in overlapping windows
# (longer than any identifier) with pathological runs masked out.
WINDOW, OVERLAP = 2_000, 200
MAX_TOKEN = 100
CHUNK_CHARS = 1_500

Span = tuple[int, int, str]


@dataclass(frozen=True)
class Redacted:
    text: str
    found: dict[str, int]


@lru_cache(maxsize=1)
def _analyzer() -> AnalyzerEngine:
    nlp = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_lg"}],
            "ner_model_configuration": {
                "model_to_presidio_entity_mapping": {"PERSON": "PERSON"},
                "labels_to_ignore": [
                    "ORG",
                    "GPE",
                    "LOC",
                    "DATE",
                    "TIME",
                    "CARDINAL",
                    "ORDINAL",
                    "MONEY",
                    "QUANTITY",
                    "PERCENT",
                    "NORP",
                    "FAC",
                    "PRODUCT",
                    "EVENT",
                    "WORK_OF_ART",
                    "LAW",
                    "LANGUAGE",
                ],
            },
        }
    ).create_engine()
    registry = RecognizerRegistry(supported_languages=["en"])
    for number, (entity, regex, score) in enumerate(PATTERNS):
        registry.add_recognizer(
            PatternRecognizer(
                entity,
                name=f"{entity}-{number}",
                patterns=[Pattern(entity, regex, score)],
                global_regex_flags=0,
            )
        )
    for recognizer in (
        CreditCardRecognizer(),
        IbanRecognizer(),
        PhoneRecognizer(supported_regions=["US", "GB", "CA", "AU", "IN", "DE", "FR"]),
        SpacyRecognizer(supported_entities=["PERSON"]),
    ):
        registry.add_recognizer(recognizer)
    return AnalyzerEngine(registry=registry, nlp_engine=nlp, supported_languages=["en"])


def _blank(match: re.Match) -> str:
    return match[1] + " " * (len(match[0]) - len(match[1]))


def _windows(text: str):
    start = 0
    while True:
        end = start + WINDOW
        if end >= len(text):
            yield start, len(text)
            return
        space = text.rfind(" ", start + OVERLAP * 2, end)
        end = space if space > 0 else end
        yield start, end
        space = text.rfind(" ", start, end - OVERLAP)
        start = space + 1 if space > 0 else end - OVERLAP


def find(text: str, entities: list[str] | None = None) -> list[Span]:
    """Non-overlapping (start, end, label) spans to remove, in order."""
    # Masks keep every character position, so spans apply to the untouched text.
    long_tokens = [(m.start(), m.end()) for m in re.finditer(rf"\S{{{MAX_TOKEN + 1},}}", text)]
    masked = text
    for start, end in long_tokens:
        masked = masked[:start] + " " * (end - start) + masked[end:]
    masked = re.sub(r"([^\w\s]{3})[^\w\s]+", _blank, masked)

    wanted = entities or [e for e in LABELS if e != "REMOVED"]
    found = [(1.0, start, end, "REMOVED") for start, end in long_tokens]
    for offset, stop in _windows(masked):
        window = masked[offset:stop]
        if not window.strip():
            continue
        for r in _analyzer().analyze(text=window, language="en", entities=wanted):
            if (
                r.entity_type == "PERSON"
                and _ARTICLE_BEFORE.search(window[: r.start])
                and (_FACILITY_AFTER.match(window, r.end) or _FACILITY_END.search(window[: r.end]))
            ):
                continue
            found.append((r.score, offset + r.start, offset + r.end, r.entity_type))

    # Most confident, then longest, wins an overlap.
    chosen: list[Span] = []
    for _, start, end, entity in sorted(found, key=lambda f: (-f[0], f[1] - f[2])):
        if all(end <= s or start >= e for s, e, _ in chosen):
            chosen.append((start, end, LABELS[entity]))
    return sorted(chosen)


def _apply(text: str, spans: list[Span], start: int, end: int, found: dict[str, int]) -> str:
    pieces, at = [], start
    for s, e, label in spans:
        if s >= start and e <= end:
            pieces += [text[at:s], f"[{label}]"]
            found[label] = found.get(label, 0) + 1
            at = e
    return "".join([*pieces, text[at:end]])


def redact(text: str, entities: list[str] | None = None) -> Redacted:
    found: dict[str, int] = {}
    return Redacted(_apply(text, find(text, entities), 0, len(text), found), found)


def redact_document(text: str, found: dict[str, int]) -> list[tuple[str, str]]:
    """(redacted, original) chunks. Redaction is decided on the whole text, then it is cut."""
    spans = find(text)
    chunks, start = [], 0
    while start < len(text):
        end = len(text)
        if end - start > CHUNK_CHARS:
            space = text.rfind(" ", start + 1, start + CHUNK_CHARS)
            end = space if space > 0 else start + CHUNK_CHARS
            for s, e, _ in spans:
                if s < end < e:
                    end = s if s > start else e
        original = text[start:end].strip()
        if original:
            chunks.append((_apply(text, spans, start, end, found).strip(), original))
        start = end
    return chunks


def submitter_key(org_id: UUID, identifier: str | None) -> str | None:
    """A keyed hash, so repeat submitters can be counted without storing who they are."""
    value = (identifier or "").strip().lower()
    if not value:
        return None
    message = f"{org_id}:{value}".encode()
    return hmac.new(settings.submitter_hash_secret.encode(), message, hashlib.sha256).hexdigest()
