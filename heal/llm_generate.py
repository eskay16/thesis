import argparse
import hashlib
import json
import math
import os
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from heal.detect import extract_endpoints
from heal.generate import _default_metadata, _dump, _load_spec
from heal.llm_prompt import PROMPT_VERSION, label, needs_call, system_prompt, user_message, user_payload

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
DEFAULT_CACHE_DIR = ROOT / "llm_cache"

TEMPERATURE = 0
MAX_COMPLETION_TOKENS = 4096
DEFAULT_REASONING_EFFORT = "low"
REQUEST_TIMEOUT = 120
MAX_ATTEMPTS = 8
MAX_WAIT_SECONDS = 120
SERVER_RETRIES = 3

LLM_REFUSED = "llm_refused"
OMITTED = "omitted"
CONFLICTING = "conflicting"
HALLUCINATION = "hallucination"
INVALID_TARGET = "invalid_target"
TYPE_MISMATCH = "type_mismatch"
DUPLICATE_TARGET = "duplicate_target"
INVALID_CONFIDENCE = "invalid_confidence"
INVALID_PATH_PARAMS = "invalid_path_params"
INCONSISTENT_PAIRING = "inconsistent_pairing"
METHOD_MISMATCH = "method_mismatch"
NOT_ASKED = "not_asked"
CONFIDENCE_CLAMPED = "confidence_clamped"
METHOD_NORMALISED = "method_normalised"

CHECKS = (
    HALLUCINATION, INVALID_TARGET, TYPE_MISMATCH, DUPLICATE_TARGET, CONFLICTING, OMITTED, NOT_ASKED,
    INVALID_CONFIDENCE, CONFIDENCE_CLAMPED, INVALID_PATH_PARAMS, INCONSISTENT_PAIRING, METHOD_MISMATCH,
    METHOD_NORMALISED,
)

_ENDPOINT = re.compile(r"^\s*([A-Za-z]+)\s+(\S+)\s*$")
_PATH_PARAM = re.compile(r"\{([^}]+)\}")


class InvalidAnswer(Exception):
    reason = "invalid_output"


class RequestTooLarge(Exception):
    reason = "request_too_large"


class RunStopped(Exception):
    abort_run = True


def load_env(path):
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def prompt_version():
    load_env(ENV_FILE)
    return os.environ.get("LLM_PROMPT_VERSION") or PROMPT_VERSION


def settings():
    load_env(ENV_FILE)
    missing = [k for k in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY") if not os.environ.get(k)]
    if missing:
        raise RunStopped(f"missing settings: {', '.join(missing)} (set them in .env)")
    return {
        "base_url": os.environ["LLM_BASE_URL"].rstrip("/"),
        "model": os.environ["LLM_MODEL"],
        "api_key": os.environ["LLM_API_KEY"],
        "reasoning_effort": os.environ.get("LLM_REASONING_EFFORT") or DEFAULT_REASONING_EFFORT,
        "prompt_version": prompt_version(),
        "cache_dir": Path(os.environ.get("LLM_CACHE_DIR") or DEFAULT_CACHE_DIR),
    }


def request_body(config, messages):
    return {
        "model": config["model"],
        "messages": messages,
        "temperature": TEMPERATURE,
        "response_format": {"type": "json_object"},
        "max_completion_tokens": MAX_COMPLETION_TOKENS,
        "reasoning_effort": config["reasoning_effort"],
    }


def cache_key(body, version):
    keyed = {"prompt_version": version, **body}
    canonical = json.dumps(keyed, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest(), keyed


def _default_post(url, headers, body):
    import httpx
    return httpx.post(url, headers=headers, json=body, timeout=REQUEST_TIMEOUT)


def _retry_after(response, attempt):
    try:
        return float(response.headers.get("retry-after"))
    except (TypeError, ValueError):
        return float(min(2 ** attempt, MAX_WAIT_SECONDS))


def _body(response):
    try:
        return response.json()
    except ValueError:
        return {"text": response.text[:500]}


def _save(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1, ensure_ascii=False))
    return record


def complete(config, messages, post=None, sleep=time.sleep):
    body = request_body(config, messages)
    key, keyed = cache_key(body, config["prompt_version"])
    path = Path(config["cache_dir"]) / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text())

    post = post or _default_post
    url = f"{config['base_url']}/chat/completions"
    headers = {"Authorization": f"Bearer {config['api_key']}", "Content-Type": "application/json"}
    server_failures = 0
    for attempt in range(MAX_ATTEMPTS):
        try:
            response = post(url, headers, body)
        except Exception as e:
            server_failures += 1
            if server_failures > SERVER_RETRIES:
                raise RunStopped(f"provider unreachable: {type(e).__name__}: {e}")
            sleep(min(2 ** attempt, MAX_WAIT_SECONDS))
            continue

        record = {"key": key, "request": keyed, "base_url": config["base_url"],
                  "received": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "status": response.status_code}
        if response.status_code == 200:
            return _save(path, {**record, "response": _body(response)})
        if response.status_code == 429:
            wait = _retry_after(response, attempt)
            if wait > MAX_WAIT_SECONDS:
                raise RunStopped(f"rate limit reached, retry after {wait:.0f} s; run again later, answers so far are cached")
            sleep(wait)
            continue
        body_json = _body(response)
        error = body_json.get("error") if isinstance(body_json, dict) else None
        if response.status_code == 400 and isinstance(error, dict) and error.get("code") == "json_validate_failed":
            return _save(path, {**record, "response": body_json})
        if response.status_code == 413:
            raise RequestTooLarge(f"request larger than the token limit: {str(error)[:200]}")
        if response.status_code >= 500:
            server_failures += 1
            if server_failures > SERVER_RETRIES:
                raise RunStopped(f"provider error HTTP {response.status_code}")
            sleep(min(2 ** attempt, MAX_WAIT_SECONDS))
            continue
        raise RunStopped(f"HTTP {response.status_code}: {str(body_json)[:300]}")
    raise RunStopped(f"no answer after {MAX_ATTEMPTS} attempts (rate limits)")


