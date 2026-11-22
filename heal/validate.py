import argparse
import json
import re
from collections import Counter
from pathlib import Path

from heal.paths import get_path, has_path

EMPTY_RESPONSE_MAPPINGS = "empty_response_mappings"

CONFIRMED, CONTRADICTED, INCONCLUSIVE = "confirmed", "contradicted", "inconclusive"
VERDICTS = (CONFIRMED, CONTRADICTED, INCONCLUSIVE)
REFUSE, ACCEPT = "refuse", "accept"
MIN_DISTINCT_VALUES = 2

_PARAM = re.compile(r"\{([^}]+)\}")


def entry_problems(entry):
    problems = []
    if not entry.get("response_mappings"):
        problems.append(EMPTY_RESPONSE_MAPPINGS)
    return problems


def active_endpoints(mapping):
    return [entry for entry in mapping.get("endpoints") or [] if not entry_problems(entry)]


def rejected_endpoints(mapping):
    return [(entry, entry_problems(entry)) for entry in mapping.get("endpoints") or [] if entry_problems(entry)]


def json_kind(item):
    if item is None:
        return "null"
    if isinstance(item, bool):
        return "boolean"
    if isinstance(item, (int, float)):
        return "number"
    if isinstance(item, str):
        return "string"
    if isinstance(item, list):
        return "array"
    if isinstance(item, dict):
        return "object"
    return type(item).__name__


def same_json_value(a, b):
    kind = json_kind(a)
    if kind != json_kind(b):
        return False
    if kind == "array":
        return len(a) == len(b) and all(same_json_value(x, y) for x, y in zip(a, b))
    if kind == "object":
        return a.keys() == b.keys() and all(same_json_value(a[k], b[k]) for k in a)
    return a == b


def _canonical(item):
    kind = json_kind(item)
    if kind == "number":
        return float(item)
    if kind == "array":
        return [_canonical(x) for x in item]
    if kind == "object":
        return {k: _canonical(v) for k, v in item.items()}
    return item


def _key(item):
    return json_kind(item), json.dumps(_canonical(item), sort_keys=True)


def _short(item):
    text = json.dumps(item, ensure_ascii=False)
    return text if len(text) <= 60 else text[:57] + "..."


def field_verdict(old_field, new_field, samples):
    matched = []
    for old_response, new_response in samples:
        if not has_path(old_response, old_field):
            continue
        old_value = get_path(old_response, old_field)
        if not has_path(new_response, new_field):
            if old_value is None:
                continue
            return CONTRADICTED, f"{new_field} missing, old value {_short(old_value)}"
        new_value = get_path(new_response, new_field)
        if old_value is None:
            if new_value is None:
                continue
            return CONTRADICTED, f"old value null, new value {_short(new_value)}"
        if not same_json_value(old_value, new_value):
            return CONTRADICTED, f"{_short(old_value)} != {_short(new_value)}"
        matched.append(old_value)
    if not matched:
        return INCONCLUSIVE, "no comparable values"
    if len({_key(v) for v in matched}) < MIN_DISTINCT_VALUES:
        return INCONCLUSIVE, "same value for every entity"
    return CONFIRMED, ""


def validate_document(document, samples_for, policy=REFUSE):
    if policy not in (REFUSE, ACCEPT):
        raise ValueError(f"unknown policy {policy}")
    counts = Counter({v: 0 for v in VERDICTS})
    counts["dropped"] = 0
    endpoints, not_activated = [], []
    for entry in document.get("endpoints") or []:
        samples = samples_for(entry)
        unchanged_endpoint = entry.get("old_path") == entry.get("new_path")
        kept, dropped, verdicts = [], [], {}
        for mapping in entry.get("response_mappings") or []:
            if samples:
                verdict, detail = field_verdict(mapping["old"], mapping["new"], samples)
            else:
                verdict, detail = INCONCLUSIVE, "no samples"
            counts[verdict] += 1
            verdicts[mapping["old"]] = verdict
            unchanged_field = unchanged_endpoint and mapping["old"] == mapping["new"]
            if verdict == CONFIRMED or (verdict == INCONCLUSIVE and (policy == ACCEPT or unchanged_field)):
                kept.append(mapping)
            else:
                dropped.append({"old": mapping["old"], "reason": f"validation_{verdict}", "detail": detail})
        counts["dropped"] += len(dropped)
        checked = {**entry, "response_mappings": kept, "validation": verdicts}
        if dropped or entry.get("unresolved"):
            checked["unresolved"] = list(entry.get("unresolved") or []) + dropped
        if entry_problems(checked):
            not_activated.append({"method": entry.get("method"), "old_path": entry.get("old_path"),
                                  "new_path": entry.get("new_path"), "problems": entry_problems(checked)})
        else:
            endpoints.append(checked)
    result = {k: v for k, v in document.items() if k != "endpoints"}
    result["endpoints"] = endpoints
    if not_activated:
        result["not_activated"] = not_activated
    result["validation"] = {"policy": policy, "min_distinct_values": MIN_DISTINCT_VALUES, "counts": dict(counts)}
    return result


def _fill(path, values):
    return _PARAM.sub(lambda m: str(values.get(m.group(1), m.group(0))), path)


def live_samples(entry, old_url, new_url, ids, get=None):
    if get is None:
        import httpx
        get = httpx.get
    renames = entry.get("path_params") or {}
    samples = []
    for entity_id in ids:
        old_params = {name: entity_id for name in _PARAM.findall(entry["old_path"])}
        new_params = {renames.get(name, name): v for name, v in old_params.items()}
        old_response = get(old_url.rstrip("/") + _fill(entry["old_path"], old_params))
        new_response = get(new_url.rstrip("/") + _fill(entry["new_path"], new_params))
        if old_response.status_code == 200 and new_response.status_code == 200:
            samples.append((old_response.json(), new_response.json()))
    return samples


def main(argv=None):
    from heal.generate import _dump
    from heal.mapping import load_mapping

    parser = argparse.ArgumentParser(description="Validate a mapping against the running old and new providers.")
    parser.add_argument("mapping")
    parser.add_argument("--old-url", required=True)
    parser.add_argument("--new-url", required=True)
    parser.add_argument("--ids", nargs="+", required=True)
    parser.add_argument("--policy", choices=(REFUSE, ACCEPT), default=REFUSE)
    parser.add_argument("-o", "--out")
    args = parser.parse_args(argv)

    document = load_mapping(args.mapping)
    cache = {}

    def samples_for(entry):
        key = (entry.get("method"), entry.get("old_path"), entry.get("new_path"))
        if key not in cache:
            cache[key] = live_samples(entry, args.old_url, args.new_url, args.ids) if entry.get("method") == "GET" else []
        return cache[key]

    result = validate_document(document, samples_for, args.policy)
    out = Path(args.out) if args.out else Path(args.mapping).with_suffix(".validated.yaml")
    out.write_text(_dump(result))
    for entry in result["endpoints"]:
        print(f"{entry['method']} {entry['old_path']} -> {entry['new_path']}: {entry['validation']}")
    for entry in result.get("not_activated", []):
        print(f"not activated: {entry['method']} {entry['old_path']} ({', '.join(entry['problems'])})")
    print(json.dumps(result["validation"], indent=1))
    print(f"written {out}")


if __name__ == "__main__":
    main()
