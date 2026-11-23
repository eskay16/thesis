import argparse
import csv
import json
import platform
import statistics
import sys
import time
import timeit
from datetime import datetime, timezone
from pathlib import Path

import yaml

from heal.transform import transform

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent

REQUESTS = 1000
WARMUP = 50
REPEATS = 3
TRANSFORM_NUMBER = 10000
TRANSFORM_REPEAT = 5
SYNTHETIC_FIELDS = 100
CLIENT_NUMBER = 20
CLIENT_REPEAT = 5

REAL_V2_RESPONSE = {"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}


class BadResponse(Exception):
    pass

def percentile(values, p):
    ordered = sorted(values)
    if not ordered:
        raise ValueError("no values")
    rank = (len(ordered) - 1) * p / 100
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)

def summary(times_ms):
    return {
        "n": len(times_ms),
        "mean": statistics.fmean(times_ms),
        "p50": percentile(times_ms, 50),
        "p95": percentile(times_ms, 95),
        "p99": percentile(times_ms, 99),
    }

def _check(response, url):
    if response.status_code != 200:
        raise BadResponse(f"{url} answered HTTP {response.status_code}")

def series(get, url, requests=REQUESTS, warmup=WARMUP, clock=time.perf_counter):
    for _ in range(warmup):
        _check(get(url), url)
    times = []
    for _ in range(requests):
        start = clock()
        response = get(url)
        times.append((clock() - start) * 1000)
        _check(response, url)
    return times

def _default_client():
    import httpx
    return httpx.Client(timeout=30)

def measure(setups, requests=REQUESTS, warmup=WARMUP, repeats=REPEATS, client_factory=_default_client,
            clock=time.perf_counter):
    samples, bodies = {}, {}
    for name, url in setups.items():
        with client_factory() as client:
            bodies[name] = client.get(url).json()
    for repeat in range(1, repeats + 1):
        for name, url in setups.items():
            with client_factory() as client:
                samples[(name, repeat)] = series(client.get, url, requests, warmup, clock)
    return samples, bodies

def synthetic_mapping(fields=SYNTHETIC_FIELDS):
    mapping = [{"old": f"field_{i}", "new": f"group_{i % 10}.item_{i}"} for i in range(fields)]
    response = {}
    for i in range(fields):
        response.setdefault(f"group_{i % 10}", {})[f"item_{i}"] = i
    return mapping, response

def transform_timing(mapping, response, number=TRANSFORM_NUMBER, repeat=TRANSFORM_REPEAT):
    runs = timeit.repeat(lambda: transform(response, mapping), number=number, repeat=repeat)
    per_call_us = [run / number * 1_000_000 for run in runs]
    return {"fields": len(mapping), "best_us": min(per_call_us), "median_us": statistics.median(per_call_us)}

def _sync_client_cycle():
    import httpx
    httpx.Client().close()

def _async_client_cycle():
    import asyncio
    import httpx

    async def cycle():
        await httpx.AsyncClient().aclose()

    asyncio.run(cycle())

def client_creation_timing(cycle, number=CLIENT_NUMBER, repeat=CLIENT_REPEAT):
    runs = timeit.repeat(cycle, number=number, repeat=repeat)
    per_client_ms = [run / number * 1000 for run in runs]
    return {"best_ms": min(per_client_ms), "median_ms": statistics.median(per_client_ms)}

def client_markdown(results):
    lines = [
        "# RQ3: cost of creating an HTTP client",
        "",
        f"Measured {datetime.now(timezone.utc).isoformat(timespec='seconds')} on {_machine()} with timeit "
        f"({CLIENT_NUMBER} clients per run, {CLIENT_REPEAT} runs); each client is created and closed. "
        "Times in milliseconds per client.",
        "",
        "| Client | Best | Median |",
        "|---|---|---|",
    ]
    for name, r in results.items():
        lines.append(f"| {name} | {_fmt(r['best_ms'])} | {_fmt(r['median_ms'])} |")
    return "\n".join(lines) + "\n"

def write_client(out, results):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    md = client_markdown(results)
    out.with_name(out.name + "_client.md").write_text(md)
    return md

def real_mapping(path):
    document = yaml.safe_load(Path(path).read_text())
    return document["endpoints"][0]["response_mappings"]

def _machine():
    return f"{platform.platform()}, Python {sys.version.split()[0]}"

def _fmt(x):
    return f"{x:.3f}"

