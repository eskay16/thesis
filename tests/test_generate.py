import pytest
from rapidfuzz import fuzz

from heal.generate import split_name


@pytest.mark.parametrize("raw, expected", [
    ("customer_name", "customer name"),
    ("totalAmount", "total amount"),
    ("customer.fullName", "customer full name"),
    ("id", "id"),
    ("userID", "user id"),
    ("HTTPStatusCode", "http status code"),
    ("created-at", "created at"),
    ("address2", "address 2"),
    ("items[].unitPrice", "items unit price"),
    ("data.customer_id", "data customer id"),
    ("__internal__", "internal"),
    ("", ""),
])
def test_split_name(raw, expected):
    assert split_name(raw) == expected


@pytest.mark.parametrize("raw", ["customer_name", "totalAmount", "HTTPStatusCode", "a.b_c"])
def test_split_is_idempotent(raw):
    once = split_name(raw)
    assert split_name(once) == once


def test_split_output_works_with_token_scorers():
     assert fuzz.token_sort_ratio(split_name("customer_name"), split_name("nameCustomer")) == 100

# --- Generator (steps 2-4) ----------------------------------------------------

import json
from pathlib import Path

import yaml

from heal.generate import (
    AMBIGUITY_GAP,
    AMBIGUOUS,
    BELOW_MIN_SCORE,
    MIN_ENDPOINT_SCORE,
    MIN_FIELD_SCORE,
    NO_CANDIDATE,
    generate,
    generate_mapping,
    map_path_params,
    match_fields,
)
from heal.paths import fill_path, match_path

ROOT = Path(__file__).resolve().parent.parent
HEADER = dict(
    provider="customer-service",
    consumer_version=1,
    provider_version=2,
    target_url="http://127.0.0.1:8002",
)


def _strip_confidence(entry):
    return {k: v for k, v in entry.items() if k != "confidence"}


def _spec(paths):
    """Minimal spec: {"/path": {"get": {field: type}}} -> OpenAPI with inline response schemas."""
    def schema(fields):
        root = {"type": "object", "properties": {}}
        for path, type_ in fields.items():
            node = root
            *parents, leaf = path.split(".")
            for p in parents:
                node = node["properties"].setdefault(p, {"type": "object", "properties": {}})
            node["properties"][leaf] = {"type": type_}
        return root

    return {"paths": {
        path: {method: {"responses": {"200": {"content": {"application/json": {"schema": schema(fields)}}}}}
               for method, fields in ops.items()}
        for path, ops in paths.items()
    }}


# Step 4 / done-when: the generated file matches the hand-written one

def test_generated_mapping_matches_hand_written(tmp_path):
    out = tmp_path / "generated.yaml"
    generate(ROOT / "specs/v1.json", ROOT / "specs/v2.json", out, **HEADER)
    generated = yaml.safe_load(out.read_text())
    hand = yaml.safe_load((ROOT / "mappings/customer_v1_v2.yaml").read_text())

    assert {k: v for k, v in generated.items() if k != "endpoints"} == {
        k: v for k, v in hand.items() if k != "endpoints"
    }
    assert len(generated["endpoints"]) == len(hand["endpoints"]) == 1
    gen, ref = generated["endpoints"][0], hand["endpoints"][0]

    assert gen["method"] == ref["method"] == "GET"
    assert gen["old_path"] == ref["old_path"]
    assert [_strip_confidence(m) for m in gen["response_mappings"]] == ref["response_mappings"]
    assert "unresolved" not in gen

    # new_path carries v2's real parameter name; both files must reach the same URL.
    assert gen["new_path"] == "/customers/{customer_id}"
    assert gen["path_params"] == {"user_id": "customer_id"}
    params = match_path(gen["old_path"], "/users/7")
    renamed = {gen["path_params"].get(k, k): v for k, v in params.items()}
    assert fill_path(gen["new_path"], renamed) == fill_path(ref["new_path"], params) == "/customers/7"


def test_every_mapping_and_endpoint_has_a_confidence(tmp_path):
    doc = generate(ROOT / "specs/v1.json", ROOT / "specs/v2.json", tmp_path / "g.yaml", **HEADER)
    endpoint = doc["endpoints"][0]
    assert MIN_ENDPOINT_SCORE <= endpoint["confidence"] <= 1.0
    assert all(MIN_FIELD_SCORE <= m["confidence"] <= 1.0 for m in endpoint["response_mappings"])


# Step 3: field matching

def test_name_to_first_and_last_name_is_ambiguous_not_mapped():
    mappings, unresolved = match_fields(
        {"name": "string"},
        {"first_name": "string", "last_name": "string"},
    )
    assert mappings == []
    assert len(unresolved) == 1
    assert unresolved[0]["old"] == "name"
    assert unresolved[0]["reason"] == AMBIGUOUS
    assert {c["new"] for c in unresolved[0]["candidates"]} == {"first_name", "last_name"}
    first, second = (c["score"] for c in unresolved[0]["candidates"])
    assert first - second < AMBIGUITY_GAP


