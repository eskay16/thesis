import copy
import json
from pathlib import Path

import pytest
import yaml

from benchmark import names as N
from benchmark.evaluate import CORRECT, ERROR, REFUSED, WRONG, results_markdown, run, score_case, split_of
from benchmark.fetch_specs import assess, select
from benchmark.mutate import (
    CHANGE_TYPES,
    ENDPOINT_RENAME,
    FIELD_RELOCATION,
    FIELD_RENAME,
    REFUSE,
    RESPONSE_WRAPPER,
    TRAP_NAME_SPLIT,
    TRAP_TYPE_CHANGE,
    TRAP_UNRELATED,
    build,
    check,
    endpoint_rename,
    field_rename,
    load_base,
    mutations_for,
    name_split_words,
    rename_candidates,
    trap_name_split,
)
from heal.detect import extract_endpoints
from heal.paths import flatten, get_path
from heal.validate import json_kind

ROOT = Path(__file__).resolve().parent.parent
SHOP = json.loads((ROOT / "benchmark/base_specs/fixture_shop.json").read_text())
USER = ("get", "/users/{userId}")
ME = ("get", "/me")


@pytest.fixture
def shop():
    return load_base("shop", copy.deepcopy(SHOP))


@pytest.mark.parametrize("leaf, style, expected", [
    ("amount", "camel", ("prefix", "totalAmount")),
    ("amount", "snake", ("prefix", "total_amount")),
    ("zip", "camel", ("synonym", "postalCode")),
    ("customer_name", "snake", ("case_style", "customerName")),
    ("totalAmount", "camel", ("case_style", "total_amount")),
])
def test_rename_candidates(leaf, style, expected):
    assert expected in rename_candidates(leaf, style)


def test_prefixes_only_for_single_word_fields():
    assert not [v for v, _ in rename_candidates("shipping_fee", "snake") if v == "prefix"]


@pytest.mark.parametrize("leaf, expected", [
    ("name", (("first", "name"), ("last", "name"))),
    ("fullName", (("first", "name"), ("last", "name"))),
    ("customer_name", (("customer", "first", "name"), ("customer", "last", "name"))),
    ("file_name", None),
    ("username", None),
    ("first_name", None),
])
def test_name_split_words(leaf, expected):
    assert name_split_words(leaf) == expected


def test_singular_rename_uses_the_table():
    assert N.singular_rename("orders", "purchases") == ("order", "purchase")
    assert N.singular_rename("categories", "topics") == ("category", "topic")


def test_spec_style_is_detected(shop):
    assert shop.style == N.SNAKE


def test_only_get_endpoints_with_enough_fields_are_used(shop):
    assert USER in shop.endpoints
    assert ("get", "/users") not in shop.endpoints
    assert ("get", "/health") not in shop.endpoints
    assert all(method == "get" for method, _ in shop.endpoints)


@pytest.mark.parametrize("change_type", CHANGE_TYPES)
def test_every_change_type_produces_checked_cases(shop, change_type):
    mutations = mutations_for(shop, change_type)
    assert mutations
    for m in mutations:
        check(m)
        assert m.change_type == change_type


def test_mutating_a_shared_schema_does_not_change_other_endpoints(shop):
    m = field_rename(shop, USER, "email", "synonym", "email_address")
    new = extract_endpoints(m.new_spec)
    assert "email_address" in new[USER]
    assert new[ME] == shop.endpoints[ME]
    assert m.new_spec["components"] == SHOP["components"]


