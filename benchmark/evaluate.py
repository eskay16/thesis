import argparse
import csv
import importlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from benchmark.mutate import CHANGE_TYPES, CHANGES, MAP, REFUSE, TRAPS, load_spec
from heal.validate import ACCEPT as ACCEPT_INCONCLUSIVE
from heal.validate import REFUSE as REFUSE_INCONCLUSIVE
from heal.validate import validate_document

CORRECT, WRONG, REFUSED, ERROR = "correct", "wrong", "refused", "error"
OUTCOMES = (CORRECT, WRONG, REFUSED, ERROR)

DEV, TEST, ALL = "dev", "test", "all"
TEST_PREFIX = "guru_"

DEFAULT_GENERATOR = "heal.generate:generate_mapping"
ROOT = Path(__file__).resolve().parent


def load_generator(target):
    module, _, name = target.partition(":")
    return getattr(importlib.import_module(module), name)


def split_of(spec_name):
    return TEST if spec_name.startswith(TEST_PREFIX) else DEV


def _non_identity(params):
    return {k: v for k, v in (params or {}).items() if k != v}


def score_case(truth, generated):
    change = truth["change"]
    expected_entry = truth["endpoints"][0]
    method, old_path = expected_entry["method"].upper(), expected_entry["old_path"]
    entry = next(
        (e for e in generated.get("endpoints", [])
         if e["method"].upper() == method and e["old_path"] == old_path),
        None,
    )

    expected = {m["old"]: m["new"] for m in expected_entry["response_mappings"]}
    produced = {m["old"]: m["new"] for m in entry["response_mappings"]} if entry else {}
    unresolved = {u["old"]: u["reason"] for u in entry.get("unresolved", [])} if entry else {}

    problems = []
    if entry is not None:
        if entry["new_path"] != expected_entry["new_path"]:
            problems.append(f"paired with {entry['new_path']} (expected {expected_entry['new_path']})")
        elif _non_identity(entry.get("path_params")) != _non_identity(expected_entry.get("path_params")):
            problems.append(f"path_params {entry.get('path_params')} (expected {expected_entry.get('path_params')})")
    endpoint_wrong = bool(problems)
    for old, new in produced.items():
        if old not in expected:
            problems.append(f"{old} -> {new} (expected no mapping)")
        elif expected[old] != new:
            problems.append(f"{old} -> {new} (expected {expected[old]})")
    if problems:
        return WRONG, "wrong_endpoint" if endpoint_wrong else "wrong_field", "; ".join(problems)

    if change["expected"] == REFUSE:
        reasons = sorted({unresolved.get(f, "no_entry" if entry is None else "not_mapped") for f in change["refuse"]})
        return CORRECT, ",".join(reasons), ""

    missing = [t for t in change["targets"] if produced.get(t) != expected[t]]
    if not missing:
        return CORRECT, "", ""
    if entry is None:
        reason = "unpaired" if expected_entry["new_path"] != old_path else "no_entry"
        return REFUSED, reason, ""
    reasons = Counter(unresolved.get(f, "not_mapped") for f in missing)
    detail = "; ".join(f"{f}: {unresolved.get(f, 'not_mapped')}" for f in missing)
    return REFUSED, ",".join(sorted(reasons)), detail


def samples_from(data):
    def samples_for(entry):
        old = f"{entry.get('method', '').upper()} {entry.get('old_path')}"
        new = f"{entry.get('method', '').upper()} {entry.get('new_path')}"
        if old != data["old_endpoint"] or new != data["new_endpoint"]:
            return []
        return [(s["old"], s["new"]) for s in data["samples"]]
    return samples_for


def run(cases_dir=ROOT / "cases", generator=DEFAULT_GENERATOR, split=ALL, validate=None):
    cases_dir = Path(cases_dir)
    generate = load_generator(generator) if isinstance(generator, str) else generator
    index = yaml.safe_load((cases_dir / "index.json").read_text())
    rows = []
    for case in index["cases"]:
        if split != ALL and split_of(case["spec"]) != split:
            continue
        truth = yaml.safe_load((cases_dir / case["truth"]).read_text())
        old_spec = load_spec(cases_dir / truth["old_spec"])
        new_spec = load_spec(cases_dir / truth["new_spec"])
        generated = {}
        try:
            generated = generate(old_spec, new_spec)
            if validate:
                data = json.loads((cases_dir / case["truth"]).with_name("data.json").read_text())
                generated = validate_document(generated, samples_from(data), validate)
            outcome, reason, detail = score_case(truth, generated)
        except Exception as e:
            if getattr(e, "abort_run", False):
                raise
            outcome, reason, detail = ERROR, getattr(e, "reason", "generator_error"), f"{type(e).__name__}: {e}"
        llm = generated.get("llm") or {}
        usage = llm.get("usage") or {}
        rows.append({
            "id": case["id"], "split": split_of(case["spec"]), "spec": case["spec"], "type": case["type"],
            "variant": case["variant"],
            "expected": truth["change"]["expected"], "description": truth["change"]["description"],
            "outcome": outcome, "reason": reason, "detail": detail,
            "checks": json.dumps(llm.get("checks"), sort_keys=True) if llm else "",
            "tokens": usage.get("total_tokens", "") if usage else "",
            "validation": json.dumps(generated.get("validation", {}).get("counts"), sort_keys=True)
            if generated.get("validation") else "",
            "settings": json.dumps({k: llm.get(k) for k in ("model", "reasoning_effort", "prompt_version", "type_check")
                                    if llm.get(k) is not None}, sort_keys=True) if llm else "",
        })
    return rows


