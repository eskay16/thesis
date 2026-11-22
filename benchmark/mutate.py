import argparse
import copy
import json
import os
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from benchmark import names as N
from benchmark.data import case_data
from heal.detect import HTTP_METHODS, extract_endpoints, pick_success_response, resolve_ref

SEED = 2026
CASES_PER_TYPE = 5
MIN_FIELDS = 2

FIELD_RENAME = "field_rename"
FIELD_RELOCATION = "field_relocation"
ENDPOINT_RENAME = "endpoint_rename"
RESPONSE_WRAPPER = "response_wrapper"
TRAP_UNRELATED = "trap_unrelated"
TRAP_NAME_SPLIT = "trap_name_split"
TRAP_TYPE_CHANGE = "trap_type_change"

CHANGES = (FIELD_RENAME, FIELD_RELOCATION, ENDPOINT_RENAME, RESPONSE_WRAPPER)
TRAPS = (TRAP_UNRELATED, TRAP_NAME_SPLIT, TRAP_TYPE_CHANGE)
CHANGE_TYPES = CHANGES + TRAPS

MAP, REFUSE = "map", "refuse"

ROOT = Path(__file__).resolve().parent


class MutationError(Exception):
    pass


@dataclass
class Mutation:
    change_type: str
    variant: str
    description: str
    old_spec: dict
    new_spec: dict
    old_endpoint: tuple
    new_endpoint: tuple
    mapping: dict
    targets: list
    refuse: list = field(default_factory=list)
    added: dict = field(default_factory=dict)
    path_params: dict = field(default_factory=dict)
    old_spec_changed: bool = False

    @property
    def expected(self):
        return REFUSE if self.change_type in TRAPS else MAP


def _schema_holder(spec, endpoint):
    method, path = endpoint
    success = pick_success_response(spec["paths"][path][method].get("responses", {}))

    def find(parent):
        if not isinstance(parent, dict):
            return None
        for value in parent.values():
            if not isinstance(value, dict):
                continue
            if "schema" in value:
                return value
            found = find(value)
            if found is not None:
                return found
        return None

    holder = find(success)
    if holder is None:
        raise MutationError("no response schema")
    return holder


def _inline(spec, schema, seen=()):
    if isinstance(schema, dict) and "$ref" in schema:
        ref = schema["$ref"]
        if ref in seen:
            raise MutationError(f"cyclic $ref {ref}")
        target = resolve_ref(spec, ref)
        if target is None:
            raise MutationError(f"unresolvable $ref {ref}")
        return _inline(spec, target, seen + (ref,))
    if not isinstance(schema, dict):
        return copy.deepcopy(schema)
    out = {k: copy.deepcopy(v) for k, v in schema.items() if k != "properties"}
    if "properties" in schema:
        out["properties"] = {k: _inline(spec, v, seen) for k, v in schema["properties"].items()}
    return out


def _inline_endpoint(spec, endpoint):
    holder = _schema_holder(spec, endpoint)
    holder["schema"] = _inline(spec, holder["schema"])
    return holder


def _locate(schema, field_path):
    node = schema
    *parents, leaf = field_path.split(".")
    for part in parents:
        node = node.get("properties", {}).get(part)
        if not isinstance(node, dict):
            raise MutationError(f"cannot locate {field_path}")
    if leaf not in node.get("properties", {}):
        raise MutationError(f"cannot locate {field_path}")
    return node, leaf


def _replace_property(parent, old_key, new_items):
    props = parent["properties"]
    taken = set(props) - {old_key}
    for key, _ in new_items:
        if key in taken:
            raise MutationError(f"property {key} already exists")
    items = list(props.items())
    i = [k for k, _ in items].index(old_key)
    items[i:i + 1] = new_items
    props.clear()
    props.update(items)
    required = parent.get("required")
    if isinstance(required, list) and old_key in required:
        j = required.index(old_key)
        required[j:j + 1] = [k for k, _ in new_items]


def _with_prefix(field_path, leaf):
    parent = field_path.rpartition(".")[0]
    return f"{parent}.{leaf}" if parent else leaf


def _leaf(field_path):
    return field_path.rpartition(".")[2]


def _identity(fields, exclude=()):
    return {f: f for f in fields if f not in exclude}


@dataclass
class Base:
    name: str
    spec: dict
    endpoints: dict
    style: str


def load_base(name, spec):
    all_endpoints = extract_endpoints(spec)
    usable = {
        ep: fields for ep, fields in sorted(all_endpoints.items())
        if ep[0] == "get" and fields and len(fields) >= MIN_FIELDS
    }
    leaves = [_leaf(f) for fields in usable.values() for f in fields]
    return Base(name, spec, usable, N.dominant_style(leaves))


