from app.opportunity import rank


def proposal(**levels):
    base = {"impact": "moderate", "complexity": "moderate", "cost": "moderate", "time": "moderate"}
    return {**base, "based_on": ["h0"], **levels}


def content(confidence="moderate"):
    return {
        "items": [{"key": "p"}, {"key": "h0", "confidence": confidence}, {"key": "h1"}],
        "sample": {"independent_people": 10},
    }


def test_more_impact_and_less_effort_rank_higher():
    best = rank(proposal(impact="high", complexity="low", cost="low", time="low"), content())
    worst = rank(proposal(impact="low", complexity="high", cost="high", time="high"), content())
    assert 0 <= worst["score"] < best["score"] <= 100


def test_evidence_strength_comes_from_the_approved_findings():
    weak = rank(proposal(), content("low"))
    strong = rank(proposal(), content("high"))
    assert (weak["evidence_strength"], strong["evidence_strength"]) == ("low", "high")
    assert weak["score"] < strong["score"]
    # A reworded item carries no confidence, so nothing is claimed for it.
    assert rank(proposal(based_on=["h1"]), content("high"))["evidence_strength"] == "low"
    assert strong["people_affected"] == 10


def test_a_proposal_resting_on_findings_alone_is_not_rated_weak():
    fact = rank(proposal(based_on=["p"]), content("high"))
    assert fact["evidence_strength"] == "not rated"
    weak = rank(proposal(), content("low"))
    strong = rank(proposal(), content("high"))
    assert weak["score"] < fact["score"] < strong["score"]
