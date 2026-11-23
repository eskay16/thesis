import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import proxy.main as proxy_main
from heal.monitor import Contract, ResponseRecorder

ROOT = Path(__file__).resolve().parent.parent
V1_SPEC = json.loads((ROOT / "specs" / "v1.json").read_text())
V1_ANNA = {"id": 1, "customer_name": "Anna Smith", "amount": 99.9}
V2_ANNA = {"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}

MAPPING = """target_url: {target}
endpoints:
  - method: GET
    old_path: /users/{{user_id}}
    new_path: /customers/{{customer_id}}
    path_params:
      user_id: customer_id
    response_mappings:
      - old: id
        new: id
      - old: customer_name
        new: customer.fullName
      - old: amount
        new: totalAmount
"""


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(proxy_main, "MAPPING_FILE", {"target_url": proxy_main.TARGET_URL, "endpoints": []})
    monkeypatch.setattr(proxy_main, "TARGET_URL", proxy_main.TARGET_URL)
    monkeypatch.setattr(proxy_main, "YAML_PATH", tmp_path / "active.yaml")
    monkeypatch.setattr(proxy_main, "RECORDER", None)
    return TestClient(proxy_main.app)

def provider(monkeypatch, routes):
    def handler(request):
        path = str(request.url)[len(proxy_main.TARGET_URL):].split("?", 1)[0]
        return routes.get(path, httpx.Response(404, json={"detail": "Not Found"}))

    shared = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(proxy_main.app.state, "client", shared, raising=False)

def test_reload_activates_the_new_mapping_without_a_restart(monkeypatch, client):
    provider(monkeypatch, {"/customers/1": httpx.Response(200, json=V2_ANNA)})
    assert client.get("/users/1").status_code == 404

    proxy_main.YAML_PATH.write_text(MAPPING.format(target=proxy_main.TARGET_URL))
    response = client.post("/_heal/reload")
    assert response.status_code == 200
    assert response.json()["active_endpoints"] == ["GET /users/{user_id} -> /customers/{customer_id}"]
    assert client.get("/users/1").json() == V1_ANNA

def test_broken_mapping_file_keeps_the_old_mapping(monkeypatch, client):
    provider(monkeypatch, {"/customers/1": httpx.Response(200, json=V2_ANNA)})
    proxy_main.YAML_PATH.write_text(MAPPING.format(target=proxy_main.TARGET_URL))
    client.post("/_heal/reload")

    proxy_main.YAML_PATH.write_text("endpoints: [unclosed")
    assert client.post("/_heal/reload").status_code == 400
    assert client.get("/users/1").json() == V1_ANNA

def test_mapping_without_target_url_is_refused(monkeypatch, client):
    monkeypatch.delenv("HEAL_TARGET_URL", raising=False)
    proxy_main.YAML_PATH.write_text("endpoints: []\n")
    assert client.post("/_heal/reload").status_code == 400

def test_missing_mapping_file_is_an_empty_mapping_when_the_target_is_configured(monkeypatch, client):
    monkeypatch.setenv("HEAL_TARGET_URL", "http://provider")
    assert proxy_main.read_mapping(proxy_main.YAML_PATH) == {"target_url": "http://provider", "endpoints": []}

def test_target_url_from_the_environment_overrides_the_file(monkeypatch, client):
    monkeypatch.setenv("HEAL_TARGET_URL", "http://provider")
    proxy_main.YAML_PATH.write_text("target_url: http://elsewhere\nendpoints: []\n")
    assert proxy_main.read_mapping(proxy_main.YAML_PATH)["target_url"] == "http://provider"

def test_no_samples_when_recording_is_off(client):
    assert client.get("/_heal/samples").json() == {}

def test_pass_through_responses_that_match_the_contract_are_remembered(monkeypatch, client):
    monkeypatch.setattr(proxy_main, "RECORDER", ResponseRecorder(Contract(V1_SPEC)))
    provider(monkeypatch, {
        "/users/1": httpx.Response(200, json=V1_ANNA),
        "/users/2": httpx.Response(200, json={"id": 2, "customer": {"fullName": "John Doe"}}),
    })
    assert client.get("/users/1").json() == V1_ANNA
    client.get("/users/2")
    client.get("/users/3")
    assert client.get("/_heal/samples").json() == {
        "GET /users/{user_id}": [{"params": {"user_id": "1"}, "body": V1_ANNA}]}

def test_repaired_responses_are_remembered_in_the_old_shape(monkeypatch, client):
    monkeypatch.setattr(proxy_main, "RECORDER", ResponseRecorder(Contract(V1_SPEC)))
    provider(monkeypatch, {"/customers/1": httpx.Response(200, json=V2_ANNA)})
    proxy_main.YAML_PATH.write_text(MAPPING.format(target=proxy_main.TARGET_URL))
    client.post("/_heal/reload")
    client.get("/users/1")
    assert client.get("/_heal/samples").json()["GET /users/{user_id}"][0]["body"] == V1_ANNA

def test_non_json_pass_through_is_returned_unchanged_and_not_remembered(monkeypatch, client):
    monkeypatch.setattr(proxy_main, "RECORDER", ResponseRecorder(Contract(V1_SPEC)))
    provider(monkeypatch, {"/users/1": httpx.Response(200, text="hello")})
    assert client.get("/users/1").text == "hello"
    assert client.get("/_heal/samples").json() == {}

def test_pass_through_body_of_a_non_contract_path_is_not_parsed(monkeypatch, client):
    monkeypatch.setattr(proxy_main, "RECORDER", ResponseRecorder(Contract(V1_SPEC)))
    provider(monkeypatch, {"/customers/1": httpx.Response(200, json=V2_ANNA)})

    def no_parsing(response):
        raise AssertionError("a pass-through body was parsed for a path outside the contract")

    monkeypatch.setattr(proxy_main, "_json_or_none", no_parsing)
    assert client.get("/customers/1").json() == V2_ANNA
