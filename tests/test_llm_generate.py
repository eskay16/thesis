import json
from pathlib import Path

import pytest
import yaml

import heal.llm_generate as L
from benchmark.evaluate import ERROR, results_markdown, run
from benchmark.mutate import build
from heal.llm_prompt import user_payload

ROOT = Path(__file__).resolve().parent.parent
V1 = json.loads((ROOT / "specs/v1.json").read_text())
V2 = json.loads((ROOT / "specs/v2.json").read_text())
SECRET = "test-key-not-real"

GOOD_V1_V2 = {
    "changed_endpoints": [],
    "removed_endpoints": [{
        "endpoint": "GET /users/{user_id}",
        "new_endpoint": "GET /customers/{customer_id}",
        "path_params": {"user_id": "customer_id"},
        "confidence": 0.9,
        "reason": "same resource",
        "fields": [
            {"old": "id", "new": "id", "confidence": 0.99, "reason": "same"},
            {"old": "customer_name", "new": "customer.fullName", "confidence": 0.85, "reason": "moved"},
            {"old": "amount", "new": "totalAmount", "confidence": 0.85, "reason": "prefixed"},
        ],
    }],
}


class FakeResponse:
    def __init__(self, status_code, body=None, headers=None):
        self.status_code = status_code
        self._body = body if body is not None else {}
        self.headers = headers or {}
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


def ok(answer, usage=None):
    content = answer if isinstance(answer, str) else json.dumps(answer)
    return FakeResponse(200, {"choices": [{"message": {"content": content}}], "usage": usage or {"total_tokens": 1234}})


class FakePost:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, headers, body):
        self.calls.append((url, headers, body))
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def llm_env(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "ENV_FILE", tmp_path / "missing.env")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.invalid/openai/v1/")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setenv("LLM_API_KEY", SECRET)
    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
    monkeypatch.delenv("LLM_PROMPT_VERSION", raising=False)
    return tmp_path


def _spec(path, fields, method="get"):
    schema = {"type": "object", "properties": {f: {"type": t} for f, t in fields.items()}}
    return {path: {method: {"responses": {"200": {"content": {"application/json": {"schema": schema}}}}}}}


def _specs(*parts):
    paths = {}
    for part in parts:
        paths.update(part)
    return {"paths": paths}


def _interpret(old, new, answer, type_check=True):
    payload = user_payload(old, new)
    from heal.detect import extract_endpoints
    return L.interpret(payload, json.dumps(answer), extract_endpoints(old), type_check)


def test_own_v1_v2_matches_the_hand_written_mapping():
    post = FakePost(ok(GOOD_V1_V2))
    doc = L.generate_mapping(V1, V2, post=post, sleep=lambda s: None)
    (entry,) = doc["endpoints"]
    hand = yaml.safe_load((ROOT / "mappings/customer_v1_v2.yaml").read_text())["endpoints"][0]
    assert [{"old": m["old"], "new": m["new"]} for m in entry["response_mappings"]] == hand["response_mappings"]
    assert entry["new_path"] == "/customers/{customer_id}"
    assert entry["path_params"] == {"user_id": "customer_id"}
    assert entry["confidence"] == 0.9
    assert doc["llm"]["called"] and doc["llm"]["usage"] == {"total_tokens": 1234}
    url, headers, body = post.calls[0]
    assert url == "https://example.invalid/openai/v1/chat/completions"
    assert headers["Authorization"] == f"Bearer {SECRET}"
    assert body["temperature"] == 0 and body["response_format"] == {"type": "json_object"}
    assert body["reasoning_effort"] == "low" and body["model"] == "openai/gpt-oss-120b"


