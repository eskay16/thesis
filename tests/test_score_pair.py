import pytest

from heal.generate import MIN_FIELD_SCORE
from heal.score_pair import FUZZY_CAP, STRUCTURAL_SCORE, score_pair

PAIRS = [
    ("amount",        "total_amount",       0.7974),
    ("customer_name", "customer_full_name", 0.7987),
    ("customer_name", "customer.fullName",  0.7987),
    ("name",          "first_name",         0.7966),
    ("name",          "last_name",          0.7970),
    ("zip",           "postal_code",        0.1143),
    ("id",            "data.id",            0.9),
    ("customer_name", "customer.name",      0.9),
]


@pytest.mark.parametrize("old, new, expected", PAIRS)
def test_pairs(old, new, expected):
    assert score_pair(old, "string", new, "string") == pytest.approx(expected, abs=1e-3)


@pytest.mark.parametrize("old, new, _", [p for p in PAIRS if p[2] < STRUCTURAL_SCORE])
def test_fuzzy_never_reaches_structural(old, new, _):
    score = score_pair(old, "string", new, "string")
    assert score <= FUZZY_CAP < STRUCTURAL_SCORE


def test_exact_match():
    assert score_pair("data.id", "int", "data.id", "int") == 1.0


def test_structural_beats_best_fuzzy():
    structural = score_pair("id", "int", "data.id", "int")
    best_fuzzy = max(score_pair(o, "string", n, "string") for o, n, e in PAIRS if e < 0.9)
    assert structural > best_fuzzy


def test_case_and_separator_insensitive_structural():
    assert score_pair("postalCode", "string", "address.postal_code", "string") == 0.9


def test_first_vs_last_name_is_a_near_tie():
    first = score_pair("name", "string", "first_name", "string")
    last = score_pair("name", "string", "last_name", "string")
    assert abs(first - last) < 0.001


def test_same_path_type_change_is_not_a_candidate():
    assert score_pair("user.age", "integer", "user.age", "string") == 0.0


def test_structural_match_requires_same_type():
    assert score_pair("user.age", "integer", "profile.age", "string") == 0.0
    assert score_pair("user.age", "integer", "profile.age", "integer") == STRUCTURAL_SCORE


def test_fuzzy_match_requires_same_type():
    assert score_pair("user.fullName", "string", "user.full_name_v2", "integer") == 0.0
    assert score_pair("user.fullName", "string", "user.full_name_v2", "string") > 0.0


def test_integer_and_number_are_distinct():
    assert score_pair("order.total", "integer", "order.total", "number") == 0.0


@pytest.mark.parametrize("old, new", [
    ("conferenceData.notes", "conferenceData.colorHex"),
    ("bookDepreciationDetail.currentCapitalGain", "bookDepreciationDetail.batteryLevel"),
    ("shipping.address.city", "shipping.address.coupon_code"),
])
def test_shared_parent_is_not_similarity(old, new):
    assert score_pair(old, "string", new, "string") < MIN_FIELD_SCORE


@pytest.mark.parametrize("old, new", [
    ("customer_name", "customer.fullName"),
    ("amount", "totalAmount"),
])
def test_score_is_the_same_under_a_shared_parent(old, new):
    flat = score_pair(old, "string", new, "string")
    nested = score_pair(f"order.items.{old}", "string", f"order.items.{new}", "string")
    assert nested == pytest.approx(flat, abs=1e-3)


def test_relocation_has_no_common_parent_to_strip():
    assert score_pair("customer_name", "string", "customer.fullName", "string") == pytest.approx(0.7987, abs=1e-3)
