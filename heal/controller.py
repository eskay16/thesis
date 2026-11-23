import argparse
import hashlib
import importlib
import json
import os
import re
import time
from pathlib import Path

import httpx

from heal.detect import diff_specs
from heal.generate import _dump, _load_spec
from heal.validate import REFUSE, active_endpoints, validate_document

DEFAULT_GENERATOR = "heal.generate:generate_mapping"
DEFAULT_INTERVAL = 2.0
REQUEST_TIMEOUT = 5.0

_PARAM = re.compile(r"\{([^}]+)\}")


def load_generator(target):
    module, _, name = target.partition(":")
    return getattr(importlib.import_module(module), name)

def spec_hash(spec):
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]

def affected_endpoints(diff):
    removed = [f"{method.upper()} {path}" for method, path in diff["removed_endpoints"]]
    changed = [
        f"{method.upper()} {path}"
        for (method, path), changes in diff["common_endpoints"].items()
        if changes["removed_fields"]
    ]
    return removed + changed

def write_atomically(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)

class Controller:

    def __init__(self, contract, provider_url, proxy_url, mapping_path, spec_url=None,
                 generator=None, policy=REFUSE, state_dir=None, client=None, clock=time.time, log=print):
        self.contract = contract
        self.provider_url = provider_url.rstrip("/")
        self.proxy_url = proxy_url.rstrip("/")
        self.spec_url = spec_url or self.provider_url + "/openapi.json"
        self.mapping_path = Path(mapping_path)
        self.generator = generator or load_generator(DEFAULT_GENERATOR)
        self.policy = policy
        self.state_dir = Path(state_dir) if state_dir else self.mapping_path.parent
        self.client = client or httpx.Client(timeout=REQUEST_TIMEOUT)
        self.clock = clock
        self.log = log
        self.handled_hash = None
        self.versions = 0

    def event(self, kind, **details):
        record = {"ts": self.clock(), "event": kind, **details}
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(self.state_dir / "events.jsonl", "a") as f:
            f.write(json.dumps(record) + "\n")
        if self.log:
            extra = " ".join(f"{k}={v}" for k, v in details.items())
            self.log(f"[controller] {time.strftime('%H:%M:%S', time.localtime(record['ts']))} {kind} {extra}".rstrip())
        return record

    def fetch_spec(self):
        try:
            response = self.client.get(self.spec_url)
        except httpx.RequestError as error:
            return None, f"{type(error).__name__}"
        if response.status_code != 200:
            return None, f"HTTP {response.status_code}"
        try:
            return response.json(), None
        except ValueError:
            return None, "not JSON"

    def poll(self):
        spec, error = self.fetch_spec()
        if spec is None:
            self.event("spec_unreachable", url=self.spec_url, error=error)
            return "spec_unreachable"
        digest = spec_hash(spec)
        if digest == self.handled_hash:
            return "unchanged"
        self.event("change_detected", spec_hash=digest, previous=self.handled_hash)
        outcome = self.cycle(spec, digest)
        if outcome != "reload_failed":
            self.handled_hash = digest
        return outcome

    def metadata(self, spec):
        return {
            "provider": spec.get("info", {}).get("title"),
            "consumer_version": self.contract.get("info", {}).get("version"),
            "provider_version": spec.get("info", {}).get("version"),
            "target_url": self.provider_url,
        }

    def cycle(self, spec, digest):
        diff = diff_specs(self.contract, spec)
        affected = affected_endpoints(diff)
        if not affected:
            document = {**self.metadata(spec), "endpoints": []}
            self.event("no_breaking_change", spec_hash=digest)
            return self.activate(document, digest, "pass_through")

        self.event("breaking_change", spec_hash=digest, affected=affected)
        started = self.clock()
        try:
            document = self.generator(self.contract, spec, self.metadata(spec))
        except Exception as error:
            self.event("escalated", spec_hash=digest, reason=f"generator failed: {type(error).__name__}: {error}")
            return "escalated"

        samples = self.collect_samples(document)
        validated = validate_document(document, lambda entry: samples.get(_entry_key(entry), []), self.policy)
        active = active_endpoints(validated)
        self.event("validated", spec_hash=digest, counts=validated["validation"]["counts"],
                   active_endpoints=len(active), seconds=round(self.clock() - started, 4))

        problems = _problems(validated)
        if not active:
            self.event("escalated", spec_hash=digest, reason="no mapping was confirmed", problems=problems)
            self.save_candidate(validated, digest)
            return "escalated"
        outcome = self.activate(validated, digest, "repaired")
        if problems:
            self.event("escalated", spec_hash=digest, reason="partly repaired", problems=problems)
            self.save_candidate(validated, digest)
        return outcome

    def collect_samples(self, document):
        try:
            response = self.client.get(self.proxy_url + "/_heal/samples")
            remembered = response.json() if response.status_code == 200 else {}
        except (httpx.RequestError, ValueError):
            remembered = {}
        samples = {}
        for entry in document.get("endpoints") or []:
            if str(entry.get("method", "")).upper() != "GET":
                continue
            renames = entry.get("path_params") or {}
            pairs = []
            for sample in remembered.get(f"GET {entry['old_path']}", []):
                params = {renames.get(name, name): value for name, value in sample["params"].items()}
                url = self.provider_url + _PARAM.sub(lambda m: str(params.get(m.group(1), m.group(0))), entry["new_path"])
                try:
                    new = self.client.get(url)
                except httpx.RequestError:
                    continue
                if new.status_code == 200:
                    pairs.append((sample["body"], new.json()))
            samples[_entry_key(entry)] = pairs
        return samples

    def activate(self, document, digest, outcome):
        self.versions += 1
        document = {**document, "healing": {"version": self.versions, "provider_spec_hash": digest,
                                            "created": round(self.clock(), 3)}}
        text = _dump(document)
        write_atomically(self.state_dir / "versions" / f"v{self.versions:03d}_{digest}.yaml", text)
        write_atomically(self.mapping_path, text)
        try:
            response = self.client.post(self.proxy_url + "/_heal/reload")
            reloaded = response.status_code == 200
            detail = response.json() if reloaded else response.text
        except httpx.RequestError as error:
            reloaded, detail = False, type(error).__name__
        if not reloaded:
            self.event("reload_failed", spec_hash=digest, detail=detail)
            return "reload_failed"
        self.event("activated", spec_hash=digest, version=self.versions, outcome=outcome,
                   active_endpoints=detail.get("active_endpoints", []))
        return outcome

    def save_candidate(self, document, digest):
        write_atomically(self.state_dir / "candidates" / f"{digest}.yaml", _dump(document))

    def run(self, interval=DEFAULT_INTERVAL, once=False):
        self.event("started", spec_url=self.spec_url, proxy_url=self.proxy_url, interval=interval)
        while True:
            self.poll()
            if once:
                return
            time.sleep(interval)

