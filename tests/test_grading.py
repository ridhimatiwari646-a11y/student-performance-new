from decimal import Decimal

from app.services import grading


def test_grade_point_boundaries():
    assert grading.grade_point(100) == 10
    assert grading.grade_point(90) == 10
    assert grading.grade_point(89.99) == 9
    assert grading.grade_point(40) == 5
    assert grading.grade_point(39.99) == 0
    assert grading.grade_point(Decimal("75.50")) == 8


def test_percentage():
    assert grading.percentage([]) == 0.0
    assert grading.percentage([80, 60]) == 70.0
    assert grading.percentage([Decimal("33.33"), Decimal("66.67")]) == 50.0


def test_sgpa_is_credit_weighted():
    # 95 -> 10 pts x 4 credits, 45 -> 5 pts x 2 credits => 50 / 6
    assert grading.sgpa([(95, 4), (45, 2)]) == round(50 / 6, 2)
    assert grading.sgpa([]) == 0.0


def test_pass_and_average():
    assert grading.is_pass(40)
    assert not grading.is_pass(Decimal("39.99"))
    assert grading.average([]) is None
    assert grading.average([50, 70]) == 60.0
