import argparse
import csv
import json
import os
import random
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "specs" / "v1.json"

V1_USERS = {
    1: {"id": 1, "customer_name": "Anna Smith", "amount": 99.9},
    2: {"id": 2, "customer_name": "John Doe", "amount": 250.0},
    3: {"id": 3, "customer_name": "Maria Garcia", "amount": 0.0},
}

CORRECT, ERROR, WRONG, UNAVAILABLE = "correct", "error", "wrong", "unavailable"


def start(args, log_path, env=None, show=False):
    out = None if show else open(log_path, "w")
    return subprocess.Popen(
        [sys.executable, *args], cwd=ROOT, env={**os.environ, "PYTHONUNBUFFERED": "1", **(env or {})},
        stdout=out, stderr=subprocess.STDOUT if out else None,
    )

def uvicorn(app, port):
    return ["-m", "uvicorn", app, "--host", "127.0.0.1", "--port", str(port), "--no-access-log",
            "--log-level", "warning"]

def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

def wait_ready(url, timeout=20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=1.0).status_code < 500:
                return time.time()
        except httpx.RequestError:
            pass
        time.sleep(0.02)
    raise RuntimeError(f"{url} did not come up within {timeout} s")

class Consumer(threading.Thread):

    def __init__(self, proxy_url, period, show=False):
        super().__init__(daemon=True)
        self.proxy_url, self.period, self.show = proxy_url, period, show
        self.requests = []
        self.stopped = threading.Event()

    def run(self):
        with httpx.Client(timeout=2.0) as client:
            n = 0
            while not self.stopped.is_set():
                user_id = n % len(V1_USERS) + 1
                n += 1
                started = time.time()
                try:
                    response = client.get(f"{self.proxy_url}/users/{user_id}")
                    status = response.status_code
                    if status == 200:
                        outcome = CORRECT if response.json() == V1_USERS[user_id] else WRONG
                    elif status == 502:
                        outcome = UNAVAILABLE
                    else:
                        outcome = ERROR
                    detail = response.text[:80]
                except httpx.RequestError as error:
                    status, outcome, detail = None, UNAVAILABLE, type(error).__name__
                finished = time.time()
                self.requests.append({"start": started, "end": finished, "user_id": user_id,
                                      "status": status, "outcome": outcome})
                if self.show:
                    mark = {CORRECT: "OK  ", ERROR: "FAIL", WRONG: "WRONG", UNAVAILABLE: "DOWN"}[outcome]
                    stamp = time.strftime("%H:%M:%S", time.localtime(finished)) + f".{int(finished * 10) % 10}"
                    print(f"[consumer]   {stamp} {mark} GET /users/{user_id} -> {status} {detail}", flush=True)
                self.stopped.wait(max(0.0, self.period - (finished - started)))