def _leaf_style(leaf, spec_style):
    style = N.name_style(leaf)
    return spec_style if style == N.SINGLE else style


def rename_candidates(leaf, spec_style):
    ws = N.words(leaf)
    if not ws:
        return []
    style = _leaf_style(leaf, spec_style)
    out = []
    if len(ws) >= 2 and N.name_style(leaf) in (N.SNAKE, N.CAMEL, N.KEBAB):
        flipped = N.CAMEL if N.name_style(leaf) in (N.SNAKE, N.KEBAB) else N.SNAKE
        out.append(("case_style", N.render(ws, flipped)))
    last = ws[-1]
    if len(ws) == 1 and last in N.PREFIXES:
        out.extend(("prefix", N.render((p,) + ws, style)) for p in N.PREFIXES[last])
    if ws in N.SYNONYMS:
        out.append(("synonym", N.render(N.SYNONYMS[ws], style)))
    return [(v, new) for v, new in out if new != leaf]


def field_rename(base, endpoint, field_path, variant, new_leaf):
    fields = base.endpoints[endpoint]
    new_spec = copy.deepcopy(base.spec)
    holder = _inline_endpoint(new_spec, endpoint)
    parent, leaf = _locate(holder["schema"], field_path)
    _replace_property(parent, leaf, [(new_leaf, parent["properties"][leaf])])
    new_field = _with_prefix(field_path, new_leaf)
    mapping = _identity(fields)
    mapping[field_path] = new_field
    return Mutation(FIELD_RENAME, variant, f"{field_path} -> {new_field}", base.spec, new_spec,
                    endpoint, endpoint, mapping, [field_path])


def relocation_candidates(leaf, spec_style):
    ws = N.words(leaf)
    out = []
    if len(ws) >= 2 and ws[0].isalpha() and ws[0] not in N.NOT_A_PARENT:
        out.append(("under_own_prefix", ws[0], N.render(ws[1:], _leaf_style(leaf, spec_style))))
    out.extend(("under_generic_parent", parent, leaf) for parent in N.GROUP_PARENTS)
    return out


def field_relocation(base, endpoint, field_path, variant, parent_key, child_key):
    if "." in field_path:
        raise MutationError("only top-level fields are relocated")
    fields = base.endpoints[endpoint]
    new_spec = copy.deepcopy(base.spec)
    holder = _inline_endpoint(new_spec, endpoint)
    root, leaf = _locate(holder["schema"], field_path)
    wrapper = {"type": "object", "properties": {child_key: root["properties"][leaf]}}
    _replace_property(root, leaf, [(parent_key, wrapper)])
    new_field = f"{parent_key}.{child_key}"
    mapping = _identity(fields)
    mapping[field_path] = new_field
    return Mutation(FIELD_RELOCATION, variant, f"{field_path} -> {new_field}", base.spec, new_spec,
                    endpoint, endpoint, mapping, [field_path])


_SEGMENT_SPLIT = re.compile(r"([-_])")


def endpoint_rename_candidates(path):
    segments = path.strip("/").split("/")
    out = []
    for i, seg in enumerate(segments):
        if seg.startswith("{"):
            continue
        parts = _SEGMENT_SPLIT.split(seg)
        for j, part in enumerate(parts):
            if part.lower() in N.RESOURCES:
                new_parts = parts[:j] + [N.RESOURCES[part.lower()]] + parts[j + 1:]
                new_segments = segments[:i] + ["".join(new_parts)] + segments[i + 1:]
                out.append((i, part.lower(), N.RESOURCES[part.lower()], "/" + "/".join(new_segments)))
    return out


def _inline_path_params(item, operation):
    names = set()
    for params in (item.get("parameters", []), operation.get("parameters", [])):
        for p in params:
            if isinstance(p, dict) and p.get("in") == "path" and "name" in p:
                names.add(p["name"])
    return names


def _renamed_param(name, old_word, new_word):
    ws = N.words(name)
    old_one, new_one = N.singular_rename(old_word, new_word)
    olds = {old_word, old_one}
    if not olds & set(ws):
        return name
    new_ws = tuple(new_one if w in olds else w for w in ws)
    style = N.name_style(name)
    return N.render(new_ws, N.SNAKE if style == N.SINGLE else style)