def http_markdown(setups, samples, bodies, requests, warmup, repeats, baselines=None, notes=()):
    lines = [
        "# RQ3: latency (HTTP)",
        "",
        f"Measured {datetime.now(timezone.utc).isoformat(timespec='seconds')} on {_machine()}.",
        f"{requests} sequential requests per series after {warmup} warm-up requests, {repeats} repeats, "
        "one keep-alive client per series. Times in milliseconds, measured on the client.",
        "",
        "| Setup | URL | Repeat | Mean | P50 | P95 | P99 |",
        "|---|---|---|---|---|---|---|",
    ]
    for (name, repeat), times in samples.items():
        s = summary(times)
        lines.append(f"| {name} | {setups[name]} | {repeat} | {_fmt(s['mean'])} | {_fmt(s['p50'])} | "
                     f"{_fmt(s['p95'])} | {_fmt(s['p99'])} |")
    lines += ["", "## Median over repeats", "", "| Setup | Mean | P50 | P95 | P99 |", "|---|---|---|---|---|"]
    medians = {}
    for name in setups:
        per_repeat = [summary(samples[(name, r)]) for r in range(1, repeats + 1)]
        medians[name] = {k: statistics.median(s[k] for s in per_repeat) for k in ("mean", "p50", "p95", "p99")}
        m = medians[name]
        lines.append(f"| {name} | {_fmt(m['mean'])} | {_fmt(m['p50'])} | {_fmt(m['p95'])} | {_fmt(m['p99'])} |")
    if baselines:
        lines += ["", "## Overhead against the direct call to the same provider (median over repeats)", "",
                  "| Setup | Against | Mean | P50 | P95 | P99 |", "|---|---|---|---|---|---|"]
        for name, base in baselines.items():
            d = {k: medians[name][k] - medians[base][k] for k in ("mean", "p50", "p95", "p99")}
            lines.append(f"| {name} | {base} | {_fmt(d['mean'])} | {_fmt(d['p50'])} | {_fmt(d['p95'])} | "
                         f"{_fmt(d['p99'])} |")
    elif "direct" in medians:
        lines += ["", "## Overhead against direct (median over repeats)", "",
                  "| Setup | Mean | P50 | P95 | P99 |", "|---|---|---|---|---|"]
        for name in setups:
            if name == "direct":
                continue
            d = {k: medians[name][k] - medians["direct"][k] for k in ("mean", "p50", "p95", "p99")}
            lines.append(f"| {name} | {_fmt(d['mean'])} | {_fmt(d['p50'])} | {_fmt(d['p95'])} | {_fmt(d['p99'])} |")
    if notes:
        lines += ["", *notes]
    lines += ["", "## First response of each setup", ""]
    for name, body in bodies.items():
        lines.append(f"- {name}: `{json.dumps(body, ensure_ascii=False)}`")
    return "\n".join(lines) + "\n"

def transform_markdown(results):
    lines = [
        "# RQ3: transform() alone",
        "",
        f"Measured {datetime.now(timezone.utc).isoformat(timespec='seconds')} on {_machine()} with timeit "
        f"({TRANSFORM_NUMBER} calls per run, {TRANSFORM_REPEAT} runs). Times in microseconds per call.",
        "",
        "| Mapping | Fields | Best | Median |",
        "|---|---|---|---|",
    ]
    for name, r in results.items():
        lines.append(f"| {name} | {r['fields']} | {_fmt(r['best_us'])} | {_fmt(r['median_us'])} |")
    return "\n".join(lines) + "\n"