def answer_text(record):
    response = record.get("response") or {}
    if isinstance(response, dict) and "error" in response:
        error = response["error"]
        code = error.get("code") if isinstance(error, dict) else error
        raise InvalidAnswer(f"provider rejected the model output: {code}")
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise InvalidAnswer("response has no message content")
    if not isinstance(content, str):
        raise InvalidAnswer("message content is not text")
    return content


def _objects(container, key, where):
    value = container.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise InvalidAnswer(f"{where}{key} is not a list of objects")
    return value


def parse_answer(text):
    try:
        answer = json.loads(text)
    except ValueError as e:
        raise InvalidAnswer(f"not valid JSON: {e}")
    if not isinstance(answer, dict):
        raise InvalidAnswer("answer is not a JSON object")
    return _objects(answer, "changed_endpoints", ""), _objects(answer, "removed_endpoints", "")


def _endpoint(value, counts):
    if not isinstance(value, str):
        return None
    match = _ENDPOINT.match(value)
    if not match:
        return None
    method, path = match.groups()
    if method != method.upper():
        counts[METHOD_NORMALISED] += 1
    return f"{method.upper()} {path}"


def _confidence(value, counts):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number):
        return None
    if not 0 <= number <= 1:
        counts[CONFIDENCE_CLAMPED] += 1
        number = min(1.0, max(0.0, number))
    return round(number, 4)


def _text(value):
    return value if isinstance(value, str) else ""


def _decide_fields(decisions, asked, targets, known, counts, type_check):
    proposals = {}
    for decision in decisions:
        old, new = decision.get("old"), decision.get("new")
        if not isinstance(old, str) or not (new is None or isinstance(new, str)):
            raise InvalidAnswer("a field decision needs a text 'old' and a text or null 'new'")
        if old not in asked:
            counts[NOT_ASKED if old in known else HALLUCINATION] += 1
            continue
        proposals.setdefault(old, []).append(decision)

    mapped, unresolved = {}, {}
    for old in asked:
        found = proposals.get(old)
        if not found:
            counts[OMITTED] += 1
            unresolved[old] = (OMITTED, "")
            continue
        if len({d.get("new") for d in found}) > 1:
            counts[CONFLICTING] += 1
            unresolved[old] = (CONFLICTING, ", ".join(sorted(str(d.get("new")) for d in found)))
            continue
        decision = found[0]
        new = decision.get("new")
        confidence = _confidence(decision.get("confidence"), counts)
        if new is None:
            unresolved[old] = (LLM_REFUSED, _text(decision.get("reason")))
            continue
        if new not in targets:
            reason = INVALID_TARGET if new in known else HALLUCINATION
            counts[reason] += 1
            unresolved[old] = (reason, new)
            continue
        if confidence is None:
            counts[INVALID_CONFIDENCE] += 1
            unresolved[old] = (INVALID_CONFIDENCE, str(decision.get("confidence")))
            continue
        if asked[old] != targets[new]:
            counts[TYPE_MISMATCH] += 1
            if type_check:
                unresolved[old] = (TYPE_MISMATCH, f"{new} ({targets[new]})")
                continue
        mapped[old] = (new, confidence, _text(decision.get("reason")))

    users = Counter(new for new, _, _ in mapped.values())
    for old in [o for o, (new, _, _) in mapped.items() if users[new] > 1]:
        counts[DUPLICATE_TARGET] += 1
        unresolved[old] = (DUPLICATE_TARGET, mapped.pop(old)[0])
    return mapped, unresolved