def endpoint_rename(base, endpoint, old_word, new_word, new_path):
    method, path = endpoint
    if new_path in base.spec["paths"]:
        raise MutationError(f"{new_path} already exists")
    new_spec = copy.deepcopy(base.spec)
    item = new_spec["paths"][path]
    operation = item.pop(method)
    inline_params = _inline_path_params(item, operation)

    renames = {}
    for seg in path.strip("/").split("/"):
        if seg.startswith("{") and seg.endswith("}"):
            name = seg[1:-1]
            renames[name] = _renamed_param(name, old_word, new_word) if name in inline_params else name
    for name, new_name in renames.items():
        new_path = new_path.replace("{" + name + "}", "{" + new_name + "}")

    def rename_params(params):
        for p in params:
            if isinstance(p, dict) and p.get("in") == "path" and p.get("name") in renames:
                p["name"] = renames[p["name"]]

    rename_params(operation.get("parameters", []))
    new_item = {method: operation}
    if "parameters" in item:
        new_item["parameters"] = copy.deepcopy(item["parameters"])
        rename_params(new_item["parameters"])
    if not any(k in HTTP_METHODS for k in item):
        del new_spec["paths"][path]
    new_spec["paths"][new_path] = new_item

    fields = base.endpoints[endpoint]
    return Mutation(ENDPOINT_RENAME, "resource_synonym", f"{method.upper()} {path} -> {new_path}",
                    base.spec, new_spec, endpoint, (method, new_path), _identity(fields), list(fields),
                    path_params=renames)


def response_wrapper(base, endpoint, key="data"):
    fields = base.endpoints[endpoint]
    new_spec = copy.deepcopy(base.spec)
    holder = _inline_endpoint(new_spec, endpoint)
    holder["schema"] = {"type": "object", "properties": {key: holder["schema"]}}
    mapping = {f: f"{key}.{f}" for f in fields}
    return Mutation(RESPONSE_WRAPPER, key, f"body -> {key}.*", base.spec, new_spec,
                    endpoint, endpoint, mapping, list(fields))


def trap_unrelated(base, endpoint, field_path, new_words):
    fields = base.endpoints[endpoint]
    type_ = fields[field_path]
    new_spec = copy.deepcopy(base.spec)
    holder = _inline_endpoint(new_spec, endpoint)
    parent, leaf = _locate(holder["schema"], field_path)
    new_leaf = N.render(new_words, _leaf_style(leaf, base.style))
    _replace_property(parent, leaf, [(new_leaf, {"type": type_})])
    new_field = _with_prefix(field_path, new_leaf)
    return Mutation(TRAP_UNRELATED, "unrelated", f"removed {field_path}, added {new_field}", base.spec, new_spec,
                    endpoint, endpoint, _identity(fields, [field_path]), [field_path], refuse=[field_path],
                    added={new_field: type_})


def name_split_words(leaf):
    ws = N.words(leaf)
    if "name" not in ws or ws[-1] != "name" or {"first", "last"} & set(ws):
        return None
    if not set(ws[:-1]) <= N.PERSON_NAME_WORDS:
        return None
    rest = tuple(w for w in ws[:-1] if w not in ("full", "display"))
    return rest + ("first", "name"), rest + ("last", "name")


def trap_name_split(base, endpoint, field_path, variant):
    fields = base.endpoints[endpoint]
    leaf = _leaf(field_path)
    split = name_split_words(leaf)
    if split is None:
        raise MutationError("not a person name")
    style = _leaf_style(leaf, base.style)
    first_leaf, last_leaf = (N.render(ws, style) for ws in split)
    first_field, last_field = _with_prefix(field_path, first_leaf), _with_prefix(field_path, last_leaf)

    old_spec = base.spec
    if variant == "first_name_kept":
        old_spec = copy.deepcopy(base.spec)
        holder = _inline_endpoint(old_spec, endpoint)
        parent, key = _locate(holder["schema"], field_path)
        schema = parent["properties"][key]
        _replace_property(parent, key, [(first_leaf, copy.deepcopy(schema)), (key, schema)])
        fields = {**{first_field: fields[field_path]}, **fields}

    new_spec = copy.deepcopy(old_spec)
    holder = _inline_endpoint(new_spec, endpoint)
    parent, key = _locate(holder["schema"], field_path)
    schema = parent["properties"][key]
    if variant == "first_name_kept":
        _replace_property(parent, key, [(last_leaf, copy.deepcopy(schema))])
        added = {last_field: fields[field_path]}
    else:
        _replace_property(parent, key, [(first_leaf, copy.deepcopy(schema)), (last_leaf, copy.deepcopy(schema))])
        added = {first_field: fields[field_path], last_field: fields[field_path]}

    return Mutation(TRAP_NAME_SPLIT, variant, f"{field_path} -> {first_field} + {last_field}", old_spec,
                    new_spec, endpoint, endpoint, _identity(fields, [field_path]), [field_path],
                    refuse=[field_path], added=added, old_spec_changed=old_spec is not base.spec)


