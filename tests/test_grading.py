from decimal import Decimal

from app.services import academics as grading
from app.services.analytics import describe, histogram, percentile_rank, risk_assessment


def test_grade_for_boundaries():
    assert grading.grade_for(100).grade == "O"
    assert grading.grade_for(90).grade == "O"
    assert grading.grade_for(Decimal("89.99")).grade == "A+"
    assert grading.grade_for(40).grade == "C"
    assert grading.grade_for(Decimal("39.99")).grade == "F"
    assert grading.grade_for(39).is_pass is False


def test_weighted_percent_normalises_and_handles_absent():
    # 40/50 at 40% + 60/100 at 60% = 32 + 36 = 68
    assert grading.weighted_percent([(40, 50, 40, False), (60, 100, 60, False)]) == Decimal("68.00")
    # absent counts as zero
    assert grading.weighted_percent([(40, 50, 40, True), (60, 100, 60, False)]) == Decimal("36.00")
    # weightages that don't sum to 100 are normalised
    assert grading.weighted_percent([(10, 10, 20, False), (0, 10, 20, False)]) == Decimal("50.00")
    # marks above max are capped
    assert grading.weighted_percent([(60, 50, 100, False)]) == Decimal("100.00")
    assert grading.weighted_percent([]) == Decimal("0")


def test_gpa_credit_weighted():
    assert grading.gpa([(10, 4), (5, 2)]) == round(50 / 6, 2)
    assert grading.gpa([]) == 0.0
    assert grading.gpa([(None, 3), (8, 3)]) == 8.0


def test_legacy_helpers():
    assert grading.sgpa([(95, 4), (45, 2)]) == round(50 / 6, 2)
    assert grading.percentage([80, 60]) == 70.0
    assert grading.average([]) is None
    assert grading.is_pass(40) and not grading.is_pass(Decimal("39.99"))


def test_statistics_helpers():
    d = describe([40, 60, 80, None], pass_mark=50)
    assert d["count"] == 3 and d["mean"] == 60 and d["median"] == 60
    assert d["pass_rate"] == 66.7
    assert describe([])["mean"] is None
    h = histogram([0, 5, 95, 100, 55])
    assert sum(b["value"] for b in h) == 5 and h[-1]["value"] == 2
    assert percentile_rank(50, [10, 50, 90]) == 50.0


def test_risk_assessment():
    assert risk_assessment(95, 80)["level"] == "low"
    high = risk_assessment(50, 20)
    assert high["level"] == "high" and len(high["reasons"]) == 2
    assert risk_assessment(None, None)["score"] == 0