def write_http(out, setups, samples, bodies, requests, warmup, repeats, baselines=None, notes=()):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    md = http_markdown(setups, samples, bodies, requests, warmup, repeats, baselines, notes)
    out.with_name(out.name + "_http.md").write_text(md)
    with open(out.with_name(out.name + "_http_raw.csv"), "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["setup", "repeat", "request", "ms"])
        for (name, repeat), times in samples.items():
            for i, ms in enumerate(times, start=1):
                writer.writerow([name, repeat, i, f"{ms:.6f}"])
    return md

def write_transform(out, results):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    md = transform_markdown(results)
    out.with_name(out.name + "_transform.md").write_text(md)
    return md

RECORDING_NOTES = (
    "Setups (D34): `proxy_*` is the proxy measured for RQ3 (no recording); `recording_*` is the same proxy with "
    "`HEAL_CONTRACT=specs/v1.json` (the self-healing configuration). `*_mapped` = `/users/1` rewritten to v2 and "
    "transformed; `*_passthrough` = `/customers/1`, not a contract endpoint, forwarded unchanged; "
    "`recording_contract_passthrough` = `/users/1` on a proxy with no mapping in front of v1, so the response is "
    "parsed, checked against the contract and remembered (the state before any change).",
)


def recording(args):
    import tempfile
    from benchmark.recovery import start, stop, uvicorn, wait_ready

    base = args.base_port
    ports = {"proxy": base, "v1": base + 1, "v2": base + 2, "recording": base + 3, "recording_v1": base + 4}
    url = {name: f"http://127.0.0.1:{port}" for name, port in ports.items()}
    contract = str(REPO / "specs" / "v1.json")
    generated = str(REPO / "mappings" / "v1_v2.generated.yaml")
    logs = Path(tempfile.mkdtemp(prefix="heal_latency_"))
    env_mapped = {"HEAL_MAPPING": generated, "HEAL_TARGET_URL": url["v2"]}
    servers = {
        "v1": ("providers.v1:app", {}),
        "v2": ("providers.v2:app", {}),
        "proxy": ("proxy.main:app", env_mapped),
        "recording": ("proxy.main:app", {**env_mapped, "HEAL_CONTRACT": contract}),
        "recording_v1": ("proxy.main:app", {"HEAL_MAPPING": str(logs / "none.yaml"),
                                             "HEAL_TARGET_URL": url["v1"], "HEAL_CONTRACT": contract}),
    }
    setups = {
        "direct": url["v2"] + "/customers/1",
        "proxy_mapped": url["proxy"] + "/users/1",
        "proxy_passthrough": url["proxy"] + "/customers/1",
        "recording_mapped": url["recording"] + "/users/1",
        "recording_passthrough": url["recording"] + "/customers/1",
        "direct_v1": url["v1"] + "/users/1",
        "recording_contract_passthrough": url["recording_v1"] + "/users/1",
    }
    baselines = {name: "direct" for name in setups if name not in ("direct", "direct_v1")}
    baselines["recording_contract_passthrough"] = "direct_v1"
    processes = []
    try:
        for name, (app, env) in servers.items():
            processes.append(start(uvicorn(app, ports[name]), logs / f"{name}.log", env=env))
        for name in servers:
            wait_ready(url[name] + "/openapi.json" if name.startswith("v") else url[name] + "/_heal/samples")
        samples, bodies = measure(setups, args.requests, args.warmup, args.repeats)
        remembered = __import__("httpx").get(url["recording_v1"] + "/_heal/samples").json()
    finally:
        for process in processes:
            stop(process)
    notes = RECORDING_NOTES + (
        f"Remembered by `recording_contract_passthrough` at the end (evidence that recording was on): "
        f"`{json.dumps(remembered, ensure_ascii=False)}`",)
    return write_http(args.out, setups, samples, bodies, args.requests, args.warmup, args.repeats, baselines, notes)

def main(argv=None):
    parser = argparse.ArgumentParser(description="RQ3 latency measurements.")
    sub = parser.add_subparsers(dest="command", required=True)
    http = sub.add_parser("http")
    http.add_argument("--direct", required=True)
    http.add_argument("--proxy", required=True)
    http.add_argument("--passthrough")
    http.add_argument("--requests", type=int, default=REQUESTS)
    http.add_argument("--warmup", type=int, default=WARMUP)
    http.add_argument("--repeats", type=int, default=REPEATS)
    http.add_argument("--out", default=ROOT / "results" / "latency")
    rec = sub.add_parser("recording", help="proxy with and without recording, servers started here (D34)")
    rec.add_argument("--requests", type=int, default=REQUESTS)
    rec.add_argument("--warmup", type=int, default=WARMUP)
    rec.add_argument("--repeats", type=int, default=REPEATS)
    rec.add_argument("--base-port", type=int, default=8000, help="uses this port and the next four")
    rec.add_argument("--out", default=ROOT / "results" / "latency_recording")
    cl = sub.add_parser("client")
    cl.add_argument("--out", default=ROOT / "results" / "latency")
    tr = sub.add_parser("transform")
    tr.add_argument("--mapping", default=REPO / "mappings" / "v1_v2.generated.yaml")
    tr.add_argument("--out", default=ROOT / "results" / "latency")
    args = parser.parse_args(argv)

    if args.command == "http":
        setups = {"direct": args.direct, "proxy_mapped": args.proxy}
        if args.passthrough:
            setups["proxy_passthrough"] = args.passthrough
        samples, bodies = measure(setups, args.requests, args.warmup, args.repeats)
        print(write_http(args.out, setups, samples, bodies, args.requests, args.warmup, args.repeats))
    elif args.command == "recording":
        print(recording(args))
    elif args.command == "client":
        results = {
            "httpx.Client() (what httpx.get() creates per call)": client_creation_timing(_sync_client_cycle),
            "httpx.AsyncClient()": client_creation_timing(_async_client_cycle),
        }
        print(write_client(args.out, results))
    else:
        mapping, response = synthetic_mapping()
        results = {
            "real (v1_v2.generated.yaml)": transform_timing(real_mapping(args.mapping), REAL_V2_RESPONSE),
            f"synthetic ({SYNTHETIC_FIELDS} fields)": transform_timing(mapping, response),
        }
        print(write_transform(args.out, results))

if __name__ == "__main__":
    main()
