import json
from pathlib import Path

from heal.monitor import Contract, ResponseRecorder

ROOT = Path(__file__).resolve().parent.parent
V1_SPEC = json.loads((ROOT / "specs" / "v1.json").read_text())
USER = ("GET", "/users/{user_id}")
ANNA = {"id": 1, "customer_name": "Anna Smith", "amount": 99.9}


def _spec(paths):
    def op(fields):
        schema = {"type": "object", "properties": {f: {"type": t} for f, t in fields.items()}}
        return {"get": {"responses": {"200": {"content": {"application/json": {"schema": schema}}}}}}
    return {"paths": {path: op(fields) for path, fields in paths.items()}}


def test_contract_matches_a_templated_path():
    key, params = Contract(V1_SPEC).match("get", "/users/7")
    assert key == USER
    assert params == {"user_id": "7"}


def test_contract_does_not_match_other_paths_or_methods():
    contract = Contract(V1_SPEC)
    assert contract.match("GET", "/customers/7") == (None, None)
    assert contract.match("POST", "/users/7") == (None, None)


def test_fixed_path_is_matched_before_a_template():
    contract = Contract(_spec({"/users/{id}": {"id": "integer"}, "/users/me": {"name": "string"}}))
    assert contract.match("GET", "/users/me") == (("GET", "/users/me"), {})


def test_conforming_body_has_no_problems():
    assert Contract(V1_SPEC).problems(USER, ANNA) == []


def test_missing_field_and_wrong_type_are_problems():
    problems = Contract(V1_SPEC).problems(USER, {"id": 1, "amount": "99.9"})
    assert problems == ["customer_name missing", "amount is string, contract says number"]


def test_integer_value_satisfies_number_and_null_is_accepted():
    assert Contract(V1_SPEC).problems(USER, {"id": 1, "customer_name": None, "amount": 100}) == []


def test_v2_shape_does_not_conform_to_the_v1_contract():
    v2 = {"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}
    assert not Contract(V1_SPEC).conforms(USER, v2)


def test_non_object_body_does_not_conform():
    assert not Contract(V1_SPEC).conforms(USER, None)
    assert not Contract(V1_SPEC).conforms(USER, [ANNA])


def test_recorder_keeps_conforming_200_responses_only():
    recorder = ResponseRecorder(Contract(V1_SPEC))
    assert recorder.observe("GET", "/users/1", 200, ANNA)
    assert not recorder.observe("GET", "/users/2", 404, {"detail": "User not found"})
    assert not recorder.observe("GET", "/users/3", 200, {"id": 3})
    assert not recorder.observe("GET", "/health", 200, {"status": "ok"})
    assert recorder.export() == {"GET /users/{user_id}": [{"params": {"user_id": "1"}, "body": ANNA}]}


def test_recorder_keeps_the_newest_response_per_entity():
    recorder = ResponseRecorder(Contract(V1_SPEC))
    recorder.observe("GET", "/users/1", 200, ANNA)
    recorder.observe("GET", "/users/1", 200, {**ANNA, "amount": 5.0})
    assert recorder.samples(USER) == [{"params": {"user_id": "1"}, "body": {**ANNA, "amount": 5.0}}]


def test_recorder_is_bounded_and_drops_the_oldest_entity():
    recorder = ResponseRecorder(Contract(V1_SPEC), per_endpoint=2)
    for user_id in (1, 2, 3):
        recorder.observe("GET", f"/users/{user_id}", 200, {**ANNA, "id": user_id})
    assert [s["params"]["user_id"] for s in recorder.samples(USER)] == ["2", "3"]


def test_recorder_tracks_contract_paths_only():
    recorder = ResponseRecorder(Contract(V1_SPEC))
    assert recorder.tracks("GET", "/users/1")
    assert not recorder.tracks("GET", "/customers/1")