def test_second_run_comes_from_the_cache(llm_env):
    first = FakePost(ok(GOOD_V1_V2))
    L.generate_mapping(V1, V2, post=first, sleep=lambda s: None)
    second = FakePost()
    doc = L.generate_mapping(V1, V2, post=second, sleep=lambda s: None)
    assert second.calls == []
    assert doc["endpoints"][0]["new_path"] == "/customers/{customer_id}"
    (cached,) = list((llm_env / "cache").glob("*.json"))
    text = cached.read_text()
    assert SECRET not in text
    record = json.loads(text)
    assert record["request"]["prompt_version"] == "mapping_v2"
    assert record["request"]["messages"][1]["role"] == "user"


def test_cache_key_depends_on_model_effort_and_prompt_version():
    config = L.settings()
    messages = [{"role": "user", "content": "x"}]
    base = L.cache_key(L.request_body(config, messages), "mapping_v2")[0]
    assert base == L.cache_key(L.request_body(config, messages), "mapping_v2")[0]
    assert base != L.cache_key(L.request_body({**config, "reasoning_effort": "medium"}, messages), "mapping_v2")[0]
    assert base != L.cache_key(L.request_body({**config, "model": "gemini-x"}, messages), "mapping_v2")[0]
    assert base != L.cache_key(L.request_body(config, messages), "mapping_v1")[0]


def test_prompt_version_can_be_chosen_to_rescore_v1(monkeypatch):
    post = FakePost(ok(GOOD_V1_V2), ok(GOOD_V1_V2))
    doc = L.generate_mapping(V1, V2, post=post, sleep=lambda s: None)
    assert doc["llm"]["prompt_version"] == "mapping_v2"
    monkeypatch.setenv("LLM_PROMPT_VERSION", "mapping_v1")
    doc = L.generate_mapping(V1, V2, post=post, sleep=lambda s: None)
    assert doc["llm"]["prompt_version"] == "mapping_v1"
    v2_system = post.calls[0][2]["messages"][0]["content"]
    v1_system = post.calls[1][2]["messages"][0]["content"]
    assert "different path" in v2_system and "different path" not in v1_system


def test_429_waits_for_retry_after_and_retries():
    waits = []
    post = FakePost(FakeResponse(429, headers={"retry-after": "3"}), ok(GOOD_V1_V2))
    L.generate_mapping(V1, V2, post=post, sleep=waits.append)
    assert waits == [3.0]
    assert len(post.calls) == 2


def test_429_without_header_backs_off():
    waits = []
    post = FakePost(FakeResponse(429), FakeResponse(429), ok(GOOD_V1_V2))
    L.generate_mapping(V1, V2, post=post, sleep=waits.append)
    assert waits == [1.0, 2.0]


def test_long_rate_limit_stops_the_run_and_caches_nothing(llm_env):
    post = FakePost(FakeResponse(429, headers={"retry-after": "3600"}))
    with pytest.raises(L.RunStopped) as stopped:
        L.generate_mapping(V1, V2, post=post, sleep=lambda s: None)
    assert stopped.value.abort_run
    assert not list((llm_env / "cache").glob("*.json"))


def test_server_errors_are_retried_then_stop_the_run(llm_env, monkeypatch):
    post = FakePost(FakeResponse(503), ok(GOOD_V1_V2))
    L.generate_mapping(V1, V2, post=post, sleep=lambda s: None)
    assert len(post.calls) == 2
    monkeypatch.setenv("LLM_CACHE_DIR", str(llm_env / "empty_cache"))
    failing = FakePost(*[FakeResponse(502)] * 5)
    with pytest.raises(L.RunStopped):
        L.generate_mapping(V1, V2, post=failing, sleep=lambda s: None)


def test_auth_error_stops_the_run():
    with pytest.raises(L.RunStopped):
        L.generate_mapping(V1, V2, post=FakePost(FakeResponse(401, {"error": {"message": "bad key"}})),
                           sleep=lambda s: None)


def test_json_validate_failed_is_cached_and_is_an_invalid_answer(llm_env):
    rejected = FakeResponse(400, {"error": {"code": "json_validate_failed", "failed_generation": "{oops"}})
    with pytest.raises(L.InvalidAnswer):
        L.generate_mapping(V1, V2, post=FakePost(rejected), sleep=lambda s: None)
    with pytest.raises(L.InvalidAnswer):
        L.generate_mapping(V1, V2, post=FakePost(), sleep=lambda s: None)
    assert len(list((llm_env / "cache").glob("*.json"))) == 1