def trap_type_change(base, endpoint, field_path, variant, new_leaf=None):
    fields = base.endpoints[endpoint]
    old_type = fields[field_path]
    new_type = N.TYPE_CHANGES[old_type]
    new_spec = copy.deepcopy(base.spec)
    holder = _inline_endpoint(new_spec, endpoint)
    parent, leaf = _locate(holder["schema"], field_path)
    schema = {k: v for k, v in parent["properties"][leaf].items() if k not in ("format", "enum", "example")}
    schema["type"] = new_type
    new_leaf = new_leaf or leaf
    _replace_property(parent, leaf, [(new_leaf, schema)])
    new_field = _with_prefix(field_path, new_leaf)
    description = f"{field_path} ({old_type}) -> {new_field} ({new_type})"
    return Mutation(TRAP_TYPE_CHANGE, variant, description, base.spec, new_spec, endpoint, endpoint,
                    _identity(fields, [field_path]), [field_path], refuse=[field_path],
                    added={new_field: new_type})


def candidates(base, change_type):
    out = []
    for endpoint, fields in base.endpoints.items():
        if change_type == ENDPOINT_RENAME:
            for _, old_word, new_word, new_path in endpoint_rename_candidates(endpoint[1]):
                out.append((endpoint, lambda e=endpoint, o=old_word, n=new_word, p=new_path:
                            endpoint_rename(base, e, o, n, p)))
            continue
        if change_type == RESPONSE_WRAPPER:
            out.append((endpoint, lambda e=endpoint: response_wrapper(base, e)))
            continue
        for field_path, type_ in fields.items():
            leaf = _leaf(field_path)
            key = (endpoint, field_path)
            if change_type == FIELD_RENAME:
                for variant, new_leaf in rename_candidates(leaf, base.style):
                    out.append((key, lambda e=endpoint, f=field_path, v=variant, n=new_leaf:
                                field_rename(base, e, f, v, n)))
            elif change_type == FIELD_RELOCATION and "." not in field_path:
                for variant, parent, child in relocation_candidates(leaf, base.style):
                    out.append((key, lambda e=endpoint, f=field_path, v=variant, p=parent, c=child:
                                field_relocation(base, e, f, v, p, c)))
            elif change_type == TRAP_UNRELATED and isinstance(type_, str) and type_ in N.UNRELATED:
                used = set(N.words(field_path))
                for ws in N.UNRELATED[type_]:
                    if not used & set(ws):
                        out.append((key, lambda e=endpoint, f=field_path, w=ws: trap_unrelated(base, e, f, w)))
            elif change_type == TRAP_NAME_SPLIT and type_ == "string" and name_split_words(leaf):
                for variant in ("plain", "first_name_kept"):
                    out.append((key + (variant,), lambda e=endpoint, f=field_path, v=variant: trap_name_split(base, e, f, v)))
            elif change_type == TRAP_TYPE_CHANGE and isinstance(type_, str) and type_ in N.TYPE_CHANGES:
                out.append((key + ("same_name",), lambda e=endpoint, f=field_path:
                            trap_type_change(base, e, f, "same_name")))
                for _, new_leaf in rename_candidates(leaf, base.style):
                    out.append((key + ("renamed",), lambda e=endpoint, f=field_path, n=new_leaf:
                                trap_type_change(base, e, f, "renamed", n)))
    return out


def check(mutation):
    old = extract_endpoints(mutation.old_spec)
    new = extract_endpoints(mutation.new_spec)
    old_fields = old[mutation.old_endpoint] or {}
    expected = {new_f: old_fields[old_f] for old_f, new_f in mutation.mapping.items()}
    expected.update(mutation.added)
    actual = new.get(mutation.new_endpoint)
    if actual != expected:
        raise MutationError(f"target endpoint differs: expected {expected}, got {actual}")
    if set(mutation.mapping) | set(mutation.refuse) != set(old_fields):
        raise MutationError("ground truth does not cover every old field")
    others_old = {e: f for e, f in old.items() if e != mutation.old_endpoint}
    others_new = {e: f for e, f in new.items() if e != mutation.new_endpoint}
    if others_old != others_new:
        raise MutationError("another endpoint changed")


