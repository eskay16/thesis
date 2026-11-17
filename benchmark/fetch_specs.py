import argparse
import hashlib
import json
import random
import re
import urllib.request
from datetime import date
from pathlib import Path

from heal.detect import extract_endpoints, pick_success_response

LIST_URL = "https://api.apis.guru/v2/list.json"
N_SPECS = 5
SEED = 2026
MAX_BYTES = 200_000
MIN_USABLE_ENDPOINTS = 3
MIN_FIELDS = 3
MAX_TRIES = 300

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "base_specs"
MANIFEST = OUT_DIR / "guru_manifest.json"


def http_get(url, timeout=60):
    request = urllib.request.Request(url, headers={"User-Agent": "thesis-benchmark/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def candidates_from_listing(listing):
    for api_id in sorted(listing):
        entry = listing[api_id]
        version = entry.get("versions", {}).get(entry.get("preferred"))
        if not version:
            continue
        url = version.get("swaggerUrl", "")
        if str(version.get("openapiVer", "")).startswith("3.") and url.endswith(".json"):
            yield api_id, url, entry["preferred"]


def _json_success(operation):
    success = pick_success_response(operation.get("responses", {}))
    content = success.get("content") if isinstance(success, dict) else None
    return isinstance(content, dict) and any("json" in media for media in content)


def assess(spec):
    if not str(spec.get("openapi", "")).startswith("3."):
        return False, "not OpenAPI 3", {}
    try:
        endpoints = extract_endpoints(spec)
    except (ValueError, RecursionError, KeyError, TypeError, AttributeError) as e:
        return False, f"detect.py fails: {type(e).__name__}: {e}"[:200], {}

    json_gets = [
        (method, path) for (method, path) in endpoints
        if method == "get" and _json_success(spec["paths"][path][method])
    ]
    readable = [ep for ep in json_gets if endpoints[ep]]
    usable = [ep for ep in readable if len(endpoints[ep]) >= MIN_FIELDS and "" not in endpoints[ep]]
    stats = {"get_json_endpoints": len(json_gets), "readable": len(readable), "usable": len(usable)}
    if len(usable) < MIN_USABLE_ENDPOINTS:
        return False, f"only {len(usable)} usable GET endpoints", stats
    if len(readable) * 2 < len(json_gets):
        return False, f"only {len(readable)} of {len(json_gets)} GET responses readable", stats
    return True, "accepted", stats


def select(listing, fetch=http_get, n=N_SPECS, seed=SEED, max_tries=MAX_TRIES):
    pool = list(candidates_from_listing(listing))
    random.Random(seed).shuffle(pool)
    accepted, rejected, providers = [], [], set()
    for api_id, url, version in pool[:max_tries]:
        if len(accepted) == n:
            break
        provider = api_id.split(":")[0]
        if provider in providers:
            continue
        try:
            raw = fetch(url)
        except Exception as e:
            rejected.append({"api": api_id, "url": url, "reason": f"download failed: {e}"[:200]})
            continue
        if len(raw) > MAX_BYTES:
            rejected.append({"api": api_id, "url": url, "reason": f"too large ({len(raw)} bytes)"})
            continue
        try:
            spec = json.loads(raw)
        except ValueError:
            rejected.append({"api": api_id, "url": url, "reason": "not valid JSON"})
            continue
        ok, reason, stats = assess(spec)
        if not ok:
            rejected.append({"api": api_id, "url": url, "reason": reason, **stats})
            continue
        providers.add(provider)
        accepted.append({"api": api_id, "url": url, "version": version, "raw": raw, **stats})
    return accepted, rejected


def slug(api_id):
    return "guru_" + re.sub(r"[^a-z0-9]+", "-", api_id.lower()).strip("-")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Select and download base specs from APIs.guru.")
    parser.add_argument("--force", action="store_true", help="replace an existing selection")
    args = parser.parse_args(argv)
    if MANIFEST.exists() and not args.force:
        raise SystemExit(f"{MANIFEST} exists; the selection is already fixed. Use --force to redo it.")

    listing = json.loads(http_get(LIST_URL))
    accepted, rejected = select(listing)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    chosen = []
    for item in accepted:
        file_name = slug(item["api"]) + ".json"
        (OUT_DIR / file_name).write_bytes(item["raw"])
        chosen.append({
            "file": file_name, "api": item["api"], "version": item["version"], "url": item["url"],
            "sha256": hashlib.sha256(item["raw"]).hexdigest(), "bytes": len(item["raw"]),
            "get_json_endpoints": item["get_json_endpoints"], "readable": item["readable"], "usable": item["usable"],
        })
    manifest = {
        "source": LIST_URL,
        "attribution": "API definitions supplied by APIs.guru (https://APIs.guru)",
        "fetched": date.today().isoformat(),
        "criteria": {"n_specs": N_SPECS, "seed": SEED, "max_bytes": MAX_BYTES,
                     "min_usable_endpoints": MIN_USABLE_ENDPOINTS, "min_fields": MIN_FIELDS,
                     "openapi": "3.x", "one_per_provider": True},
        "candidates_in_listing": len(list(candidates_from_listing(listing))),
        "chosen": chosen,
        "rejected": rejected,
    }
    MANIFEST.write_text(json.dumps(manifest, indent=1))
    print(f"{len(chosen)} specs saved to {OUT_DIR} ({len(rejected)} candidates rejected)")
    for c in chosen:
        print(f"  {c['file']:<45} {c['usable']} usable GET endpoints, {c['bytes']} bytes")
    if len(chosen) < N_SPECS:
        print(f"Only {len(chosen)} of {N_SPECS} found within {MAX_TRIES} candidates; see the manifest.")


if __name__ == "__main__":
    main()
