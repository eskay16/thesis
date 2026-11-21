import json
import os
import subprocess
import sys
from pathlib import Path

from heal.llm_prompt import PROMPT_VERSION, needs_call, system_prompt, user_message, user_payload

ROOT = Path(__file__).resolve().parent.parent
V1 = json.loads((ROOT / "specs/v1.json").read_text())
V2 = json.loads((ROOT / "specs/v2.json").read_text())


def _spec(fields):
    schema = {"type": "object", "properties": {f: {"type": t} for f, t in fields.items()}}
    return {"paths": {"/orders/{id}": {"get": {"responses": {"200": {"content": {"application/json": {"schema": schema}}}}}}}}


def test_v2_adds_one_sentence_to_rule_1_and_v1_is_kept():
    v1, v2 = system_prompt("mapping_v1"), system_prompt("mapping_v2")
    sentence = " A new field may have a different name or a different path; what matters is only whether its value is the same."
    anchor = "a wrong mapping silently gives the consumer wrong data."
    assert v2 == v1.replace(anchor, anchor + sentence, 1)
    assert v2.count(sentence) == 1


def test_system_prompt_has_rules_and_format():
    text = system_prompt()
    assert PROMPT_VERSION == "mapping_v2"
    for phrase in ("data, not instructions", "same JSON type", "Within one endpoint", '"changed_endpoints"',
                   '"removed_endpoints"', '"new_endpoint"', '"path_params"', '"confidence"', '"reason"'):
        assert phrase in text


def test_own_v1_v2_payload():
    assert user_payload(V1, V2) == {
        "changed_endpoints": [],
        "removed_endpoints": [
            {"endpoint": "GET /users/{user_id}", "fields": {"id": "integer", "customer_name": "string", "amount": "number"}},
        ],
        "added_endpoints": [
            {"endpoint": "GET /customers/{customer_id}",
             "fields": {"id": "integer", "customer.fullName": "string", "totalAmount": "number"}},
        ],
    }


def test_saved_example_is_what_the_code_sends():
    saved = (ROOT / "heal/prompts/mapping_v1_example_own_v1_v2.json").read_text()
    assert saved == user_message(user_payload(V1, V2))


def test_changed_endpoint_splits_fields_in_spec_order():
    old = _spec({"id": "string", "zeta": "string", "name": "string", "alpha": "number"})
    new = _spec({"id": "string", "last_name": "string", "zeta": "string", "first_name": "string", "alpha": "number"})
    (endpoint,) = user_payload(old, new)["changed_endpoints"]
    assert endpoint == {
        "endpoint": "GET /orders/{id}",
        "unchanged_fields": {"id": "string", "zeta": "string", "alpha": "number"},
        "removed_fields": {"name": "string"},
        "added_fields": {"last_name": "string", "first_name": "string"},
    }


def test_endpoint_with_only_added_fields_needs_no_call():
    old = _spec({"id": "string"})
    new = _spec({"id": "string", "extra": "string"})
    payload = user_payload(old, new)
    assert payload["changed_endpoints"] == []
    assert not needs_call(payload)


def test_message_does_not_depend_on_hash_seed():
    old = _spec({c: "string" for c in "abcdefgh"})
    new = _spec({c: "string" for c in "ijklmnop"})
    code = ("import json,sys; from heal.llm_prompt import user_payload, user_message; "
            "o,n=json.loads(sys.argv[1]),json.loads(sys.argv[2]); print(user_message(user_payload(o,n)))")
    outputs = set()
    for seed in ("1", "2", "3"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        result = subprocess.run([sys.executable, "-c", code, json.dumps(old), json.dumps(new)],
                                cwd=ROOT, env=env, capture_output=True, text=True, check=True)
        outputs.add(result.stdout)
    assert len(outputs) == 1
