"""The scoring of the demo evaluation, and its wiring with a stand-in for Claude."""

from app.analysis.pipeline import Member
from evals import verify as verify_eval
from evals.run import analyze, check, load_demo
from tests.fake_claude import FakeClaude

KEY = {
    "must_find": {"a": ["1", "2", "3", "4", "5"], "b": ["6", "7", "8", "9", "10"]},
    "must_not_be_recurring": {"isolated": ["11", "12"]},
}


class Found:
    def __init__(self, status, *references):
        self.status, self.title, self.independent_submitters = status, "t", len(references)
        self.members = [Member(r, 1.0, "member") for r in references]


def test_all_found_and_nothing_promoted():
    patterns = [Found("recurring", "1", "2", "3", "4"), Found("recurring", "6", "7", "8")]
    assert check(patterns, KEY) == []


def test_reports_missing_mixed_and_promoted_patterns():
    mixed = Found("recurring", "1", "2", "3", "6", "7", "8")
    promoted = Found("recurring", "11", "12")
    problems = check([mixed, promoted, Found("emerging", "1", "2", "3")], KEY)
    assert any("not found: a" in p for p in problems)
    assert any("not found: b" in p for p in problems)
    assert any("should not be recurring" in p and "11" in p for p in problems)


def test_demo_data_survives_redaction_and_reaches_the_pipeline():
    records = load_demo()
    assert len(records) == 100
    # Known over-redaction: the name detector reads "Recycling bin" (SYN record below) as a person.
    altered = [r["text"] for r in records if "[" in r["text"]]
    assert altered == ["[NAME] was not replaced after it broke."]
    assert len({r["id"] for r in records}) == 100


def test_evaluation_runs_end_to_end_with_a_stand_in():
    patterns = analyze(FakeClaude(), load_demo())
    assert all(member.record_id.startswith("SYN-") for p in patterns for member in p.members)


def test_the_verifier_evaluation_uses_real_quotes_and_fails_a_verifier_that_accepts_all():
    items, expected = verify_eval.cases()
    records = {r["reference"]: r["text"] for r in verify_eval.load_demo()}
    for item in items:
        for cited in item["supports"]:
            if cited["source"] == "experience":
                assert cited["quote"] in records[cited["record_id"]]
            else:
                assert cited["quote"] in cited["text"] and cited["quote"] in verify_eval.policy()
    problems = verify_eval.run(FakeClaude(), items, expected)
    assert len(problems) == sum(not ok for ok in expected.values())
