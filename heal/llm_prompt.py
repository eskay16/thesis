import json
from pathlib import Path

from heal.detect import extract_endpoints

PROMPT_VERSION = "mapping_v2"
PROMPT_DIR = Path(__file__).resolve().parent / "prompts"


def label(endpoint):
    method, path = endpoint
    return f"{method.upper()} {path}"


def system_prompt(version=PROMPT_VERSION):
    return (PROMPT_DIR / f"{version}.txt").read_text()


def user_payload(old_spec, new_spec):
    old_endpoints = extract_endpoints(old_spec)
    new_endpoints = extract_endpoints(new_spec)

    changed = []
    for endpoint in sorted(old_endpoints.keys() & new_endpoints.keys()):
        old_fields = old_endpoints[endpoint] or {}
        new_fields = new_endpoints[endpoint] or {}
        removed = {f: t for f, t in old_fields.items() if f not in new_fields}
        if not removed:
            continue
        changed.append({
            "endpoint": label(endpoint),
            "unchanged_fields": {f: t for f, t in old_fields.items() if f in new_fields},
            "removed_fields": removed,
            "added_fields": {f: t for f, t in new_fields.items() if f not in old_fields},
        })

    removed_endpoints = [
        {"endpoint": label(e), "fields": old_endpoints[e] or {}}
        for e in sorted(old_endpoints.keys() - new_endpoints.keys())
    ]
    added_endpoints = [
        {"endpoint": label(e), "fields": new_endpoints[e] or {}}
        for e in sorted(new_endpoints.keys() - old_endpoints.keys())
    ]
    return {
        "changed_endpoints": changed,
        "removed_endpoints": removed_endpoints,
        "added_endpoints": added_endpoints,
    }


def needs_call(payload):
    return bool(payload["changed_endpoints"] or payload["removed_endpoints"])


def user_message(payload):
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
