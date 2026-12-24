import numpy as np
import pytest

from app.agents.client import AgentError
from app.agents.investigation import Citation, Finding, Hypothesis, Report, investigate
from app.agents.verification import Judgment, Review, verify
from app.investigation.check import assess, prepare
from app.investigation.evidence import Library, Record
from tests.fake_claude import FakeClaude


def embed(texts):
    vectors = np.array([[1.0, 0, 0] if "requirement" in t.lower() else [0, 1.0, 0] for t in texts])
    return vectors


def record(i, text, kind="experience", person="auto"):
    return Record(
        id=i,
        kind=kind,
        text=text,
        location="row 2",
        source_name="a.csv",
        submitter_key=i if person == "auto" else person,
        vector=embed([text])[0],
    )


def library(*extra):
    records = [record(f"e{n}", f"The requirements changed for request {n}") for n in range(6)]
    records.append(
        record("d1", "Each department keeps its own requirements list.", "document", None)
    )
    lib = Library(records + list(extra), embed)
    lib.show([r.id for r in records])
    return lib


def cite(i, quote):
    return Citation(record_id=i, quote=quote)


def report(findings=(), hypotheses=()):
    good = Hypothesis(
        statement="Departments keep separate lists",
        missing_evidence=["update dates"],
        supporting=[cite(f"e{n}", "requirements changed") for n in range(5)]
        + [cite("d1", "keeps its own requirements list")],
        contradicting=[],
    )
    planted = Hypothesis(
        statement="The offices are understaffed",
        missing_evidence=[],
        supporting=[cite("e0", "there are not enough staff")],
        contradicting=[],
    )
    return Report(
        problem_statement="People get conflicting requirements.",
        problem_citations=[cite("e0", "requirements changed")],
        findings=list(findings),
        hypotheses=list(hypotheses) or [good, planted],
        unknowns=["how often"],
        questions=["why"],
    )


def review(decision="accept", **verdicts):
    return Review(
        items=[Judgment(key=k, verdict=v, note="n") for k, v in verdicts.items()],
        contradictions_ignored=False,
        contradiction_note="",
        alternatives_considered=True,
        sample_note="small",
        decision=decision,
    )


SAMPLE = {"reports": 6, "independent_people": 6, "without_id": 0}


def test_the_planted_unsupported_claim_is_rejected_even_if_the_verifier_approves():
    result, citations, outcome = assess(
        report(), review(h0="supported", h1="supported"), library(), SAMPLE
    )
    good, planted = result["hypotheses"]
    assert (good["verdict"], planted["verdict"]) == ("supported", "unsupported")
    assert planted["confidence"] == "low" and outcome == "needs_review"
    (bad,) = [c for c in citations if c["item_key"] == "h1"]
    assert not bad["valid"] and "not found" in bad["problem"]


@pytest.mark.parametrize(
    "citation,valid",
    [
        (cite("e0", "The  requirements\nchanged for request 0"), True),
        (cite("e0", '"requirements changed for request 0"'), True),
        (cite("e0", "requirements changed for request 1"), False),  # another record's words
        (cite("e0", "require"), False),  # too short to mean anything
        (cite("invented", "requirements changed"), False),
        (cite("unseen", "a record that was never shown"), False),
    ],
)
def test_quotes_must_be_in_a_record_that_was_shown(citation, valid):
    lib = library()
    lib.records["unseen"] = record("unseen", "a record that was never shown")
    finding = Finding(kind="observation", statement="s", citations=[citation])
    _, citations, _ = assess(report([finding]), review(), lib, SAMPLE)
    assert [c["valid"] for c in citations if c["item_key"] == "f0"] == [valid]


def test_a_fact_needs_a_document_and_unjudged_items_are_not_supported():
    findings = [
        Finding(
            kind="fact", statement="said by people", citations=[cite("e0", "requirements changed")]
        ),
        Finding(kind="fact", statement="in policy", citations=[cite("d1", "its own requirements")]),
        Finding(kind="inference", statement="no evidence", citations=[]),
        Finding(
            kind="observation", statement="unjudged", citations=[cite("e1", "requirements changed")]
        ),
    ]
    result, _, _ = assess(
        report(findings), review(f0="supported", f1="supported"), library(), SAMPLE
    )
    assert [f["kind"] for f in result["findings"]] == [
        "observation",
        "fact",
        "inference",
        "observation",
    ]
    assert [f["verdict"] for f in result["findings"]] == [
        "supported",
        "supported",
        "unsupported",
        "not_checked",
    ]


def test_confidence_is_computed_with_reasons():
    result, _, _ = assess(report(), review(h0="supported"), library(), SAMPLE)
    assert result["hypotheses"][0]["confidence"] == "high"
    assert any("5 different" in r for r in result["hypotheses"][0]["confidence_reasons"])
    weak = assess(report(), review(h0="overstated"), library(), SAMPLE)[0]["hypotheses"][0]
    assert weak["confidence"] == "low"


