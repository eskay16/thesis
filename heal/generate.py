"""Rule-based candidate generator (week 5).

Turns two OpenAPI specs into a mapping YAML for the proxy:
  step 2  pair removed endpoints with added endpoints (renames) and map their path parameters;
  step 3  match old response fields to new response fields;
  step 4  write the mapping, with a confidence on every decision and the fields left unresolved.
"""

import argparse
import json
from pathlib import Path

import yaml

from heal.detect import diff_specs, extract_endpoints
from heal.score_pair import name_similarity, score_pair, split_name  # split_name re-exported

# --- Thresholds --------------------------------------------------------------
# Swept in week 8 on my own services only, never on the benchmark (D9).

# Field matching (step 3)
MIN_FIELD_SCORE = 0.6     # best candidate below this: the old field stays unmapped
AMBIGUITY_GAP = 0.05      # best and second-best closer than this: ambiguous, not mapped

# Endpoint pairing (step 2)
MIN_ENDPOINT_SCORE = 0.5  # a removed/added pair below this is not treated as a rename
PATH_NAME_WEIGHT = 0.1    # path-name similarity is a weak extra signal next to field overlap

# Reasons a field is left unresolved
NO_CANDIDATE = "no_candidate"        # no new field of the same type is left
BELOW_MIN_SCORE = "below_min_score"
AMBIGUOUS = "ambiguous"

_ROUND = 4


# --- Step 3: field matching ---------------------------------------------------

def _ranked_candidates(old_path, old_type, new_fields, available):
    scored = [
        (score_pair(old_path, old_type, new_path, new_fields[new_path]), new_path)
        for new_path in available
    ]
    scored = [(s, n) for s, n in scored if s > 0]
    scored.sort(key=lambda item: (-item[0], item[1]))
    return scored


def match_fields(old_fields, new_fields):
    """Match old response fields to new ones.

    old_fields / new_fields: {field_path: type}, as produced by detect.extract_endpoints.
    Returns (mappings, unresolved):
      mappings:   [{"old", "new", "confidence"}], in the order of old_fields;
      unresolved: [{"old", "reason", "candidates"}], in the order of old_fields.

    Rules, applied to the old field whose best remaining candidate scores highest first:
      - no candidate of the same type left       -> unresolved, no_candidate;
      - best score < MIN_FIELD_SCORE             -> unresolved, below_min_score;
      - best - second-best < AMBIGUITY_GAP       -> unresolved, ambiguous (the new field stays available);
      - otherwise mapped, and the new field is no longer available (one-to-one).
    """
    old_fields = old_fields or {}
    new_fields = new_fields or {}
    available = set(new_fields)
    pending = list(old_fields)
    decided = {}

    while pending:
        ranked = {
            old: _ranked_candidates(old, old_fields[old], new_fields, available)
            for old in pending
        }
        # Highest-scoring old field first; ties broken by name for deterministic output.
        old = min(pending, key=lambda o: (-(ranked[o][0][0] if ranked[o] else 0.0), o))
        candidates = ranked[old]
        pending.remove(old)

        shown = [{"new": n, "score": round(s, _ROUND)} for s, n in candidates[:2]]
        if not candidates:
            decided[old] = {"old": old, "reason": NO_CANDIDATE, "candidates": []}
            continue

        best_score, best_new = candidates[0]
        if best_score < MIN_FIELD_SCORE:
            decided[old] = {"old": old, "reason": BELOW_MIN_SCORE, "candidates": shown}
        elif len(candidates) > 1 and best_score - candidates[1][0] < AMBIGUITY_GAP:
            decided[old] = {"old": old, "reason": AMBIGUOUS, "candidates": shown}
        else:
            decided[old] = {"old": old, "new": best_new, "confidence": round(best_score, _ROUND)}
            available.discard(best_new)

    mappings = [decided[o] for o in old_fields if "new" in decided[o]]
    unresolved = [decided[o] for o in old_fields if "reason" in decided[o]]
    return mappings, unresolved