def test_field_rename_keeps_property_order_and_required(shop):
    m = field_rename(shop, USER, "email", "synonym", "email_address")
    schema = m.new_spec["paths"]["/users/{userId}"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert list(schema["properties"])[:3] == ["id", "contact_name", "email_address"]
    assert schema["required"] == ["id", "email_address"]


def test_endpoint_rename_renames_inline_path_params_only(shop):
    m = endpoint_rename(shop, ("get", "/stores/{storeId}/products/{productId}"), "products", "items",
                        "/stores/{storeId}/items/{productId}")
    assert m.new_endpoint == ("get", "/stores/{storeId}/items/{itemId}")
    assert m.path_params == {"storeId": "storeId", "productId": "itemId"}
    names = [p.get("name") for p in m.new_spec["paths"]["/stores/{storeId}/items/{itemId}"]["get"]["parameters"]]
    assert "itemId" in names


def test_endpoint_rename_moves_only_the_get_operation(shop):
    m = endpoint_rename(shop, USER, "users", "customers", "/customers/{userId}")
    assert "delete" in m.new_spec["paths"]["/users/{userId}"]
    assert set(m.new_spec["paths"]["/customers/{customerId}"]) == {"get", "parameters"}
    assert m.new_spec["paths"]["/customers/{customerId}"]["parameters"][0]["name"] == "customerId"


def test_response_wrapper_maps_every_field_under_data(shop):
    m = mutations_for(shop, RESPONSE_WRAPPER, n=1)[0]
    assert all(new == f"data.{old}" for old, new in m.mapping.items())


def test_relocation_moves_a_top_level_field_under_a_parent(shop):
    for m in mutations_for(shop, FIELD_RELOCATION):
        (target,) = m.targets
        assert "." not in target
        assert m.mapping[target].count(".") == 1


def test_traps_expect_refusal(shop):
    for change_type in (TRAP_UNRELATED, TRAP_NAME_SPLIT, TRAP_TYPE_CHANGE):
        for m in mutations_for(shop, change_type):
            assert m.expected == REFUSE
            assert m.refuse == m.targets
            assert not set(m.refuse) & set(m.mapping)


def test_unrelated_trap_shares_no_word_with_the_removed_field(shop):
    for m in mutations_for(shop, TRAP_UNRELATED):
        (removed,) = m.refuse
        (added,) = m.added
        assert not set(N.words(removed)) & set(N.words(added.rpartition(".")[2]))


def test_first_name_kept_variant_changes_the_old_spec_too(shop):
    m = trap_name_split(shop, ("get", "/orders/{order_id}"), "customer_name", "first_name_kept")
    old = extract_endpoints(m.old_spec)[("get", "/orders/{order_id}")]
    assert "customer_first_name" in old and "customer_name" in old
    assert m.mapping["customer_first_name"] == "customer_first_name"
    assert m.added == {"customer_last_name": "string"}
    check(m)


def test_type_change_uses_a_different_type(shop):
    for m in mutations_for(shop, TRAP_TYPE_CHANGE):
        (old_field,) = m.refuse
        (new_field, new_type) = next(iter(m.added.items()))
        assert new_type != shop.endpoints[m.old_endpoint][old_field]


def _build(tmp_path, name):
    base_dir = tmp_path / "base"
    base_dir.mkdir(exist_ok=True)
    (base_dir / "shop.json").write_text(json.dumps(SHOP))
    out = tmp_path / name
    build(base_dir, out)
    return out


def test_build_is_reproducible(tmp_path):
    a, b = _build(tmp_path, "a"), _build(tmp_path, "b")
    files_a = sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file())
    files_b = sorted(p.relative_to(b) for p in b.rglob("*") if p.is_file())
    assert files_a == files_b
    for rel in files_a:
        assert (a / rel).read_text() == (b / rel).read_text()


def test_truth_file_is_in_mapping_format(tmp_path):
    out = _build(tmp_path, "cases")
    index = json.loads((out / "index.json").read_text())
    truth = yaml.safe_load((out / index["cases"][0]["truth"]).read_text())
    assert {"provider", "consumer_version", "provider_version", "target_url", "endpoints"} <= set(truth)
    entry = truth["endpoints"][0]
    assert entry["method"] == "GET"
    assert all(set(m) == {"old", "new"} for m in entry["response_mappings"])
    assert truth["change"]["expected"] in ("map", "refuse")
    assert (out / truth["new_spec"]).exists() and (out / truth["old_spec"]).exists()


def _truth(expected="map", targets=("amount",), refuse=(), new_path="/orders/{id}", mappings=None, params=None):
    entry = {"method": "GET", "old_path": "/orders/{id}", "new_path": new_path,
             "response_mappings": mappings or [{"old": "id", "new": "id"}, {"old": "amount", "new": "totalAmount"}]}
    if params:
        entry["path_params"] = params
    return {"change": {"expected": expected, "targets": list(targets), "refuse": list(refuse)}, "endpoints": [entry]}


def _generated(mappings, new_path="/orders/{id}", unresolved=(), params=None):
    entry = {"method": "GET", "old_path": "/orders/{id}", "new_path": new_path,
             "response_mappings": [{"old": o, "new": n, "confidence": 0.9} for o, n in mappings],
             "unresolved": list(unresolved)}
    if params:
        entry["path_params"] = params
    return {"endpoints": [entry]}


def test_score_correct():
    assert score_case(_truth(), _generated([("id", "id"), ("amount", "totalAmount")]))[0] == CORRECT


def test_score_wrong_field():
    outcome, reason, _ = score_case(_truth(), _generated([("amount", "id")]))
    assert (outcome, reason) == (WRONG, "wrong_field")


def test_score_refused_with_reason():
    gen = _generated([("id", "id")], unresolved=[{"old": "amount", "reason": "below_min_score"}])
    assert score_case(_truth(), gen)[:2] == (REFUSED, "below_min_score")