def test_rejection():
    assert assess(report(), review("reject", h0="supported"), library(), SAMPLE)[2] == "rejected"
    assert assess(report(), review(h0="unsupported"), library(), SAMPLE)[2] == "rejected"


def test_search_returns_only_the_requested_source_and_remembers_contradiction_hits():
    lib = library()
    lib.records["x"] = record("x", "Nothing about that topic: requirement was clear")
    found = lib.search("requirement", "documents", "support")
    assert [f["record_id"] for f in found] == ["d1"]
    assert "x" not in lib.shown
    lib.search("requirement", "experiences", "contradiction")
    assert "x" in lib.shown and "x" in lib.contradiction_hits
    with pytest.raises(ValueError):
        lib.search("", "all", "support")
    with pytest.raises(ValueError):
        lib.search("q", "the internet", "support")


def test_the_verifier_never_sees_the_investigators_other_reasoning():
    items, _ = prepare(report(), library())
    claude = FakeClaude()
    verify(claude, {"items": items, "sample": SAMPLE, "uncited": []})
    sent = str(claude.calls[0][1])
    assert "update dates" not in sent and "how often" not in sent
    assert "keeps its own requirements list" in sent


def test_fewer_than_two_explanations_fails():
    claude = FakeClaude(edit=lambda agent, data: {**data, "hypotheses": data["hypotheses"][:1]})
    with pytest.raises(AgentError, match="two"):
        investigate(
            claude,
            {"records": [{"record_id": "e0", "text": "requirements changed"}]},
            lambda *_: "[]",
        )


def contradicted(quote):
    base = report().hypotheses[0]
    changed = base.model_copy(update={"contradicting": [cite("e5", quote)]})
    return report(hypotheses=[changed, report().hypotheses[1]])


def first(result):
    return result[0]["hypotheses"][0]


def test_a_miscopied_contrary_quote_does_not_raise_confidence():
    lib = library()
    bad = contradicted("The requirements did not change for request 5")
    h = first(assess(bad, review(h0="supported"), lib, SAMPLE))
    assert h["confidence"] == "moderate"
    assert any("could not be checked" in r for r in h["confidence_reasons"])
    items, _ = prepare(bad, lib)
    (unchecked,) = items[1]["contradicts_unchecked"]  # after the problem statement
    assert "request 5" in unchecked["text"]


@pytest.mark.parametrize(
    "changes,decision,searched,level",
    [
        ({}, "accept", True, "high"),
        ({"contradictions_ignored": True}, "accept", True, "low"),
        ({"alternatives_considered": False}, "accept", True, "moderate"),
        ({}, "revise", True, "moderate"),
        ({}, "reject", True, "low"),
        ({}, "accept", False, "moderate"),
    ],
)
def test_the_verifiers_warnings_limit_confidence(changes, decision, searched, level):
    judged = review(decision, h0="supported").model_copy(update=changes)
    h = first(assess(report(), judged, library(), SAMPLE, searched_contrary=searched))
    assert h["confidence"] == level
    assert (len(h["confidence_reasons"]) > 2) == (level != "high")


@pytest.mark.parametrize("verdict", ["overstated", "unsupported", None])
def test_only_a_supported_statement_is_called_a_fact(verdict):
    finding = Finding(kind="fact", statement="s", citations=[cite("d1", "its own requirements")])
    judged = review(**({"f0": verdict} if verdict else {}))
    result = assess(report([finding]), judged, library(), SAMPLE)[0]
    assert result["findings"][0]["kind"] == "inference"


def test_the_problem_statement_is_checked_like_any_claim():
    result = assess(report(), review(p="overstated"), library(), SAMPLE)[0]
    assert result["problem"]["verdict"] == "overstated"
    uncited = report().model_copy(update={"problem_citations": []})
    assert assess(uncited, review(p="supported"), library(), SAMPLE)[0]["problem"]["verdict"] == (
        "unsupported"
    )


@pytest.mark.parametrize(
    "stored,quoted",
    [
        ("The oﬃce was closed", "The office was closed"),
        ("Bring all docu-\nments to the desk", "all documents to the desk"),
        ("A well-\nknown problem here", "a well-known problem"),
        ("I waited… then I left", "I waited... then I left"),
        ("The cafe\u0301 counter was shut", "The caf\u00e9 counter was shut"),
        ("A non\u2011resident fee applies", "A non-resident fee applies"),
        ("The registra\u00adtion desk", "The registration desk"),
        ("The list is out of date, they said", "The list is out of date."),
    ],
)
def test_honest_quotes_survive_how_files_store_text(stored, quoted):
    lib = library(record("x", stored))
    lib.show(["x"])
    finding = Finding(kind="observation", statement="s", citations=[cite("x", quoted)])
    _, citations, _ = assess(report([finding]), review(), lib, SAMPLE)
    assert [c["problem"] for c in citations if c["item_key"] == "f0"] == [""]


def test_the_harsher_of_two_judgments_counts():
    judged = review(h0="unsupported")
    judged.items.append(Judgment(key="h0", verdict="supported", note="n"))
    assert first(assess(report(), judged, library(), SAMPLE))["verdict"] == "unsupported"
