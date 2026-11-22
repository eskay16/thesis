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


def http_markdown(setups, samples, bodies, requests, warmup, repeats):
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
    if "direct" in medians:
        lines += ["", "## Overhead against direct (median over repeats)", "",
                  "| Setup | Mean | P50 | P95 | P99 |", "|---|---|---|---|---|"]
        for name in setups:
            if name == "direct":
                continue
            d = {k: medians[name][k] - medians["direct"][k] for k in ("mean", "p50", "p95", "p99")}
            lines.append(f"| {name} | {_fmt(d['mean'])} | {_fmt(d['p50'])} | {_fmt(d['p95'])} | {_fmt(d['p99'])} |")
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


def write_http(out, setups, samples, bodies, requests, warmup, repeats):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    md = http_markdown(setups, samples, bodies, requests, warmup, repeats)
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