def _counts(rows):
    c = Counter(r["outcome"] for r in rows)
    n = len(rows)
    acc = f"{100 * c[CORRECT] / n:.1f}%" if n else "-"
    return [str(n), str(c[CORRECT]), str(c[WRONG]), str(c[REFUSED]), str(c[ERROR]), acc]


def _table(header, body):
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in body]
    return "\n".join(lines)


def results_markdown(rows, generator=DEFAULT_GENERATOR, split=ALL, validate=None):
    by_type = defaultdict(list)
    for r in rows:
        by_type[r["type"]].append(r)
    cols = ["Cases", "Correct", "Wrong", "Refused", "Error", "Accuracy"]

    main = []
    for t in CHANGE_TYPES:
        if by_type[t]:
            main.append([t, MAP if t in CHANGES else REFUSE] + _counts(by_type[t]))
    changes = [r for r in rows if r["type"] in CHANGES]
    traps = [r for r in rows if r["type"] in TRAPS]
    main.append(["**all changes**", MAP] + _counts(changes))
    main.append(["**all traps**", REFUSE] + _counts(traps))
    main.append(["**all**", ""] + _counts(rows))

    by_variant = defaultdict(list)
    for r in rows:
        by_variant[(r["type"], r["variant"])].append(r)
    variants = [[t, v] + _counts(rs) for (t, v), rs in sorted(by_variant.items(),
                key=lambda kv: (CHANGE_TYPES.index(kv[0][0]), kv[0][1]))]

    by_spec = defaultdict(list)
    for r in rows:
        by_spec[r["spec"]].append(r)
    specs = [[s] + _counts(rs) for s, rs in sorted(by_spec.items())]

    reasons = Counter((r["type"], r["outcome"], r["reason"]) for r in rows if r["outcome"] != CORRECT)
    reason_rows = [[t, o, reason or "-", str(n)] for (t, o, reason), n in
                   sorted(reasons.items(), key=lambda kv: (CHANGE_TYPES.index(kv[0][0]), kv[0][1], kv[0][2]))]

    checks = Counter()
    verdicts = Counter()
    settings = set()
    tokens = 0
    for r in rows:
        if r.get("checks"):
            checks.update(json.loads(r["checks"]))
        if r.get("validation"):
            verdicts.update(json.loads(r["validation"]))
        if r.get("settings") and '"model"' in r["settings"]:
            settings.add(r["settings"])
        if isinstance(r.get("tokens"), int):
            tokens += r["tokens"]

    out = io.StringIO()
    out.write(f"# Benchmark results: `{generator}`, {split} split\n\n")
    out.write(f"{len(rows)} cases. For traps the correct answer is to refuse, so a refused trap counts as correct. "
              "Error means the generator crashed; it is never counted as a refusal.\n\n")
    if settings:
        out.write("Generator settings: " + "; ".join(sorted(settings)) + "\n\n")
    if validate:
        out.write(f"Validated against the case data before scoring; inconclusive verdicts: {validate}.\n\n")
    out.write("## By change type\n\n" + _table(["Change", "Expected"] + cols, main) + "\n\n")
    out.write("## By variant\n\n" + _table(["Change", "Variant"] + cols, variants) + "\n\n")
    out.write("## By base spec\n\n" + _table(["Spec"] + cols, specs) + "\n\n")
    if checks:
        check_rows = [[name, str(n)] for name, n in sorted(checks.items())]
        out.write("## Generator checks\n\n" + _table(["Check", "Count"], check_rows) + "\n\n")
        out.write(f"Tokens used (from the responses, including cached ones): {tokens}\n\n")
    if verdicts:
        verdict_rows = [[name, str(verdicts[name])] for name in ("confirmed", "contradicted", "inconclusive", "dropped")]
        out.write("## Validation verdicts (field mappings)\n\n" + _table(["Verdict", "Count"], verdict_rows) + "\n\n")
    if reason_rows:
        out.write("## Why cases were not correct\n\n" + _table(["Change", "Outcome", "Reason", "Cases"], reason_rows)
                  + "\n")
    return out.getvalue()


def write_results(rows, out_base, generator=DEFAULT_GENERATOR, split=ALL, validate=None):
    out_base = Path(out_base)
    out_base.parent.mkdir(parents=True, exist_ok=True)
    md = results_markdown(rows, generator, split, validate)
    out_base.with_name(out_base.name + ".md").write_text(md)
    with open(out_base.with_name(out_base.name + "_cases.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["id"])
        writer.writeheader()
        writer.writerows(rows)
    return md


def main(argv=None):
    parser = argparse.ArgumentParser(description="Evaluate a mapping generator on the benchmark.")
    parser.add_argument("--cases", default=ROOT / "cases")
    parser.add_argument("--generator", default=DEFAULT_GENERATOR, help="module:function, e.g. heal.generate:generate_mapping")
    parser.add_argument("--split", choices=(DEV, TEST, ALL), default=TEST)
    parser.add_argument("--validate", choices=(REFUSE_INCONCLUSIVE, ACCEPT_INCONCLUSIVE),
                        help="validate against the case data; what to do with inconclusive verdicts")
    parser.add_argument("--out", default=ROOT / "results" / "rule_based")
    args = parser.parse_args(argv)
    rows = run(args.cases, args.generator, args.split, args.validate)
    out = Path(args.out)
    print(write_results(rows, out.with_name(f"{out.name}_{args.split}"), args.generator, args.split, args.validate))


if __name__ == "__main__":
    main()