# --- Step 2: endpoint pairing -------------------------------------------------

def _segments(path):
    return path.strip("/").split("/")


def _is_param(segment):
    return segment.startswith("{") and segment.endswith("}")


def _param_positions(path):
    """{segment index: parameter name} for every path parameter."""
    return {i: seg[1:-1] for i, seg in enumerate(_segments(path)) if _is_param(seg)}


def _static_words(path):
    return " ".join(seg for seg in _segments(path) if not _is_param(seg))


def map_path_params(old_path, new_path):
    """Map old parameter names to new ones by position, or None if the positions differ."""
    old_params, new_params = _param_positions(old_path), _param_positions(new_path)
    if old_params.keys() != new_params.keys():
        return None
    return {old_params[i]: new_params[i] for i in sorted(old_params)}


def score_endpoint_pair(old_endpoint, old_fields, new_endpoint, new_fields):
    """Score a removed/added endpoint pair as a possible rename.

    Hard filters: same method; same number of path parameters in the same positions.
    Main signal: the share of old response fields that find a match (field overlap).
    Weak signal: similarity of the static path words (`users` vs `customers`).
    Returns None if a hard filter fails, else a dict with the score and its parts.
    """
    (old_method, old_path), (new_method, new_path) = old_endpoint, new_endpoint
    if old_method.lower() != new_method.lower():
        return None
    path_params = map_path_params(old_path, new_path)
    if path_params is None:
        return None

    mappings, unresolved = match_fields(old_fields, new_fields)
    overlap = len(mappings) / len(old_fields) if old_fields else 0.0
    path_sim = name_similarity(_static_words(old_path), _static_words(new_path))
    score = (overlap + PATH_NAME_WEIGHT * path_sim) / (1 + PATH_NAME_WEIGHT)
    return {
        "score": score,
        "overlap": overlap,
        "path_similarity": path_sim,
        "path_params": path_params,
        "mappings": mappings,
        "unresolved": unresolved,
    }


def pair_endpoints(removed, added, old_endpoints, new_endpoints):
    """One-to-one pairing of removed and added endpoints, highest score first.

    Returns (pairs, unpaired_removed, unpaired_added); pairs are (old_endpoint, new_endpoint, result).
    """
    candidates = []
    for old in removed:
        for new in added:
            result = score_endpoint_pair(old, old_endpoints[old] or {}, new, new_endpoints[new] or {})
            if result is not None and result["score"] >= MIN_ENDPOINT_SCORE:
                candidates.append((result["score"], old, new, result))
    candidates.sort(key=lambda c: (-c[0], c[1], c[2]))

    pairs, used_old, used_new = [], set(), set()
    for _, old, new, result in candidates:
        if old in used_old or new in used_new:
            continue
        pairs.append((old, new, result))
        used_old.add(old)
        used_new.add(new)

    unpaired_removed = [e for e in removed if e not in used_old]
    unpaired_added = [e for e in added if e not in used_new]
    return pairs, unpaired_removed, unpaired_added


# --- Step 4: mapping document ---------------------------------------------------

def _endpoint_entry(old, new, path_params, confidence, mappings, unresolved):
    entry = {
        "method": old[0].upper(),
        "old_path": old[1],
        "new_path": new[1],
    }
    if any(k != v for k, v in path_params.items()):
        entry["path_params"] = path_params
    entry["confidence"] = round(confidence, _ROUND)
    entry["response_mappings"] = mappings
    if unresolved:
        entry["unresolved"] = unresolved
    return entry


def _endpoint_label(endpoint):
    method, path = endpoint
    return f"{method.upper()} {path}"


