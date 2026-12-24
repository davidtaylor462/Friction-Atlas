import numpy as np

from app.insight import Profile, related


def profile(name, people=(), services=(), stages=(), vector=(1, 0)):
    return Profile(
        name,
        name.upper(),
        "emerging",
        set(people),
        set(services),
        set(stages),
        np.array(vector, dtype=float),
    )


def test_each_link_says_why():
    base = profile("a", people={"k1", "k2"}, services={"Permits"}, stages={"apply"})
    others = [
        profile("b", people={"k2"}, vector=(0, 1)),
        profile("c", services={"Permits"}, stages={"apply"}, vector=(0, 1)),
        profile("d", vector=(1, 0.1)),
    ]
    found = {r["id"]: r["reasons"] for r in related(base, [base, *others])}
    assert found["b"] == ["1 identified person reports both."]
    assert found["c"] == ["Same service and journey stage: Permits, apply."]
    assert found["d"] == ["The reports use similar wording."]


def test_one_weak_overlap_is_not_a_link():
    base = profile("a", services={"Permits"}, stages={"apply"})
    others = [
        profile("b", services={"Permits"}, stages={"decision"}, vector=(0, 1)),
        profile("c", services={"Parks"}, stages={"apply"}, vector=(0, 1)),
    ]
    assert related(base, others) == []


def test_shared_people_come_first():
    base = profile("a", people={"k1"})
    others = [profile("similar", vector=(1, 0)), profile("people", people={"k1"}, vector=(0, 1))]
    assert [r["id"] for r in related(base, others)] == ["people", "similar"]