def test_name_ambiguity_survives_the_whole_generator():
    old = _spec({"/people/{id}": {"get": {"id": "integer", "email": "string", "name": "string"}}})
    new = _spec({"/persons/{person_id}": {"get": {
        "id": "integer", "email": "string", "first_name": "string", "last_name": "string",
    }}})
    endpoint = generate_mapping(old, new)["endpoints"][0]
    assert [m["old"] for m in endpoint["response_mappings"]] == ["id", "email"]
    assert endpoint["unresolved"][0]["old"] == "name"
    assert endpoint["unresolved"][0]["reason"] == AMBIGUOUS


def test_id_with_two_nested_ids_is_ambiguous():
    mappings, unresolved = match_fields(
        {"id": "integer"},
        {"customer.id": "integer", "order.id": "integer"},
    )
    assert mappings == []
    assert unresolved[0]["reason"] == AMBIGUOUS


def test_below_min_score_stays_unmapped():
    mappings, unresolved = match_fields({"zip": "string"}, {"postal_code": "string"})
    assert mappings == []
    assert unresolved[0]["reason"] == BELOW_MIN_SCORE
    assert unresolved[0]["candidates"][0]["score"] < MIN_FIELD_SCORE


def test_no_candidate_of_the_same_type():
    mappings, unresolved = match_fields({"age": "integer"}, {"age": "string"})
    assert mappings == []
    assert unresolved[0] == {"old": "age", "reason": NO_CANDIDATE, "candidates": []}


def test_one_to_one_highest_score_wins():
    # Both old fields want totalAmount; the exact-word match (structural, 0.9) beats the fuzzy one.
    mappings, unresolved = match_fields(
        {"amount": "number", "total_amount": "number"},
        {"totalAmount": "number"},
    )
    assert mappings == [{"old": "total_amount", "new": "totalAmount", "confidence": 0.9}]
    assert unresolved[0]["old"] == "amount"
    assert unresolved[0]["reason"] == NO_CANDIDATE


def test_used_field_is_not_a_candidate_any_more():
    # first_name is taken by the exact match, so name has only last_name left: not ambiguous.
    mappings, _ = match_fields(
        {"first_name": "string", "name": "string"},
        {"first_name": "string", "last_name": "string"},
    )
    assert {(m["old"], m["new"]) for m in mappings} == {("first_name", "first_name"), ("name", "last_name")}


def test_mappings_keep_old_field_order():
    mappings, _ = match_fields(
        {"id": "integer", "customer_name": "string", "amount": "number"},
        {"totalAmount": "number", "customer.fullName": "string", "id": "integer"},
    )
    assert [m["old"] for m in mappings] == ["id", "customer_name", "amount"]


# Step 2: endpoint pairing

def test_path_params_are_mapped_by_position():
    assert map_path_params("/users/{user_id}", "/customers/{customer_id}") == {"user_id": "customer_id"}
    assert map_path_params("/a/{x}/b/{y}", "/c/{p}/d/{q}") == {"x": "p", "y": "q"}


def test_path_params_in_other_positions_do_not_pair():
    assert map_path_params("/users/{id}", "/v2/customers/{id}") is None
    assert map_path_params("/users/{id}", "/users") is None


def test_different_methods_are_never_paired():
    old = _spec({"/users/{id}": {"get": {"id": "integer", "name": "string"}}})
    new = _spec({"/customers/{id}": {"post": {"id": "integer", "name": "string"}}})
    doc = generate_mapping(old, new)
    assert doc["endpoints"] == []
    assert doc["unpaired_endpoints"] == {
        "removed": ["GET /users/{id}"],
        "added": ["POST /customers/{id}"],
    }


def test_field_overlap_beats_path_name():
    # /users/{id} returns the same data as /customers/{id}, not as the similarly named /user_logs/{id}.
    old = _spec({"/users/{id}": {"get": {"id": "integer", "email": "string", "balance": "number"}}})
    new = _spec({
        "/customers/{id}": {"get": {"id": "integer", "email": "string", "balance": "number"}},
        "/user_logs/{id}": {"get": {"timestamp": "string", "event": "string"}},
    })
    doc = generate_mapping(old, new)
    assert [(e["old_path"], e["new_path"]) for e in doc["endpoints"]] == [("/users/{id}", "/customers/{id}")]
    assert doc["unpaired_endpoints"]["added"] == ["GET /user_logs/{id}"]


def test_method_is_upper_case_in_output():
    old = _spec({"/users/{id}": {"get": {"id": "integer"}}})
    new = _spec({"/customers/{id}": {"get": {"id": "integer"}}})
    assert generate_mapping(old, new)["endpoints"][0]["method"] == "GET"


def test_common_endpoint_with_renamed_field_gets_an_entry():
    old = _spec({"/orders/{id}": {"get": {"id": "integer", "amount": "number"}}})
    new = _spec({"/orders/{id}": {"get": {"id": "integer", "totalAmount": "number"}}})
    endpoint = generate_mapping(old, new)["endpoints"][0]
    assert endpoint["old_path"] == endpoint["new_path"] == "/orders/{id}"
    assert "path_params" not in endpoint
    assert [(m["old"], m["new"]) for m in endpoint["response_mappings"]] == [
        ("id", "id"), ("amount", "totalAmount")
    ]