def generate_mapping(old_spec, new_spec, metadata=None):
    """Build the mapping document (a dict) from two parsed specs."""
    old_endpoints = extract_endpoints(old_spec)
    new_endpoints = extract_endpoints(new_spec)
    diff = diff_specs(old_spec, new_spec)

    entries = []

    # Common endpoints whose response changed: same path, field matching only.
    for endpoint, changes in diff["common_endpoints"].items():
        if not changes["removed_fields"]:
            continue
        mappings, unresolved = match_fields(old_endpoints[endpoint], new_endpoints[endpoint])
        identity = {p: p for p in _param_positions(endpoint[1]).values()}
        entries.append(_endpoint_entry(endpoint, endpoint, identity, 1.0, mappings, unresolved))

    # Removed + added endpoints: decide which are renames (D4).
    pairs, unpaired_removed, unpaired_added = pair_endpoints(
        diff["removed_endpoints"], diff["added_endpoints"], old_endpoints, new_endpoints
    )
    for old, new, result in pairs:
        entries.append(_endpoint_entry(
            old, new, result["path_params"], result["score"], result["mappings"], result["unresolved"]
        ))

    document = dict(metadata or {})
    document["endpoints"] = entries
    if unpaired_removed or unpaired_added:
        document["unpaired_endpoints"] = {
            "removed": [_endpoint_label(e) for e in unpaired_removed],
            "added": [_endpoint_label(e) for e in unpaired_added],
        }
    return document


def _default_metadata(old_spec, new_spec):
    servers = new_spec.get("servers") or [{}]
    return {
        "provider": new_spec.get("info", {}).get("title"),
        "consumer_version": old_spec.get("info", {}).get("version"),
        "provider_version": new_spec.get("info", {}).get("version"),
        "target_url": servers[0].get("url"),
    }


class _IndentedDumper(yaml.SafeDumper):
    """Indent list items under their key, like the hand-written mapping files."""

    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def _dump(document):
    """Header block, a blank line, then the rest (same layout as the hand-written files)."""
    header = {k: v for k, v in document.items() if k not in ("endpoints", "unpaired_endpoints")}
    body = {k: v for k, v in document.items() if k in ("endpoints", "unpaired_endpoints")}
    options = dict(Dumper=_IndentedDumper, sort_keys=False, allow_unicode=True)
    return yaml.dump(header, **options) + "\n" + yaml.dump(body, **options)


def _load_spec(path):
    path = Path(path)
    with open(path) as f:
        return yaml.safe_load(f) if path.suffix in {".yaml", ".yml"} else json.load(f)


def generate(old_spec_path, new_spec_path, out_path=None, **metadata):
    """Generate the mapping YAML for two spec files and write it.

    metadata overrides the header fields (provider, consumer_version, provider_version, target_url).
    The specs rarely carry them (FastAPI writes title "FastAPI" and no servers), so pass them in.
    Default output: mappings/<old>_<new>.generated.yaml next to the old spec's parent folder.
    """
    old_spec, new_spec = _load_spec(old_spec_path), _load_spec(new_spec_path)
    header = _default_metadata(old_spec, new_spec)
    header.update({k: v for k, v in metadata.items() if v is not None})

    document = generate_mapping(old_spec, new_spec, header)

    if out_path is None:
        old_p, new_p = Path(old_spec_path), Path(new_spec_path)
        out_path = old_p.resolve().parent.parent / "mappings" / f"{old_p.stem}_{new_p.stem}.generated.yaml"
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(_dump(document))
    return document


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate a proxy mapping YAML from two OpenAPI specs.")
    parser.add_argument("old_spec")
    parser.add_argument("new_spec")
    parser.add_argument("-o", "--out")
    parser.add_argument("--provider")
    parser.add_argument("--consumer-version", type=yaml.safe_load)
    parser.add_argument("--provider-version", type=yaml.safe_load)
    parser.add_argument("--target-url")
    args = parser.parse_args(argv)
    generate(
        args.old_spec, args.new_spec, args.out,
        provider=args.provider,
        consumer_version=args.consumer_version,
        provider_version=args.provider_version,
        target_url=args.target_url,
    )


if __name__ == "__main__":
    main()
