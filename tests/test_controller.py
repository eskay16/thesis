import json
from pathlib import Path

import httpx
import pytest
import yaml

from heal.controller import Controller, affected_endpoints, spec_hash
from heal.detect import diff_specs

ROOT = Path(__file__).resolve().parent.parent
V1_SPEC = json.loads((ROOT / "specs" / "v1.json").read_text())
V2_SPEC = json.loads((ROOT / "specs" / "v2.json").read_text())

PROVIDER = "http://provider"
PROXY = "http://proxy"

V1_USERS = {
    1: {"id": 1, "customer_name": "Anna Smith", "amount": 99.9},
    2: {"id": 2, "customer_name": "John Doe", "amount": 250.0},
    3: {"id": 3, "customer_name": "Maria Garcia", "amount": 0.0},
}


def v2_of(user):
    return {"id": user["id"], "customer": {"fullName": user["customer_name"]}, "totalAmount": user["amount"]}

class World:

    def __init__(self, spec):
        self.spec = spec
        self.customers = {i: v2_of(u) for i, u in V1_USERS.items()}
        self.samples = {}
        self.reload_status = 200
        self.reloads = 0
        self.spec_down = False

    def remember_v1_traffic(self, ids=(1, 2, 3)):
        self.samples = {"GET /users/{user_id}": [{"params": {"user_id": str(i)}, "body": V1_USERS[i]} for i in ids]}

    def __call__(self, request):
        url = str(request.url)
        if url == PROVIDER + "/openapi.json":
            if self.spec_down:
                raise httpx.ConnectError("refused", request=request)
            return httpx.Response(200, json=self.spec)
        if url.startswith(PROVIDER + "/customers/"):
            customer = self.customers.get(int(url.rsplit("/", 1)[1]))
            return httpx.Response(200, json=customer) if customer else httpx.Response(404, json={})
        if url == PROXY + "/_heal/samples":
            return httpx.Response(200, json=self.samples)
        if url == PROXY + "/_heal/reload" and request.method == "POST":
            self.reloads += 1
            return httpx.Response(self.reload_status, json={"active_endpoints": ["GET /users/{user_id} -> ..."]})
        return httpx.Response(404, json={})

@pytest.fixture
def make(tmp_path):
    def make(spec, **kwargs):
        world = World(spec)
        client = httpx.Client(transport=httpx.MockTransport(world))
        controller = Controller(V1_SPEC, PROVIDER, PROXY, tmp_path / "active.yaml", client=client, log=None, **kwargs)
        return world, controller
    return make

def events(controller):
    lines = (controller.state_dir / "events.jsonl").read_text().splitlines()
    return [json.loads(line)["event"] for line in lines]

def active_mapping(controller):
    return yaml.safe_load(controller.mapping_path.read_text())

def test_affected_endpoints_of_the_v1_v2_change():
    assert affected_endpoints(diff_specs(V1_SPEC, V2_SPEC)) == ["GET /users/{user_id}"]
    assert affected_endpoints(diff_specs(V1_SPEC, V1_SPEC)) == []

def test_unchanged_provider_gives_an_empty_pass_through_mapping(make):
    world, controller = make(V1_SPEC)
    assert controller.poll() == "pass_through"
    assert active_mapping(controller)["endpoints"] == []
    assert active_mapping(controller)["target_url"] == PROVIDER
    assert world.reloads == 1

def test_v2_is_repaired_with_values_remembered_before_the_change(make):
    world, controller = make(V2_SPEC)
    world.remember_v1_traffic()
    assert controller.poll() == "repaired"
    [entry] = active_mapping(controller)["endpoints"]
    assert entry["old_path"] == "/users/{user_id}"
    assert entry["new_path"] == "/customers/{customer_id}"
    assert {(m["old"], m["new"]) for m in entry["response_mappings"]} == {
        ("id", "id"), ("customer_name", "customer.fullName"), ("amount", "totalAmount")}
    assert set(entry["validation"].values()) == {"confirmed"}
    assert world.reloads == 1
    assert events(controller) == ["change_detected", "breaking_change", "validated", "activated"]

def test_every_activated_version_is_kept(make):
    world, controller = make(V1_SPEC)
    world.remember_v1_traffic()
    controller.poll()
    world.spec = V2_SPEC
    controller.poll()
    versions = sorted(p.name for p in (controller.state_dir / "versions").iterdir())
    assert versions == [f"v001_{spec_hash(V1_SPEC)}.yaml", f"v002_{spec_hash(V2_SPEC)}.yaml"]
    assert active_mapping(controller)["healing"]["version"] == 2

def test_without_remembered_values_nothing_is_activated(make):
    world, controller = make(V2_SPEC)
    assert controller.poll() == "escalated"
    assert not controller.mapping_path.exists()
    assert world.reloads == 0
    assert (controller.state_dir / "candidates" / f"{spec_hash(V2_SPEC)}.yaml").exists()

def test_one_remembered_entity_is_not_enough(make):
    world, controller = make(V2_SPEC)
    world.remember_v1_traffic(ids=(1,))
    assert controller.poll() == "escalated"
    assert world.reloads == 0

def test_contradicted_field_is_dropped_and_escalated(make):
    world, controller = make(V2_SPEC)
    world.remember_v1_traffic()
    for customer in world.customers.values():
        customer["totalAmount"] += 1
    assert controller.poll() == "repaired"
    [entry] = active_mapping(controller)["endpoints"]
    assert [m["old"] for m in entry["response_mappings"]] == ["id", "customer_name"]
    assert events(controller)[-1] == "escalated"

def test_same_spec_is_handled_once(make):
    world, controller = make(V2_SPEC)
    world.remember_v1_traffic()
    controller.poll()
    assert controller.poll() == "unchanged"
    assert world.reloads == 1

def test_unreachable_spec_changes_nothing(make):
    world, controller = make(V2_SPEC)
    world.spec_down = True
    assert controller.poll() == "spec_unreachable"
    assert controller.handled_hash is None
    assert not controller.mapping_path.exists()

def test_failed_reload_is_retried_at_the_next_poll(make):
    world, controller = make(V2_SPEC)
    world.remember_v1_traffic()
    world.reload_status = 500
    assert controller.poll() == "reload_failed"
    world.reload_status = 200
    assert controller.poll() == "repaired"
    assert world.reloads == 2

def test_generator_crash_is_escalated(make):
    def broken(old_spec, new_spec, metadata=None):
        raise RuntimeError("boom")

    world, controller = make(V2_SPEC, generator=broken)
    world.remember_v1_traffic()
    assert controller.poll() == "escalated"
    assert world.reloads == 0

def test_mapping_file_is_never_half_written(make):
    world, controller = make(V2_SPEC)
    world.remember_v1_traffic()
    controller.poll()
    assert not any(p.name.endswith(".tmp") for p in controller.mapping_path.parent.iterdir())
