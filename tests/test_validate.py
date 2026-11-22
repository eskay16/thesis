import pytest

from heal.generate import generate_mapping
from heal.validate import (
    ACCEPT,
    CONFIRMED,
    CONTRADICTED,
    EMPTY_RESPONSE_MAPPINGS,
    INCONCLUSIVE,
    REFUSE,
    active_endpoints,
    entry_problems,
    field_verdict,
    live_samples,
    rejected_endpoints,
    same_json_value,
    validate_document,
)

GOOD = {"method": "GET", "old_path": "/a", "new_path": "/a", "response_mappings": [{"old": "id", "new": "id"}]}
EMPTY = {"method": "GET", "old_path": "/b", "new_path": "/c", "response_mappings": []}
MISSING = {"method": "GET", "old_path": "/d", "new_path": "/d"}


def _spec(fields):
    schema = {"type": "object", "properties": {f: {"type": t} for f, t in fields.items()}}
    return {"paths": {"/places/{id}": {"get": {"responses": {"200": {"content": {"application/json": {"schema": schema}}}}}}}}


def test_entry_with_mappings_is_active():
    assert entry_problems(GOOD) == []


def test_entry_without_mappings_is_never_activated():
    assert entry_problems(EMPTY) == [EMPTY_RESPONSE_MAPPINGS]
    assert entry_problems(MISSING) == [EMPTY_RESPONSE_MAPPINGS]
    mapping = {"endpoints": [GOOD, EMPTY, MISSING]}
    assert active_endpoints(mapping) == [GOOD]
    assert [e for e, _ in rejected_endpoints(mapping)] == [EMPTY, MISSING]


def test_no_endpoints():
    assert active_endpoints({}) == [] and active_endpoints({"endpoints": None}) == []


def test_rule_based_changed_endpoint_with_every_field_refused_is_not_activated():
    document = generate_mapping(_spec({"zip": "string"}), _spec({"postal_code": "string"}))
    (entry,) = document["endpoints"]
    assert entry["response_mappings"] == []
    assert active_endpoints(document) == []


@pytest.mark.parametrize("a, b", [
    (True, 1), (False, 0), (1, True), ("42", 42), (42, "42"), (None, 0), ("", None), (None, False),
    ([1], [True]), ({"a": 1}, {"a": True}), ([1, 2], [2, 1]), ({"a": 1}, {"a": 1, "b": 2}),
])
def test_strict_comparison_rejects_different_json_types(a, b):
    assert same_json_value(a, b) is False


@pytest.mark.parametrize("a, b", [
    (1, 1.0), (2.5, 2.5), ("x", "x"), (True, True), (None, None), ([1, "a"], [1.0, "a"]), ({"a": [1]}, {"a": [1.0]}),
])
def test_strict_comparison_accepts_equal_json_values(a, b):
    assert same_json_value(a, b) is True


def _samples(pairs, old_field="old", new_field="new"):
    out = []
    for old_value, new_value in pairs:
        old = {} if old_value is ... else {old_field: old_value}
        new = {} if new_value is ... else {new_field: new_value}
        out.append((old, new))
    return out


def test_varying_equal_values_are_confirmed():
    assert field_verdict("old", "new", _samples([(1, 1), (2, 2.0), (3, 3)]))[0] == CONFIRMED


def test_one_difference_contradicts():
    verdict, detail = field_verdict("old", "new", _samples([(1, 1), (2, 3)]))
    assert verdict == CONTRADICTED and "2 != 3" in detail


def test_the_same_value_for_every_entity_is_inconclusive_whatever_the_type():
    for value in (True, "active", 7, ""):
        assert field_verdict("old", "new", _samples([(value, value)] * 5))[0] == INCONCLUSIVE


def test_a_varying_boolean_can_be_confirmed():
    assert field_verdict("old", "new", _samples([(True, True), (False, False), (True, True)]))[0] == CONFIRMED


def test_integer_mapped_to_boolean_is_contradicted():
    assert field_verdict("old", "new", _samples([(1, True), (0, False)]))[0] == CONTRADICTED


def test_missing_new_field_with_an_old_value_is_contradicted():
    assert field_verdict("old", "new", _samples([(1, 1), (2, ...)]))[0] == CONTRADICTED


def test_old_null_and_new_missing_gives_no_information():
    assert field_verdict("old", "new", _samples([(None, ...), (None, ...)]))[0] == INCONCLUSIVE
    assert field_verdict("old", "new", _samples([(None, ...), (1, 1), (2, 2)]))[0] == CONFIRMED


def test_old_null_but_new_value_is_contradicted():
    verdict, detail = field_verdict("old", "new", _samples([(1, 1), (None, 5)]))
    assert verdict == CONTRADICTED and "old value null" in detail


def test_null_on_both_sides_gives_no_information():
    assert field_verdict("old", "new", _samples([(None, None), (None, None)]))[0] == INCONCLUSIVE