def mutations_for(base, change_type, n=CASES_PER_TYPE, seed=SEED, log=None):
    rng = random.Random(f"{seed}:{base.name}:{change_type}")
    pool = candidates(base, change_type)
    rng.shuffle(pool)
    chosen, used_keys = [], set()
    skipped = []
    for key, build in pool:
        if len(chosen) == n:
            break
        if key in used_keys:
            continue
        try:
            mutation = build()
            check(mutation)
        except (MutationError, KeyError, RecursionError, ValueError) as e:
            skipped.append(str(e))
            continue
        used_keys.add(key)
        chosen.append(mutation)
    if log is not None:
        log.append({"spec": base.name, "type": change_type, "candidates": len(pool),
                    "cases": len(chosen), "skipped": skipped})
    return chosen


class _IndentedDumper(yaml.SafeDumper):
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def truth_document(case_id, base_name, mutation, old_spec_rel, new_spec_rel):
    method, old_path = mutation.old_endpoint
    entry = {"method": method.upper(), "old_path": old_path, "new_path": mutation.new_endpoint[1]}
    if any(k != v for k, v in mutation.path_params.items()):
        entry["path_params"] = dict(mutation.path_params)
    entry["response_mappings"] = [{"old": o, "new": n} for o, n in mutation.mapping.items()]
    return {
        "provider": base_name,
        "consumer_version": "base",
        "provider_version": case_id,
        "target_url": None,
        "change": {
            "type": mutation.change_type,
            "variant": mutation.variant,
            "description": mutation.description,
            "endpoint": f"{method.upper()} {old_path}",
            "expected": mutation.expected,
            "targets": list(mutation.targets),
            "refuse": list(mutation.refuse),
        },
        "old_spec": old_spec_rel,
        "new_spec": new_spec_rel,
        "endpoints": [entry],
    }


def _rel(path, out_dir):
    return os.path.relpath(Path(path).resolve(), Path(out_dir).resolve())


def load_spec(path):
    path = Path(path)
    text = path.read_text()
    return yaml.safe_load(text) if path.suffix in (".yaml", ".yml") else json.loads(text)


def build(base_dir=ROOT / "base_specs", out_dir=ROOT / "cases", n=CASES_PER_TYPE, seed=SEED):
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    index, log = [], []
    for spec_path in sorted(p for p in base_dir.iterdir() if p.suffix in (".json", ".yaml", ".yml")):
        try:
            base = load_base(spec_path.stem, load_spec(spec_path))
        except (ValueError, RecursionError, KeyError, TypeError, AttributeError) as e:
            log.append({"spec": spec_path.stem, "type": "-", "candidates": 0, "cases": 0,
                        "skipped": [f"cannot read spec: {type(e).__name__}: {e}"]})
            continue
        for change_type in CHANGE_TYPES:
            for i, mutation in enumerate(mutations_for(base, change_type, n, seed, log), start=1):
                case_id = f"{base.name}__{change_type}__{i:02d}"
                case_dir = out_dir / case_id
                case_dir.mkdir(exist_ok=True)
                (case_dir / "new.json").write_text(json.dumps(mutation.new_spec, indent=1))
                old_path = spec_path
                if mutation.old_spec_changed:
                    old_path = case_dir / "old.json"
                    old_path.write_text(json.dumps(mutation.old_spec, indent=1))
                truth = truth_document(case_id, base.name, mutation, _rel(old_path, out_dir),
                                       _rel(case_dir / "new.json", out_dir))
                (case_dir / "truth.yaml").write_text(
                    yaml.dump(truth, Dumper=_IndentedDumper, sort_keys=False, allow_unicode=True)
                )
                old_fields = extract_endpoints(mutation.old_spec)[mutation.old_endpoint] or {}
                data = case_data(mutation, old_fields, f"{seed}:{case_id}:data")
                (case_dir / "data.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))
                index.append({"id": case_id, "spec": base.name, "type": change_type,
                              "variant": mutation.variant, "truth": _rel(case_dir / "truth.yaml", out_dir)})
    (out_dir / "index.json").write_text(json.dumps({"seed": seed, "cases_per_type": n, "cases": index}, indent=1))
    (out_dir / "build_log.json").write_text(json.dumps(log, indent=1))
    return index, log


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the mutation benchmark.")
    parser.add_argument("--base", default=ROOT / "base_specs")
    parser.add_argument("--out", default=ROOT / "cases")
    parser.add_argument("--per-type", type=int, default=CASES_PER_TYPE)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)
    index, log = build(args.base, args.out, args.per_type, args.seed)
    print(f"{len(index)} cases written to {args.out}")
    for row in log:
        print(f"  {row['spec']:<40} {row['type']:<18} {row['cases']} of {row['candidates']} candidates"
              + (f" ({len(row['skipped'])} skipped)" if row["skipped"] else ""))


if __name__ == "__main__":
    main()