def read_events(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

def first(items, condition):
    return next((item for item in items if condition(item)), None)

def one_run(args, show=False, rng=None):
    provider_url = f"http://127.0.0.1:{args.provider_port}"
    proxy_url = f"http://127.0.0.1:{args.proxy_port}"
    state = Path(tempfile.mkdtemp(prefix="heal_recovery_"))
    mapping = state / "active.yaml"
    say = (lambda text: print(f"\n=== {text}\n", flush=True)) if show else (lambda text: None)
    processes = {}
    try:
        say(f"starting provider v1 on {provider_url}")
        processes["provider"] = start(uvicorn("providers.v1:app", args.provider_port), state / "v1.log")
        wait_ready(provider_url + "/openapi.json")
        say(f"starting proxy on {proxy_url} (no mapping, pass-through, remembering correct responses)")
        processes["proxy"] = start(uvicorn("proxy.main:app", args.proxy_port), state / "proxy.log", env={
            "HEAL_MAPPING": str(mapping), "HEAL_TARGET_URL": provider_url, "HEAL_CONTRACT": str(CONTRACT)})
        wait_ready(proxy_url + "/_heal/samples")
        say(f"starting controller (checks the provider's spec every {args.interval} s)")
        processes["controller"] = start(
            ["-m", "heal.controller", "--contract", str(CONTRACT), "--provider-url", provider_url,
             "--proxy-url", proxy_url, "--mapping", str(mapping), "--interval", str(args.interval),
             "--generator", args.generator],
            state / "controller.log", show=show)

        say("consumer (written against v1) starts calling the proxy")
        consumer = Consumer(proxy_url, args.period, show=show)
        consumer.start()
        jitter = rng.uniform(0, args.jitter) if rng else 0.0
        time.sleep(args.warmup + jitter)

        say("DEPLOYMENT: stopping v1, starting v2 on the same port")
        t_stop = time.time()
        stop(processes.pop("provider"))
        processes["provider"] = start(uvicorn("providers.v2:app", args.provider_port), state / "v2.log")
        t_deploy = wait_ready(provider_url + "/openapi.json")
        say(f"v2 is up ({t_deploy - t_stop:.2f} s after v1 was stopped)")
        time.sleep(args.after)
        consumer.stopped.set()
        consumer.join()
    finally:
        for process in processes.values():
            stop(process)

    events = read_events(state / "events.jsonl")
    requests = consumer.requests
    after_deploy = [r for r in requests if r["end"] >= t_deploy]
    repaired = first(after_deploy, lambda r: r["outcome"] == CORRECT)
    detected = first(events, lambda e: e["event"] == "change_detected" and e["ts"] >= t_stop)
    activated = first(events, lambda e: e["event"] == "activated" and e["ts"] >= t_stop)
    failed_after_deploy = [r for r in after_deploy if repaired is None or r["end"] < repaired["end"]]
    after_repair = [r for r in requests if repaired is not None and r["end"] >= repaired["end"]]

    def since_deploy(ts):
        return None if ts is None else round(ts - t_deploy, 3)

    result = {
        "jitter_s": round(jitter, 3),
        "deploy_gap_s": round(t_deploy - t_stop, 3),
        "time_to_recovery_s": since_deploy(repaired["end"] if repaired else None),
        "detection_s": since_deploy(detected["ts"] if detected else None),
        "repair_s": round(activated["ts"] - detected["ts"], 3) if detected and activated else None,
        "activated_s": since_deploy(activated["ts"] if activated else None),
        "failed_after_deploy": len(failed_after_deploy),
        "unavailable_during_gap": sum(1 for r in requests if t_stop <= r["end"] < t_deploy and r["outcome"] == UNAVAILABLE),
        "wrong_responses": sum(1 for r in requests if r["outcome"] == WRONG),
        "correct_after_repair": f"{sum(r['outcome'] == CORRECT for r in after_repair)}/{len(after_repair)}",
        "requests": len(requests),
        "state_dir": str(state),
    }
    timeline = [{**r, "t_rel_deploy": round(r["end"] - t_deploy, 3)} for r in requests]
    return result, timeline, events

SUMMARY_FIELDS = ("time_to_recovery_s", "detection_s", "repair_s", "deploy_gap_s", "failed_after_deploy")


def summarise(results):
    rows = []
    for field in SUMMARY_FIELDS:
        values = [r[field] for r in results if r[field] is not None]
        if not values:
            continue
        rows.append((field, statistics.median(values), statistics.mean(values), min(values), max(values)))
    return rows

def write_results(args, results, timelines):
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = [k for k in results[0] if k != "state_dir"]
    with open(f"{out}_runs.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["run", *fields])
        writer.writeheader()
        for i, r in enumerate(results, 1):
            writer.writerow({"run": i, **{k: r[k] for k in fields}})
    with open(f"{out}_requests.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["run", "t_rel_deploy", "user_id", "status", "outcome"])
        writer.writeheader()
        for i, timeline in enumerate(timelines, 1):
            for r in timeline:
                writer.writerow({"run": i, **{k: r[k] for k in ("t_rel_deploy", "user_id", "status", "outcome")}})

    lines = [
        "# Time to recovery (D32)",
        "",
        f"Runs: {len(results)}; controller interval {args.interval} s; consumer period {args.period} s; "
        f"warm-up {args.warmup} s plus a random 0-{args.jitter} s (seed {args.seed}); observed {args.after} s after deployment; generator `{args.generator}`.",
        f"Machine: {sys.platform}, Python {sys.version.split()[0]}; date {time.strftime('%Y-%m-%d')}.",
        "",
        "Times are seconds after v2 was up (first answer of `/openapi.json`).",
        "",
        "| Run | Jitter | Time to recovery | Detection | Repair | Deploy gap | Failed after deploy | Wrong responses | Correct after repair |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(results, 1):
        lines.append(f"| {i} | {r['jitter_s']} | {r['time_to_recovery_s']} | {r['detection_s']} | {r['repair_s']} | {r['deploy_gap_s']} "
                     f"| {r['failed_after_deploy']} | {r['wrong_responses']} | {r['correct_after_repair']} |")
    lines += ["", "| Measure (s, or requests) | Median | Mean | Min | Max |", "|---|---|---|---|---|"]
    for field, median, mean, low, high in summarise(results):
        lines.append(f"| {field} | {median:.3f} | {mean:.3f} | {low:.3f} | {high:.3f} |")
    lines += [
        "",
        "Detection = the controller's `change_detected` event; repair = `change_detected` to `activated` "
        "(generate, validate against remembered responses, write the mapping, reload the proxy). Failed after "
        "deploy = consumer requests answered after v2 was up and before the first repaired response. Wrong "
        "responses = HTTP 200 with data different from v1 (over the whole run).",
        "",
    ]
    Path(f"{out}.md").write_text("\n".join(lines))
    print("\n".join(lines))

def main(argv=None):
    parser = argparse.ArgumentParser(description="Measure time to recovery, or show the self-healing demo.")
    parser.add_argument("--demo", action="store_true", help="one run with live output, nothing written")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--interval", type=float, default=2.0, help="controller: seconds between spec checks")
    parser.add_argument("--period", type=float, default=0.1, help="consumer: seconds between requests")
    parser.add_argument("--warmup", type=float, default=5.0)
    parser.add_argument("--jitter", type=float, help="random extra warm-up, 0 to this many seconds, so the "
                        "deployment falls at a random point between two spec checks (default: the interval)")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--after", type=float, default=6.0, help="seconds observed after v2 is up")
    parser.add_argument("--generator", default="heal.generate:generate_mapping")
    parser.add_argument("--provider-port", type=int, default=8001)
    parser.add_argument("--proxy-port", type=int, default=8000)
    parser.add_argument("--out", default="benchmark/results/recovery")
    args = parser.parse_args(argv)
    if args.jitter is None:
        args.jitter = args.interval

    if args.demo:
        if args.period == 0.1:
            args.period = 0.5
        result, _, _ = one_run(args, show=True)
        print("\n=== result")
        for key, value in result.items():
            print(f"  {key}: {value}")
        return

    results, timelines = [], []
    rng = random.Random(args.seed)
    for i in range(args.runs):
        result, timeline, _ = one_run(args, rng=rng)
        print(f"run {i + 1}/{args.runs}: time to recovery {result['time_to_recovery_s']} s, "
              f"failed {result['failed_after_deploy']}, wrong {result['wrong_responses']}", flush=True)
        results.append(result)
        timelines.append(timeline)
    write_results(args, results, timelines)

if __name__ == "__main__":
    main()