def test_entity_without_the_old_field_is_skipped():
    assert field_verdict("old", "new", _samples([(..., 9), (1, 1), (2, 2)]))[0] == CONFIRMED


def test_d14_name_mapped_to_last_name_is_contradicted():
    samples = [({"name": "Anna Smith"}, {"last_name": "Smith"}), ({"name": "John Doe"}, {"last_name": "Doe"})]
    assert field_verdict("name", "last_name", samples)[0] == CONTRADICTED


def test_nested_paths_are_compared():
    samples = [({"amount": 1}, {"data": {"amount": 1}}), ({"amount": 2}, {"data": {"amount": 2}})]
    assert field_verdict("amount", "data.amount", samples)[0] == CONFIRMED


ENTRY = {
    "method": "GET", "old_path": "/o/{id}", "new_path": "/o/{id}",
    "response_mappings": [
        {"old": "id", "new": "id"},
        {"old": "status", "new": "state"},
        {"old": "amount", "new": "totalAmount"},
        {"old": "name", "new": "last_name"},
    ],
}
SAMPLES = [
    ({"id": 7, "status": "active", "amount": 1.5, "name": "Anna Smith"},
     {"id": 7, "state": "active", "totalAmount": 1.5, "last_name": "Smith"}),
    ({"id": 7, "status": "active", "amount": 2.5, "name": "John Doe"},
     {"id": 7, "state": "active", "totalAmount": 2.5, "last_name": "Doe"}),
]


def _validated(policy, entry=ENTRY, samples=SAMPLES):
    return validate_document({"endpoints": [entry]}, lambda e: samples, policy)


def test_refuse_policy_drops_inconclusive_repairs_but_keeps_unchanged_fields():
    doc = _validated(REFUSE)
    (entry,) = doc["endpoints"]
    assert [m["old"] for m in entry["response_mappings"]] == ["id", "amount"]
    assert {u["old"]: u["reason"] for u in entry["unresolved"]} == {
        "status": "validation_inconclusive", "name": "validation_contradicted"}
    assert entry["validation"] == {"id": INCONCLUSIVE, "status": INCONCLUSIVE, "amount": CONFIRMED,
                                   "name": CONTRADICTED}
    assert doc["validation"]["counts"] == {"confirmed": 1, "contradicted": 1, "inconclusive": 2, "dropped": 2}


def test_accept_policy_keeps_inconclusive_but_never_contradicted():
    (entry,) = _validated(ACCEPT)["endpoints"]
    assert [m["old"] for m in entry["response_mappings"]] == ["id", "status", "amount"]


def test_unchanged_field_exemption_applies_only_to_unchanged_endpoints():
    renamed = {**ENTRY, "new_path": "/p/{id}"}
    (entry,) = _validated(REFUSE, renamed)["endpoints"]
    assert [m["old"] for m in entry["response_mappings"]] == ["amount"]


def test_entry_left_without_mappings_is_not_activated():
    entry = {"method": "GET", "old_path": "/o", "new_path": "/p", "response_mappings": [{"old": "name", "new": "last_name"}]}
    doc = _validated(REFUSE, entry)
    assert doc["endpoints"] == []
    assert doc["not_activated"] == [{"method": "GET", "old_path": "/o", "new_path": "/p",
                                     "problems": ["empty_response_mappings"]}]


def test_no_samples_is_inconclusive():
    entry = {"method": "GET", "old_path": "/o", "new_path": "/p", "response_mappings": [{"old": "a", "new": "b"}]}
    assert _validated(REFUSE, entry, [])["endpoints"] == []
    (kept,) = _validated(ACCEPT, entry, [])["endpoints"]
    assert kept["validation"] == {"a": INCONCLUSIVE}


def test_unknown_policy_is_rejected():
    with pytest.raises(ValueError):
        _validated("maybe")


class _Response:
    def __init__(self, status_code, body):
        self.status_code, self._body = status_code, body

    def json(self):
        return self._body


def test_live_samples_fetch_old_and_new_with_renamed_parameters():
    old = {"/users/1": {"customer_name": "Anna Smith"}, "/users/2": {"customer_name": "John Doe"}}
    new = {"/customers/1": {"customer": {"fullName": "Anna Smith"}}}
    calls = []

    def get(url):
        calls.append(url)
        path = url.split("8000", 1)[1] if "8000" in url else url.split("9000", 1)[1]
        table = old if "8000" in url else new
        return _Response(200, table[path]) if path in table else _Response(404, {})

    entry = {"method": "GET", "old_path": "/users/{user_id}", "new_path": "/customers/{customer_id}",
             "path_params": {"user_id": "customer_id"}, "response_mappings": []}
    samples = live_samples(entry, "http://x:8000", "http://x:9000/", ["1", "2"], get=get)
    assert samples == [({"customer_name": "Anna Smith"}, {"customer": {"fullName": "Anna Smith"}})]
    assert calls == ["http://x:8000/users/1", "http://x:9000/customers/1", "http://x:8000/users/2",
                     "http://x:9000/customers/2"]