def test_request_too_large_is_an_error_of_the_case():
    with pytest.raises(L.RequestTooLarge) as e:
        L.generate_mapping(V1, V2, post=FakePost(FakeResponse(413, {"error": {"message": "too large"}})),
                           sleep=lambda s: None)
    assert e.value.reason == "request_too_large"


def test_missing_settings_stop_the_run(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY")
    with pytest.raises(L.RunStopped):
        L.generate_mapping(V1, V2, post=FakePost(), sleep=lambda s: None)


def test_env_file_is_read_without_overriding_the_environment(tmp_path, monkeypatch):
    env = tmp_path / "x.env"
    env.write_text("# comment\nLLM_MODEL=other\nLLM_REASONING_EFFORT='medium'\n")
    monkeypatch.setattr(L, "ENV_FILE", env)
    config = L.settings()
    assert config["model"] == "openai/gpt-oss-120b"
    assert config["reasoning_effort"] == "medium"


def test_no_call_when_nothing_needs_deciding(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY")
    same = _specs(_spec("/a", {"id": "string"}))
    post = FakePost()
    doc = L.generate_mapping(same, same, post=post)
    assert post.calls == [] and doc["endpoints"] == [] and doc["llm"]["called"] is False


OLD = _specs(_spec("/orders/{id}", {"id": "string", "name": "string", "amount": "number", "zip": "string"}))
NEW = _specs(_spec("/orders/{id}", {"id": "string", "first_name": "string", "last_name": "string",
                                    "totalAmount": "number", "postal_code": "string"}))


def _changed(*fields, endpoint="GET /orders/{id}"):
    return {"changed_endpoints": [{"endpoint": endpoint, "fields": list(fields)}], "removed_endpoints": []}


def _f(old, new, confidence=0.9, reason="r"):
    return {"old": old, "new": new, "confidence": confidence, "reason": reason}


def _mappings(entries):
    return {m["old"]: m["new"] for e in entries for m in e["response_mappings"]}


def _unresolved(entries):
    return {u["old"]: u["reason"] for e in entries for u in e.get("unresolved", [])}


def test_valid_changed_endpoint_answer_adds_identity_mappings():
    entries, _, _, counts = _interpret(OLD, NEW, _changed(_f("name", None), _f("amount", "totalAmount"),
                                                          _f("zip", None)))
    assert _mappings(entries) == {"id": "id", "amount": "totalAmount"}
    assert _unresolved(entries) == {"name": "llm_refused", "zip": "llm_refused"}
    assert sum(counts.values()) == 0
    assert [m["old"] for m in entries[0]["response_mappings"]] == ["id", "amount"]


def test_hallucinated_field_is_dropped_and_counted():
    entries, _, _, counts = _interpret(OLD, NEW, _changed(_f("amount", "grandTotal"), _f("ghost", "id"),
                                                          _f("name", None), _f("zip", None)))
    assert "amount" not in _mappings(entries)
    assert _unresolved(entries)["amount"] == "hallucination"
    assert counts["hallucination"] == 2


def test_unchanged_field_as_target_is_an_invalid_target_and_deciding_it_is_not_asked():
    entries, _, _, counts = _interpret(OLD, NEW, _changed(_f("name", "id"), _f("id", "id"), _f("amount", None),
                                                          _f("zip", None)))
    assert _unresolved(entries)["name"] == "invalid_target"
    assert counts["invalid_target"] == 1 and counts["not_asked"] == 1


def test_type_mismatch_is_dropped_or_kept_without_the_type_check():
    answer = _changed(_f("amount", "postal_code"), _f("name", None), _f("zip", None))
    entries, _, _, counts = _interpret(OLD, NEW, answer)
    assert _unresolved(entries)["amount"] == "type_mismatch" and counts["type_mismatch"] == 1
    entries, _, _, counts = _interpret(OLD, NEW, answer, type_check=False)
    assert _mappings(entries)["amount"] == "postal_code" and counts["type_mismatch"] == 1


def test_new_field_used_twice_drops_both():
    entries, _, _, counts = _interpret(OLD, NEW, _changed(_f("name", "last_name"), _f("zip", "last_name"),
                                                          _f("amount", "totalAmount")))
    assert _unresolved(entries) == {"name": "duplicate_target", "zip": "duplicate_target"}
    assert counts["duplicate_target"] == 2
    assert _mappings(entries)["amount"] == "totalAmount"


def test_conflicting_decisions_are_refused_and_identical_repeats_accepted():
    answer = _changed(_f("name", "first_name"), _f("name", "last_name"), _f("amount", "totalAmount"),
                      _f("amount", "totalAmount"), _f("zip", None))
    entries, _, _, counts = _interpret(OLD, NEW, answer)
    assert _unresolved(entries)["name"] == "conflicting" and counts["conflicting"] == 1
    assert _mappings(entries)["amount"] == "totalAmount"


def test_conflict_across_repeated_endpoint_entries():
    answer = {"changed_endpoints": [
        {"endpoint": "GET /orders/{id}", "fields": [_f("name", "first_name"), _f("amount", None), _f("zip", None)]},
        {"endpoint": "GET /orders/{id}", "fields": [_f("name", "last_name")]},
    ], "removed_endpoints": []}
    entries, _, _, counts = _interpret(OLD, NEW, answer)
    assert _unresolved(entries)["name"] == "conflicting"


def test_omitted_fields_and_endpoints():
    entries, _, _, counts = _interpret(OLD, NEW, _changed(_f("amount", "totalAmount")))
    assert _unresolved(entries) == {"name": "omitted", "zip": "omitted"} and counts["omitted"] == 2
    entries, _, _, counts = _interpret(OLD, NEW, {"changed_endpoints": [], "removed_endpoints": []})
    assert _mappings(entries) == {"id": "id"} and counts["omitted"] == 3


def test_lowercase_method_is_normalised_and_counted():
    entries, _, _, counts = _interpret(OLD, NEW, _changed(_f("amount", "totalAmount"), _f("name", None),
                                                          _f("zip", None), endpoint="get /orders/{id}"))
    assert _mappings(entries)["amount"] == "totalAmount" and counts["method_normalised"] == 1


@pytest.mark.parametrize("given, expected, clamped", [("0.9", 0.9, 0), (1.4, 1.0, 1), (-2, 0.0, 1)])
def test_confidence_is_parsed_and_clamped(given, expected, clamped):
    entries, _, _, counts = _interpret(OLD, NEW, _changed(_f("amount", "totalAmount", given), _f("name", None),
                                                          _f("zip", None)))
    (mapping,) = [m for m in entries[0]["response_mappings"] if m["old"] == "amount"]
    assert mapping["confidence"] == expected and counts["confidence_clamped"] == clamped


@pytest.mark.parametrize("given", ["high", None, True, float("nan")])
def test_unusable_confidence_refuses_the_mapping(given):
    entries, _, _, counts = _interpret(OLD, NEW, _changed(_f("amount", "totalAmount", given), _f("name", None),
                                                          _f("zip", None)))
    assert _unresolved(entries)["amount"] == "invalid_confidence" and counts["invalid_confidence"] == 1


@pytest.mark.parametrize("text", ["not json", "[1, 2]", '{"changed_endpoints": {"a": 1}}',
                                  '{"changed_endpoints": [{"endpoint": "GET /orders/{id}", "fields": "x"}]}',
                                  '{"changed_endpoints": [{"endpoint": "GET /orders/{id}", "fields": [{"old": 1}]}]}'])
def test_invalid_structure_is_an_invalid_answer(text):
    from heal.detect import extract_endpoints
    with pytest.raises(L.InvalidAnswer):
        L.interpret(user_payload(OLD, NEW), text, extract_endpoints(OLD))


RENAMED_OLD = _specs(_spec("/users/{user_id}", {"id": "integer", "name": "string"}),
                     _spec("/teams/{team_id}", {"id": "integer", "label": "string"}))
RENAMED_NEW = _specs(_spec("/customers/{customer_id}", {"id": "integer", "name": "string"}),
                     _spec("/groups/{group_id}", {"id": "integer", "label": "string"}),
                     _spec("/things/{thing_id}", {"id": "integer", "name": "string"}, method="post"))


def _pair(old, new, params, fields=None, confidence=0.9):
    return {"endpoint": old, "new_endpoint": new, "path_params": params, "confidence": confidence, "reason": "r",
            "fields": fields if fields is not None else [_f("id", "id"), _f("name", "name")]}


def _removed(*items):
    return {"changed_endpoints": [], "removed_endpoints": list(items)}


TEAMS_OK = _pair("GET /teams/{team_id}", "GET /groups/{group_id}", {"team_id": "group_id"},
                 [_f("id", "id"), _f("label", "label")])


def test_pairing_with_braces_in_path_params_is_accepted():
    answer = _removed(_pair("GET /users/{user_id}", "GET /customers/{customer_id}", {"{user_id}": "{customer_id}"}),
                      TEAMS_OK)
    entries, unpaired, unpaired_added, counts = _interpret(RENAMED_OLD, RENAMED_NEW, answer)
    assert {(e["old_path"], e["new_path"]) for e in entries} == {
        ("/users/{user_id}", "/customers/{customer_id}"), ("/teams/{team_id}", "/groups/{group_id}")}
    assert unpaired == {} and unpaired_added == ["POST /things/{thing_id}"]


@pytest.mark.parametrize("item, reason", [
    (_pair("GET /users/{user_id}", "GET /clients/{client_id}", {"user_id": "client_id"}), "hallucination"),
    (_pair("GET /users/{user_id}", "POST /things/{thing_id}", {"user_id": "thing_id"}), "method_mismatch"),
    (_pair("GET /users/{user_id}", "GET /customers/{customer_id}", {}), "invalid_path_params"),
    (_pair("GET /users/{user_id}", "GET /customers/{customer_id}", {"user_id": "id"}), "invalid_path_params"),
    (_pair("GET /users/{user_id}", "GET /customers/{customer_id}", {"user_id": "customer_id"}, confidence="x"),
     "invalid_confidence"),
    (_pair("GET /users/{user_id}", None, {}, []), "llm_refused"),
])
def test_pairing_checks(item, reason):
    entries, unpaired, _, counts = _interpret(RENAMED_OLD, RENAMED_NEW, _removed(item, TEAMS_OK))
    assert unpaired == {"GET /users/{user_id}": reason}
    if reason != "llm_refused":
        assert counts[reason] == 1


def test_added_endpoint_paired_twice_unpairs_both():
    answer = _removed(_pair("GET /users/{user_id}", "GET /customers/{customer_id}", {"user_id": "customer_id"}),
                      _pair("GET /teams/{team_id}", "GET /customers/{customer_id}", {"team_id": "customer_id"},
                            [_f("id", "id"), _f("label", "name")]))
    entries, unpaired, _, counts = _interpret(RENAMED_OLD, RENAMED_NEW, answer)
    assert entries == [] and set(unpaired.values()) == {"duplicate_target"} and counts["duplicate_target"] == 2


def test_conflicting_and_omitted_removed_endpoints():
    answer = _removed(_pair("GET /users/{user_id}", "GET /customers/{customer_id}", {"user_id": "customer_id"}),
                      _pair("GET /users/{user_id}", None, {}, []))
    _, unpaired, _, counts = _interpret(RENAMED_OLD, RENAMED_NEW, answer)
    assert unpaired == {"GET /users/{user_id}": "conflicting", "GET /teams/{team_id}": "omitted"}
    assert counts["conflicting"] == 1 and counts["omitted"] == 1


def test_fields_of_a_paired_endpoint_are_checked_too():
    fields = [_f("id", "id"), _f("name", "label")]
    answer = _removed(_pair("GET /users/{user_id}", "GET /customers/{customer_id}", {"user_id": "customer_id"},
                            fields), TEAMS_OK)
    entries, _, _, counts = _interpret(RENAMED_OLD, RENAMED_NEW, answer)
    users = next(e for e in entries if e["old_path"] == "/users/{user_id}")
    assert users["unresolved"] == [{"old": "name", "reason": "invalid_target", "detail": "label"}]


def test_pairing_without_any_mapped_field_is_dropped():
    answer = _removed(_pair("GET /users/{user_id}", "GET /customers/{customer_id}", {"user_id": "customer_id"},
                            [_f("id", None), _f("name", None)]), TEAMS_OK)
    entries, unpaired, unpaired_added, counts = _interpret(RENAMED_OLD, RENAMED_NEW, answer)
    assert unpaired == {"GET /users/{user_id}": "inconsistent_pairing"}
    assert counts["inconsistent_pairing"] == 1
    assert "GET /customers/{customer_id}" in unpaired_added
    assert [e["old_path"] for e in entries] == ["/teams/{team_id}"]
    assert all(e["response_mappings"] for e in entries)


def test_inconsistent_pairing_appears_in_the_generated_yaml():
    answer = {"changed_endpoints": [], "removed_endpoints": [{
        **GOOD_V1_V2["removed_endpoints"][0],
        "fields": [_f("id", None), _f("customer_name", None), _f("amount", None)]}]}
    doc = L.generate_mapping(V1, V2, post=FakePost(ok(answer)), sleep=lambda s: None)
    assert doc["endpoints"] == []
    assert doc["unpaired_endpoints"] == {"removed": ["GET /users/{user_id}"], "added": ["GET /customers/{customer_id}"]}
    assert doc["llm"]["unpaired_reasons"] == {"GET /users/{user_id}": "inconsistent_pairing"}
    assert doc["llm"]["checks"]["inconsistent_pairing"] == 1


def test_unknown_endpoint_in_the_answer_is_counted():
    answer = _removed(_pair("GET /admins/{admin_id}", None, {}, []),
                      _pair("GET /users/{user_id}", None, {}, []), _pair("GET /teams/{team_id}", None, {}, []))
    _, _, _, counts = _interpret(RENAMED_OLD, RENAMED_NEW, answer)
    assert counts["hallucination"] == 1


def _cases(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (base / "own.json").write_text(json.dumps(V1))
    out = tmp_path / "cases"
    build(base, out)
    return out


def test_evaluate_stops_on_a_run_stop_instead_of_counting_errors(tmp_path):
    def stop(old, new):
        raise L.RunStopped("rate limit")

    with pytest.raises(L.RunStopped):
        run(_cases(tmp_path), stop)


def test_evaluate_counts_invalid_answers_as_errors_with_reason(tmp_path):
    def invalid(old, new):
        raise L.InvalidAnswer("not valid JSON")

    rows = run(_cases(tmp_path), invalid)
    assert {(r["outcome"], r["reason"]) for r in rows} == {(ERROR, "invalid_output")}


def test_results_show_checks_tokens_and_settings(tmp_path):
    def fake(old, new):
        return {"endpoints": [], "llm": {"model": "m", "reasoning_effort": "low", "prompt_version": "mapping_v1",
                                         "type_check": True, "checks": {"hallucination": 2},
                                         "usage": {"total_tokens": 100}}}

    rows = run(_cases(tmp_path), fake)
    md = results_markdown(rows)
    assert "## Generator checks" in md and f"| hallucination | {2 * len(rows)} |" in md
    assert f"Tokens used (from the responses, including cached ones): {100 * len(rows)}" in md
    assert '"reasoning_effort": "low"' in md
