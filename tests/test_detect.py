import json
from pathlib import Path

import pytest

from heal.detect import (
    resolve_ref,
    flatten_schema,
    extract_endpoints,
    findSchema,
    diff_specs,
)

SPECS_DIR = Path(__file__).resolve().parent.parent / "specs"


def load_spec(name):
    with open(SPECS_DIR / name) as f:
        return json.load(f)


V1 = load_spec("v1.json")
V2 = load_spec("v2.json")


def make_spec(paths, schemas=None):
    """Build a minimal spec for edge cases the real specs don't cover."""
    return {"paths": paths, "components": {"schemas": schemas or {}}}


def ok_response(schema):
    return {
        "description": "Successful Response",
        "content": {"application/json": {"schema": schema}},
    }


def test_resolve_ref_finds_component_schema():
    user = resolve_ref(V1, "#/components/schemas/User")
    assert user["title"] == "User"
    assert set(user["properties"]) == {"id", "customer_name", "amount"}


def test_resolve_ref_missing_target_returns_none():

    assert resolve_ref(V1, "#/components/schemas/DoesNotExist") is None


def test_flatten_schema_flat_object():
    schema = {"$ref": "#/components/schemas/User"}
    assert flatten_schema(V1, schema) == {
        "id": "integer",
        "customer_name": "string",
        "amount": "number",
    }


def test_flatten_schema_follows_nested_ref():
    schema = {"$ref": "#/components/schemas/Order"}
    assert flatten_schema(V2, schema) == {
        "id": "integer",
        "customer.fullName": "string",
        "totalAmount": "number",
    }


def test_flatten_schema_inline_nesting_without_ref():
    schema = {
        "type": "object",
        "properties": {
            "a": {"type": "object", "properties": {"b": {"type": "object", "properties": {"c": {"type": "string"}}}}}
        },
    }
    assert flatten_schema({}, schema) == {"a.b.c": "string"}


def test_flatten_schema_object_without_properties_is_a_leaf():
    schema = {"type": "object", "properties": {"meta": {"type": "object"}}}
    assert flatten_schema({}, schema) == {"meta": "object"}


def test_flatten_schema_array_is_currently_a_leaf():
    
    schema = {"type": "object", "properties": {"tags": {"type": "array", "items": {"type": "string"}}}}
    assert flatten_schema({}, schema) == {"tags": "array"}


def test_flatten_schema_broken_nested_ref_gives_clear_error():
    schema = {"type": "object", "properties": {"x": {"$ref": "#/components/schemas/Missing"}}}
    with pytest.raises((KeyError, ValueError)):
        flatten_schema({"components": {"schemas": {}}}, schema)


def test_find_schema_in_json_content():
    response = V1["paths"]["/users/{user_id}"]["get"]["responses"]["200"]
    assert findSchema(response) == {"$ref": "#/components/schemas/User"}


def test_find_schema_returns_none_when_no_content():
    assert findSchema({"description": "No Content"}) is None



def test_find_schema_description_mentioning_schema():
    response = {
        "description": "Returns the user schema",
        "content": {"application/json": {"schema": {"type": "string"}}},
    }
    assert findSchema(response) == {"type": "string"}


 
def test_extract_endpoints_v1():
    assert extract_endpoints(V1) == {
        ("get", "/users/{user_id}"): {"id": "integer", "customer_name": "string", "amount": "number"}
    }


def test_extract_endpoints_v2():
    assert extract_endpoints(V2) == {
        ("get", "/customers/{customer_id}"): {"id": "integer", "customer.fullName": "string", "totalAmount": "number"}
    }


def test_extract_endpoints_multiple_methods_on_one_path():
    spec = make_spec({
        "/items": {
            "get": {"responses": {"200": ok_response({"type": "object", "properties": {"id": {"type": "integer"}}})}},
            "post": {"responses": {"200": ok_response({"type": "object", "properties": {"ok": {"type": "boolean"}}})}},
        }
    })
    assert extract_endpoints(spec) == {
        ("get", "/items"): {"id": "integer"},
        ("post", "/items"): {"ok": "boolean"},
    }


def test_extract_endpoints_skips_path_level_parameters():
    spec = make_spec({
        "/items/{id}": {
            "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}],
            "get": {"responses": {"200": ok_response({"type": "object", "properties": {"id": {"type": "integer"}}})}},
        }
    })
    assert extract_endpoints(spec) == {("get", "/items/{id}"): {"id": "integer"}}



def test_extract_endpoints_201_response():
    spec = make_spec({
        "/items": {
            "post": {"responses": {"201": ok_response({"type": "object", "properties": {"id": {"type": "integer"}}})}},
        }
    })
    assert extract_endpoints(spec) == {("post", "/items"): {"id": "integer"}}


def test_extract_endpoints_integer_status_code_from_yaml():
    spec = make_spec({
        "/items": {
            "get": {"responses": {200: ok_response({"type": "object", "properties": {"id": {"type": "integer"}}})}},
        }
    })
    assert extract_endpoints(spec) == {("get", "/items"): {"id": "integer"}}


 
def test_diff_specs_v1_v2_endpoint_rename_is_removed_plus_added():
    result = diff_specs(V1, V2)
    assert result["removed_endpoints"] == [("get", "/users/{user_id}")]
    assert result["added_endpoints"] == [("get", "/customers/{customer_id}")]
    assert result["common_endpoints"] == {}


def test_diff_specs_identical_specs_have_no_changes():
    result = diff_specs(V1, V1)
    assert result["removed_endpoints"] == []
    assert result["added_endpoints"] == []
    assert result["common_endpoints"] == {
        ("get", "/users/{user_id}"): {"removed_fields": {}, "added_fields": {}}
    }


def _single_endpoint_spec(properties):
    return make_spec({
        "/users/{user_id}": {
            "get": {"responses": {"200": ok_response({"type": "object", "properties": properties})}}
        }
    })


def test_diff_specs_field_rename_on_same_endpoint():
    old = _single_endpoint_spec({"id": {"type": "integer"}, "amount": {"type": "number"}})
    new = _single_endpoint_spec({"id": {"type": "integer"}, "totalAmount": {"type": "number"}})
    fields = diff_specs(old, new)["common_endpoints"][("get", "/users/{user_id}")]
    assert fields["removed_fields"] == {"amount": "number"}
    assert fields["added_fields"] == {"totalAmount": "number"}


def test_diff_specs_field_relocation_on_same_endpoint():
    old = _single_endpoint_spec({"name": {"type": "string"}})
    new = _single_endpoint_spec({"customer": {"type": "object", "properties": {"name": {"type": "string"}}}})
    fields = diff_specs(old, new)["common_endpoints"][("get", "/users/{user_id}")]
    assert fields["removed_fields"] == {"name": "string"}
    assert fields["added_fields"] == {"customer.name": "string"}


def test_diff_specs_response_wrapper_on_same_endpoint():
    old = _single_endpoint_spec({"id": {"type": "integer"}})
    new = _single_endpoint_spec({"data": {"type": "object", "properties": {"id": {"type": "integer"}}}})
    fields = diff_specs(old, new)["common_endpoints"][("get", "/users/{user_id}")]
    assert fields["removed_fields"] == {"id": "integer"}
    assert fields["added_fields"] == {"data.id": "integer"}


def test_diff_specs_type_change_is_not_reported():
   
    old = _single_endpoint_spec({"id": {"type": "integer"}})
    new = _single_endpoint_spec({"id": {"type": "string"}})
    fields = diff_specs(old, new)["common_endpoints"][("get", "/users/{user_id}")]
    assert fields == {"removed_fields": {}, "added_fields": {}}
