import pytest
from heal.paths import get_path, has_path, set_path, flatten, fill_path, match_path


def test_get_path_top_level():
    assert get_path({"totalAmount": 99.9}, "totalAmount") == 99.9


def test_get_path_deeply_nested():
    assert get_path({"a": {"b": {"c": 1}}}, "a.b.c") == 1


def test_get_path_falsy_value():

    assert get_path({"order": {"amount": 0}}, "order.amount") == 0


def test_get_path_non_existent():
    assert get_path({"a": 1}, "b") is None
    assert get_path({"a": {"b": 1}}, "a.c") is None


def test_get_path_through_non_dict():

    assert get_path({"customer": "Anna"}, "customer.fullName") is None


 
def test_set_path_nested_preserves_existing():

    data = {"customer": {"id": 1}}
    result = set_path(data, "customer.name", "Anna")
    assert result == {"customer": {"id": 1, "name": "Anna"}}


def test_set_path_deep_creation():
    assert set_path({}, "a.b.c", 1) == {"a": {"b": {"c": 1}}}


def test_set_path_single_part():
    assert set_path({}, "totalAmount", 99.9) == {"totalAmount": 99.9}



def test_flatten():
    assert flatten({
        "customer": {"fullName": "Anna"},
        "totalAmount": 99.9
    }) == {
        "customer.fullName": "Anna",
        "totalAmount": 99.9
    }

 
def test_match_path_single_param():
    assert match_path("/users/{user_id}", "/users/1") == {"user_id": "1"}


def test_match_path_param_in_middle():
    assert match_path("/users/{id}/orders", "/users/5/orders") == {"id": "5"}


def test_match_path_two_params():
    assert match_path("/users/{uid}/orders/{oid}", "/users/5/orders/9") == {"uid": "5", "oid": "9"}


def test_match_path_no_params_matches_with_empty_dict():
     assert match_path("/health", "/health") == {}


def test_match_path_different_static_segment():
    assert match_path("/users/{id}", "/orders/1") is None


def test_match_path_extra_prefix_does_not_match():
    assert match_path("/users/{id}", "/api/v1/users/456") is None


def test_match_path_missing_param_does_not_match():
    assert match_path("/users/{id}", "/users") is None


def test_match_path_too_many_segments_does_not_match():
    assert match_path("/users/{id}", "/users/1/extra") is None


def test_match_path_request_without_leading_slash():
  
    assert match_path("/users/{user_id}", "users/1") == {"user_id": "1"}
    assert match_path("/users/{user_id}", "users/1") == match_path("/users/{user_id}", "/users/1")


def test_fill_path_single_param():
    assert fill_path("/customers/{user_id}", {"user_id": "1"}) == "/customers/1"


def test_fill_path_integer_value():
    assert fill_path("/customers/{id}", {"id": 1}) == "/customers/1"


def test_fill_path_param_in_middle():
    assert fill_path("/users/{id}/orders", {"id": "5"}) == "/users/5/orders"


def test_fill_path_two_params():
    assert fill_path("/users/{uid}/orders/{oid}", {"uid": "5", "oid": "9"}) == "/users/5/orders/9"


def test_fill_path_no_params():
    assert fill_path("/health", {}) == "/health"


def test_fill_path_missing_key_raises():
    with pytest.raises(KeyError):
        fill_path("/customers/{user_id}", {"id": "1"})


 
def test_match_then_fill_renames_endpoint():
    params = match_path("/users/{user_id}", "/users/42")
    assert fill_path("/customers/{user_id}", params) == "/customers/42"


def test_has_path_tells_null_apart_from_missing():
    assert has_path({"a": None}, "a") is True
    assert get_path({"a": None}, "a") is None
    assert has_path({}, "a") is False


def test_has_path_nested_and_falsy():
    assert has_path({"a": {"b": {"c": 0}}}, "a.b.c") is True
    assert has_path({"a": {"b": None}}, "a.b") is True
    assert has_path({"a": {"b": 1}}, "a.c") is False


def test_has_path_through_non_dict():
    assert has_path({"customer": "Anna"}, "customer.fullName") is False
    assert has_path({"customer": None}, "customer.fullName") is False
