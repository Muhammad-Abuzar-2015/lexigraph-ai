from agents.risk_rubric import band, overall_risk, score_clause


def test_score_is_deterministic():
    a = score_clause("Cap On Liability", "Liability shall not exceed the fees paid in the prior 12 months.")
    b = score_clause("Cap On Liability", "Liability shall not exceed the fees paid in the prior 12 months.")
    assert a["score"] == b["score"] and a["band"] == b["band"]


def test_unlimited_liability_scores_higher_than_capped():
    capped = score_clause("Cap On Liability", "Total liability shall not exceed the fees paid in the preceding twelve months.")
    uncapped = score_clause("Uncapped Liability", "The Client's liability under this Agreement shall be unlimited.")
    assert uncapped["score"] > capped["score"]


def test_scores_clamped_and_banded():
    for t in ("Uncapped Liability", "Governing Law", "Non-Compete"):
        r = score_clause(t, "unlimited perpetual irrevocable worldwide sole discretion")
        assert 0.5 <= r["score"] <= 10
    assert band(3.9) == "low" and band(4.0) == "medium" and band(6.5) == "high" and band(8.5) == "critical"


def test_factors_are_explained():
    r = score_clause("Termination For Convenience", "The Provider may terminate at any time upon ten (10) days' notice.")
    assert r["factors"] and all(f.name and f.detail for f in r["factors"])


def test_overall_increases_with_missing_protections():
    base, _, _ = overall_risk([5.0, 4.0, 3.0], [])
    more, _, adder = overall_risk([5.0, 4.0, 3.0], ["Cap On Liability", "Governing Law", "Insurance"])
    assert more > base and adder <= 1.5