def _path_params(value, old_label, new_label):
    old_params = _PATH_PARAM.findall(old_label)
    new_params = _PATH_PARAM.findall(new_label)
    if not old_params and not new_params:
        return {}
    if not isinstance(value, dict):
        return None
    clean = {str(k).strip("{}"): v.strip("{}") for k, v in value.items() if isinstance(v, str)}
    if set(clean) != set(old_params) or set(clean.values()) != set(new_params) or len(clean) != len(new_params):
        return None
    return {p: clean[p] for p in old_params}


def _entry(old_label, new_label, confidence, order, identity, mapped, unresolved, path_params=None):
    method, old_path = old_label.split(" ", 1)
    entry = {"method": method, "old_path": old_path, "new_path": new_label.split(" ", 1)[1]}
    if path_params and any(k != v for k, v in path_params.items()):
        entry["path_params"] = path_params
    entry["confidence"] = confidence
    mappings = []
    for old in order:
        if old in identity:
            mappings.append({"old": old, "new": old, "confidence": 1.0})
        elif old in mapped:
            new, conf, reason = mapped[old]
            mappings.append({"old": old, "new": new, "confidence": conf, "reason": reason})
    entry["response_mappings"] = mappings
    if unresolved:
        entry["unresolved"] = [{"old": old, "reason": unresolved[old][0], "detail": unresolved[old][1]}
                               for old in order if old in unresolved]
    return entry


def interpret(payload, text, old_endpoints, type_check=True):
    counts = Counter({c: 0 for c in CHECKS})
    changed_items, removed_items = parse_answer(text)

    changed = {e["endpoint"]: e for e in payload["changed_endpoints"]}
    removed = {e["endpoint"]: e["fields"] for e in payload["removed_endpoints"]}
    added = {e["endpoint"]: e["fields"] for e in payload["added_endpoints"]}
    known_endpoints = set(changed) | set(removed) | set(added)
    known_fields = set()
    for e in payload["changed_endpoints"]:
        known_fields |= set(e["unchanged_fields"]) | set(e["removed_fields"]) | set(e["added_fields"])
    for fields in list(removed.values()) + list(added.values()):
        known_fields |= set(fields)
    old_order = {label(e): list(fields or {}) for e, fields in old_endpoints.items()}

    entries = []
    grouped = {}
    for item in changed_items:
        name = _endpoint(item.get("endpoint"), counts)
        if name not in changed:
            counts[NOT_ASKED if name in known_endpoints else HALLUCINATION] += 1
            continue
        grouped.setdefault(name, []).extend(_objects(item, "fields", f"{name}: "))
    for name, endpoint in changed.items():
        mapped, unresolved = _decide_fields(grouped.get(name, []), endpoint["removed_fields"],
                                            endpoint["added_fields"], known_fields, counts, type_check)
        entries.append(_entry(name, name, 1.0, old_order.get(name, []), set(endpoint["unchanged_fields"]),
                              mapped, unresolved))

    proposals = {}
    for item in removed_items:
        name = _endpoint(item.get("endpoint"), counts)
        if name not in removed:
            counts[NOT_ASKED if name in known_endpoints else HALLUCINATION] += 1
            continue
        proposals.setdefault(name, []).append(item)

    pairs, unpaired = {}, {}
    for name in removed:
        found = proposals.get(name)
        if not found:
            counts[OMITTED] += 1
            unpaired[name] = OMITTED
            continue
        targets = []
        for item in found:
            raw = item.get("new_endpoint")
            targets.append(None if raw is None else (_endpoint(raw, counts) or f"invalid:{raw}"))
        if len(set(targets)) > 1:
            counts[CONFLICTING] += 1
            unpaired[name] = CONFLICTING
            continue
        item, target = found[0], targets[0]
        if target is None:
            unpaired[name] = LLM_REFUSED
            continue
        if target not in added:
            reason = INVALID_TARGET if target in known_endpoints else HALLUCINATION
            counts[reason] += 1
            unpaired[name] = reason
            continue
        if name.split(" ", 1)[0] != target.split(" ", 1)[0]:
            counts[METHOD_MISMATCH] += 1
            unpaired[name] = METHOD_MISMATCH
            continue
        confidence = _confidence(item.get("confidence"), counts)
        if confidence is None:
            counts[INVALID_CONFIDENCE] += 1
            unpaired[name] = INVALID_CONFIDENCE
            continue
        params = _path_params(item.get("path_params"), name, target)
        if params is None:
            counts[INVALID_PATH_PARAMS] += 1
            unpaired[name] = INVALID_PATH_PARAMS
            continue
        pairs[name] = (target, confidence, params, _objects(item, "fields", f"{name}: "))

    users = Counter(target for target, _, _, _ in pairs.values())
    for name in [n for n, (target, _, _, _) in pairs.items() if users[target] > 1]:
        counts[DUPLICATE_TARGET] += 1
        pairs.pop(name)
        unpaired[name] = DUPLICATE_TARGET

    for name, (target, confidence, params, decisions) in list(pairs.items()):
        mapped, unresolved = _decide_fields(decisions, removed[name], added[target], known_fields, counts, type_check)
        if not mapped:
            counts[INCONSISTENT_PAIRING] += 1
            pairs.pop(name)
            unpaired[name] = INCONSISTENT_PAIRING
            continue
        entries.append(_entry(name, target, confidence, old_order.get(name, list(removed[name])), set(),
                              mapped, unresolved, params))

    paired_targets = {target for target, _, _, _ in pairs.values()}
    unpaired_added = [name for name in added if name not in paired_targets]
    return entries, unpaired, unpaired_added, dict(counts)


