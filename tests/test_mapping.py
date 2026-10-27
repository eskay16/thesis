from heal.mapping import load_mapping

YAML_TEXT = """
provider: customer-service
consumer_version: 1
provider_version: 2
target_url: http://127.0.0.1:8002
endpoints:
  - method: GET
    old_path: /users/{user_id}
    new_path: /customers/{user_id}
    response_mappings:
      - old: customer_name
        new: customer.fullName
"""


def test_load_mapping_reads_top_level_fields(tmp_path):
    file = tmp_path / "m.yaml"
    file.write_text(YAML_TEXT)
    data = load_mapping(file)
    assert data["provider"] == "customer-service"
    assert data["target_url"] == "http://127.0.0.1:8002"


def test_load_mapping_endpoints_is_a_list(tmp_path):
    file = tmp_path / "m.yaml"
    file.write_text(YAML_TEXT)
    endpoints = load_mapping(file)["endpoints"]
    assert isinstance(endpoints, list)
    assert endpoints[0]["old_path"] == "/users/{user_id}"
    assert endpoints[0]["response_mappings"][0] == {"old": "customer_name", "new": "customer.fullName"}


def test_real_mapping_file_loads():
    data = load_mapping("mappings/customer_v1_v2.yaml")
    assert len(data["endpoints"]) >= 1