def test_score_refused_when_endpoint_missing():
    assert score_case(_truth(), {"endpoints": []})[:2] == (REFUSED, "no_entry")
    renamed = _truth(new_path="/purchases/{id}", targets=("id",), mappings=[{"old": "id", "new": "id"}])
    assert score_case(renamed, {"endpoints": []})[:2] == (REFUSED, "unpaired")


def test_score_wrong_endpoint_pairing():
    truth = _truth(new_path="/purchases/{id}", targets=("id",), mappings=[{"old": "id", "new": "id"}])
    outcome, reason, _ = score_case(truth, _generated([("id", "id")], new_path="/invoices/{id}"))
    assert (outcome, reason) == (WRONG, "wrong_endpoint")


def test_score_path_params_must_match():
    truth = _truth(new_path="/purchases/{pid}", targets=("id",), mappings=[{"old": "id", "new": "id"}],
                   params={"id": "pid"})
    good = _generated([("id", "id")], new_path="/purchases/{pid}", params={"id": "pid"})
    bad = _generated([("id", "id")], new_path="/purchases/{pid}", params={"id": "id"})
    assert score_case(truth, good)[0] == CORRECT
    assert score_case(truth, bad)[0] == WRONG


def test_trap_refused_is_correct_and_mapped_is_wrong():
    truth = _truth(expected="refuse", targets=("name",), refuse=("name",), mappings=[{"old": "id", "new": "id"}])
    refused = _generated([("id", "id")], unresolved=[{"old": "name", "reason": "ambiguous"}])
    assert score_case(truth, refused)[:2] == (CORRECT, "ambiguous")
    assert score_case(truth, _generated([("id", "id"), ("name", "last_name")]))[0] == WRONG
    assert score_case(truth, {"endpoints": []})[:2] == (CORRECT, "no_entry")


def test_evaluate_runs_on_built_cases(tmp_path):
    out = _build(tmp_path, "cases")
    rows = run(out)
    assert len(rows) == len(json.loads((out / "index.json").read_text())["cases"])
    assert {r["outcome"] for r in rows} <= {CORRECT, WRONG, REFUSED}
    assert not [r for r in rows if r["reason"] == "generator_error"]
    by_variant = {(r["type"], r["variant"]): r for r in rows}
    assert by_variant[(TRAP_NAME_SPLIT, "first_name_kept")]["outcome"] == WRONG
    md = results_markdown(rows)
    assert "## By change type" in md and "field_rename" in md


def _listing(*apis):
    return {api: {"preferred": "1.0", "versions": {"1.0": {"openapiVer": ver, "swaggerUrl": f"https://x/{api}/openapi.json"}}}
            for api, ver in apis}


def test_assess_accepts_the_fixture():
    ok, reason, stats = assess(SHOP)
    assert ok, reason
    assert stats["usable"] >= 3


def test_assess_rejects_cyclic_refs_and_swagger2():
    cyclic = copy.deepcopy(SHOP)
    cyclic["components"]["schemas"]["Address"]["properties"]["next"] = {"$ref": "#/components/schemas/Address"}
    assert assess(cyclic)[0] is False
    assert assess({"swagger": "2.0", "paths": {}})[1] == "not OpenAPI 3"


def test_select_is_deterministic_and_filters():
    listing = _listing(("a.com", "3.0.0"), ("b.com", "2.0"), ("c.com:one", "3.0.1"), ("c.com:two", "3.0.1"),
                       ("d.com", "3.1.0"))
    small = json.dumps({"openapi": "3.0.0", "paths": {}}).encode()
    good = json.dumps(SHOP).encode()

    def fetch(url):
        return small if "d.com" in url else good

    first, rejected = select(listing, fetch=fetch, n=5)
    second, _ = select(listing, fetch=fetch, n=5)
    assert [a["api"] for a in first] == [a["api"] for a in second]
    assert "b.com" not in [a["api"] for a in first]
    assert len([a for a in first if a["api"].startswith("c.com")]) == 1
    assert any(r["api"] == "d.com" for r in rejected)


def test_names_does_not_import_the_system_under_test():
    source = (ROOT / "benchmark/names.py").read_text()
    assert "heal" not in source


@pytest.mark.parametrize("name, expected", [
    ("content_path", ("content", "path")),
    ("contentPath", ("content", "path")),
    ("HTTPStatusCode", ("http", "status", "code")),
    ("created-at", ("created", "at")),
    ("conferenceData.notes", ("conference", "data", "notes")),
])
def test_benchmark_word_splitter(name, expected):
    assert N.words(name) == expected


def test_split_of():
    assert split_of("guru_googleapis-com-calendar") == "test"
    assert split_of("own_customer_v1") == "dev"
    assert split_of("fixture_shop") == "dev"