def generate_mapping(old_spec, new_spec, metadata=None, type_check=True, post=None, sleep=time.sleep):
    payload = user_payload(old_spec, new_spec)
    document = dict(metadata or {})
    info = {"prompt_version": prompt_version(), "type_check": type_check, "called": False,
            "checks": {c: 0 for c in CHECKS}}
    if not needs_call(payload):
        document["endpoints"] = []
        document["llm"] = info
        return document

    config = settings()
    messages = [
        {"role": "system", "content": system_prompt(config["prompt_version"])},
        {"role": "user", "content": user_message(payload)},
    ]
    record = complete(config, messages, post=post, sleep=sleep)
    entries, unpaired, unpaired_added, counts = interpret(
        payload, answer_text(record), extract_endpoints(old_spec), type_check
    )
    document["endpoints"] = entries
    if unpaired or unpaired_added:
        document["unpaired_endpoints"] = {"removed": list(unpaired), "added": unpaired_added}
    usage = record.get("response", {}).get("usage") if isinstance(record.get("response"), dict) else None
    info.update({
        "called": True, "model": config["model"], "reasoning_effort": config["reasoning_effort"],
        "cache_key": record.get("key"), "usage": usage, "checks": counts,
        "unpaired_reasons": unpaired,
    })
    document["llm"] = info
    return document


def generate_mapping_without_type_check(old_spec, new_spec, metadata=None, **kwargs):
    return generate_mapping(old_spec, new_spec, metadata, type_check=False, **kwargs)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate a proxy mapping YAML with the LLM generator.")
    parser.add_argument("old_spec")
    parser.add_argument("new_spec")
    parser.add_argument("-o", "--out")
    parser.add_argument("--provider")
    parser.add_argument("--consumer-version")
    parser.add_argument("--provider-version")
    parser.add_argument("--target-url")
    parser.add_argument("--no-type-check", action="store_true")
    args = parser.parse_args(argv)
    old_spec, new_spec = _load_spec(args.old_spec), _load_spec(args.new_spec)
    header = _default_metadata(old_spec, new_spec)
    header.update({k: v for k, v in {
        "provider": args.provider, "consumer_version": args.consumer_version,
        "provider_version": args.provider_version, "target_url": args.target_url,
    }.items() if v is not None})
    document = generate_mapping(old_spec, new_spec, header, type_check=not args.no_type_check)
    out = Path(args.out) if args.out else (
        ROOT / "mappings" / f"{Path(args.old_spec).stem}_{Path(args.new_spec).stem}.llm.yaml"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_dump(document))
    print(f"written {out}")
    print(json.dumps(document["llm"], indent=1))


if __name__ == "__main__":
    main()
