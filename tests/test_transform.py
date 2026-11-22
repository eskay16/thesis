from heal.transform import transform

MAPPING = [
    {"old": "id", "new": "id"},
    {"old": "customer_name", "new": "customer.fullName"},
    {"old": "amount", "new": "totalAmount"},
]

V2_ANNA = {"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}
V1_ANNA = {"id": 1, "customer_name": "Anna Smith", "amount": 99.9}


def test_transform_v2_to_v1():
    assert transform(V2_ANNA, MAPPING) == V1_ANNA


def test_transform_keeps_zero_value():
    v2 = {"id": 3, "customer": {"fullName": "Maria Garcia"}, "totalAmount": 0.0}
    assert transform(v2, MAPPING)["amount"] == 0.0


def test_transform_missing_field_becomes_none():
    v2 = {"id": 1, "totalAmount": 99.9}
    result = transform(v2, MAPPING)
    assert "customer_name" in result
    assert result["customer_name"] is None


def test_transform_can_write_nested_old_paths():
    mapping = [{"old": "customer.name", "new": "fullName"}]
    assert transform({"fullName": "Anna"}, mapping) == {"customer": {"name": "Anna"}}


def test_transform_empty_mapping_gives_empty_result():
    assert transform(V2_ANNA, []) == {}


def test_transform_does_not_change_input():
    v2 = {"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}
    transform(v2, MAPPING)
    assert v2 == {"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}


def test_missing_field_is_logged_but_null_is_not(caplog):
    mapping = [{"old": "customer_name", "new": "customer.fullName"}, {"old": "amount", "new": "totalAmount"}]
    with caplog.at_level("WARNING", logger="heal.transform"):
        result = transform({"customer": {"fullName": None}}, mapping)
    assert result == {"customer_name": None, "amount": None}
    messages = [r.getMessage() for r in caplog.records]
    assert messages == ["totalAmount is missing from the provider's response"]