def test_generator_crash_is_an_error_not_a_refusal(tmp_path):
    out = _build(tmp_path, "cases")

    def crash(old_spec, new_spec):
        raise RuntimeError("boom")

    rows = run(out, crash)
    assert {r["outcome"] for r in rows} == {ERROR}
    assert "| Error |" in results_markdown(rows)


def test_run_filters_by_split(tmp_path):
    base_dir = tmp_path / "base"
    base_dir.mkdir()
    (base_dir / "guru_shop.json").write_text(json.dumps(SHOP))
    (base_dir / "own_shop.json").write_text(json.dumps(SHOP))
    out = tmp_path / "cases"
    build(base_dir, out)
    assert {r["spec"] for r in run(out, split="test")} == {"guru_shop"}
    assert {r["spec"] for r in run(out, split="dev")} == {"own_shop"}


def _data(out, case_id):
    return json.loads((out / case_id / "data.json").read_text())


def _case(out, change_type, variant=None):
    index = json.loads((out / "index.json").read_text())["cases"]
    return next(c["id"] for c in index if c["type"] == change_type and (variant is None or c["variant"] == variant))


def test_data_generator_does_not_import_the_system_under_test():
    assert "heal" not in (ROOT / "benchmark/data.py").read_text()


def test_every_case_has_five_entities_and_mapped_values_are_copied(tmp_path):
    out = _build(tmp_path, "cases")
    for case in json.loads((out / "index.json").read_text())["cases"]:
        data = _data(out, case["id"])
        truth = yaml.safe_load((out / case["truth"]).read_text())
        assert data["entities"] == 5 and len(data["samples"]) == 5
        for sample in data["samples"]:
            for m in truth["endpoints"][0]["response_mappings"]:
                assert get_path(sample["new"], m["new"]) == get_path(sample["old"], m["old"])


def test_data_is_reproducible(tmp_path):
    a, b = _build(tmp_path, "a"), _build(tmp_path, "b")
    for path in a.rglob("data.json"):
        assert path.read_text() == (b / path.relative_to(a)).read_text()


def test_endpoint_rename_data_uses_the_new_parameter_names(tmp_path):
    out = _build(tmp_path, "cases")
    data = _data(out, _case(out, ENDPOINT_RENAME))
    old_names = set(data["samples"][0]["old_params"])
    new_names = set(data["samples"][0]["new_params"])
    assert data["old_endpoint"] != data["new_endpoint"]
    assert len(old_names) == len(new_names)


def test_name_split_data_splits_the_full_name(tmp_path):
    out = _build(tmp_path, "cases")
    for variant in ("plain", "first_name_kept"):
        case_id = _case(out, TRAP_NAME_SPLIT, variant)
        truth = yaml.safe_load((out / case_id / "truth.yaml").read_text())
        (name_field,) = truth["change"]["refuse"]
        for sample in _data(out, case_id)["samples"]:
            full = sample["old"]
            for part in name_field.split("."):
                full = full[part]
            if isinstance(full, str) and " " in full:
                first, last = full.split(" ", 1)
                assert last in json.dumps(sample["new"]) and first in json.dumps(sample["new"])


def test_type_change_data_has_the_new_type(tmp_path):
    out = _build(tmp_path, "cases")
    for case in json.loads((out / "index.json").read_text())["cases"]:
        if case["type"] != TRAP_TYPE_CHANGE:
            continue
        truth = yaml.safe_load((out / case["truth"]).read_text())
        mapped = {m["new"] for m in truth["endpoints"][0]["response_mappings"]}
        for sample in _data(out, case["id"])["samples"]:
            for field, item in flatten(sample["new"]).items():
                if field not in mapped and item is not None:
                    assert json_kind(item) in ("string", "number")


def test_low_variety_fields_exist(tmp_path):
    out = _build(tmp_path, "cases")
    profiles = [p for path in out.rglob("data.json") for p in json.loads(path.read_text())["profiles"].values()]
    assert "constant" in profiles and "sparse" in profiles and "varied" in profiles


def test_validation_turns_the_d14_error_into_a_refusal_and_never_adds_a_wrong_mapping(tmp_path):
    out = _build(tmp_path, "cases")
    plain = {r["id"]: r for r in run(out)}
    for policy in ("refuse", "accept"):
        validated = {r["id"]: r for r in run(out, validate=policy)}
        for case_id, row in validated.items():
            if row["outcome"] == WRONG:
                assert plain[case_id]["outcome"] == WRONG
        d14 = [i for i, r in plain.items() if r["variant"] == "first_name_kept" and r["outcome"] == WRONG]
        assert d14
        assert all(validated[i]["outcome"] == CORRECT for i in d14)
    md = results_markdown(list(validated.values()), validate="accept")
    assert "## Validation verdicts (field mappings)" in md and "inconclusive verdicts: accept" in md