def _entry_key(entry):
    return entry.get("method"), entry.get("old_path"), entry.get("new_path")

def _problems(validated):
    problems = []
    for entry in validated.get("endpoints") or []:
        for item in entry.get("unresolved") or []:
            problems.append(f"{entry['method']} {entry['old_path']}: {item['old']} ({item.get('reason')})")
    for entry in validated.get("not_activated") or []:
        problems.append(f"{entry['method']} {entry['old_path']}: not activated ({', '.join(entry['problems'])})")
    for label in (validated.get("unpaired_endpoints") or {}).get("removed", []):
        problems.append(f"{label}: no new endpoint found")
    return problems

def main(argv=None):
    parser = argparse.ArgumentParser(description="Self-healing controller: watch the provider, repair the proxy.")
    parser.add_argument("--contract", required=True, help="the consumer contract (OpenAPI spec of the old version)")
    parser.add_argument("--provider-url", required=True)
    parser.add_argument("--proxy-url", required=True)
    parser.add_argument("--mapping", required=True, help="the mapping file the proxy reads (its HEAL_MAPPING)")
    parser.add_argument("--spec-url", help="default: <provider-url>/openapi.json")
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL, help="seconds between spec checks")
    parser.add_argument("--generator", default=DEFAULT_GENERATOR)
    parser.add_argument("--state-dir", help="events.jsonl, versions/, candidates/ (default: next to --mapping)")
    parser.add_argument("--once", action="store_true", help="check once and exit")
    args = parser.parse_args(argv)
    controller = Controller(
        _load_spec(args.contract), args.provider_url, args.proxy_url, args.mapping, spec_url=args.spec_url,
        generator=load_generator(args.generator), state_dir=args.state_dir,
    )
    try:
        controller.run(args.interval, once=args.once)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
