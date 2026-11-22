import random
import re

from benchmark import names as N

ENTITIES = 5
CONSTANT_SHARE = 0.10
SPARSE_SHARE = 0.10

CONSTANT, SPARSE, VARIED = "constant", "sparse", "varied"

ENUMS = {
    "status": ("active", "inactive", "pending"),
    "state": ("open", "closed"),
    "type": ("standard", "premium"),
    "kind": ("internal", "external"),
    "category": ("books", "music", "games"),
    "currency": ("EUR", "USD"),
    "country": ("LT", "DE", "US"),
    "role": ("admin", "member"),
    "visibility": ("public", "private"),
    "mode": ("auto", "manual"),
    "level": ("low", "medium", "high"),
    "priority": ("low", "normal", "high"),
}

SMALL_NUMBERS = {
    "count", "quantity", "qty", "level", "position", "rank", "size", "priority", "version", "attempts", "retries",
    "page", "pages", "floor", "seat", "week", "day", "month", "down", "period", "quarter", "round", "index",
}

FIRST_NAMES = ("Anna", "John", "Maria", "Lukas", "Ieva", "Tomas", "Sara", "Omar", "Mei", "Elena")
LAST_NAMES = ("Smith", "Doe", "Garcia", "Kazlauskas", "Petrova", "Nowak", "Okafor", "Tanaka", "Silva", "Berg")
WORDS = ("alpha", "bravo", "cedar", "delta", "ember", "fjord", "grove", "harbor", "iris", "juniper", "kelp", "lotus")

_PARAM = re.compile(r"\{([^}]+)\}")


def _leaf(path):
    return path.rpartition(".")[2]


def _scalar_type(type_):
    if isinstance(type_, list):
        types = [t for t in type_ if t != "null"]
        return types[0] if types else "string"
    return type_ if isinstance(type_, str) else "string"


def _string(ws, rng):
    for word in ws:
        if word in ENUMS:
            return rng.choice(ENUMS[word])
    if "name" in ws:
        return f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
    if "email" in ws or "mail" in ws:
        return f"{rng.choice(FIRST_NAMES).lower()}.{rng.randint(1, 999)}@example.com"
    if {"url", "link", "href", "website", "homepage"} & set(ws):
        return f"https://example.com/{rng.choice(WORDS)}/{rng.randint(1, 9999)}"
    if {"date", "at", "time", "created", "updated", "modified", "birthday", "dob"} & set(ws):
        return f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}T{rng.randint(0, 23):02d}:00:00Z"
    if {"zip", "postal", "postcode", "zipcode"} & set(ws):
        return f"{rng.randint(10000, 99999)}"
    if "id" in ws or "uuid" in ws:
        return f"{rng.choice(WORDS)}-{rng.randint(1000, 99999)}"
    return f"{rng.choice(WORDS)}-{rng.randint(100, 999)}"


def value(field, type_, rng):
    ws = N.words(_leaf(field))
    kind = _scalar_type(type_)
    if kind == "boolean":
        return rng.random() < 0.5
    if kind == "integer":
        return rng.randint(0, 3) if set(ws) & SMALL_NUMBERS else rng.randint(1, 99999)
    if kind == "number":
        return round(rng.uniform(0, 1000), 2)
    if kind == "array":
        return [rng.choice(WORDS) for _ in range(rng.randint(0, 2))]
    if kind == "object":
        return {"key": rng.choice(WORDS)}
    return _string(ws, rng)


def field_values(field, type_, rng, n=ENTITIES):
    draw = rng.random()
    if draw < CONSTANT_SHARE:
        return [value(field, type_, rng)] * n, CONSTANT
    values = [value(field, type_, rng) for _ in range(n)]
    if draw < CONSTANT_SHARE + SPARSE_SHARE:
        is_string = _scalar_type(type_) == "string"
        for i in rng.sample(range(n), rng.randint(1, 2)):
            values[i] = "" if is_string and rng.random() < 0.5 else None
        return values, SPARSE
    return values, VARIED


def _set(data, path, item):
    *parents, leaf = path.split(".")
    node = data
    for part in parents:
        node = node.setdefault(part, {})
    node[leaf] = item


def _nested(flat):
    data = {}
    for path, item in flat.items():
        _set(data, path, item)
    return data


def _name_part(full, first):
    if not isinstance(full, str) or " " not in full:
        return full
    head, _, tail = full.partition(" ")
    return head if first else tail


def convert(item, new_type, rng):
    if item is None:
        return None
    if new_type == "string":
        if isinstance(item, bool):
            return "true" if item else "false"
        return str(item)
    if new_type == "integer":
        return rng.randint(1, 99999)
    return item


def _params(endpoint, renames, i):
    names = _PARAM.findall(endpoint)
    old = {name: str(i + 1) for name in names}
    new = {renames.get(name, name): v for name, v in old.items()}
    return old, new


def case_data(mutation, old_fields, seed, n=ENTITIES):
    rng = random.Random(seed)
    profiles, columns = {}, {}
    for field, type_ in old_fields.items():
        columns[field], profiles[field] = field_values(field, type_, rng, n)

    kind, variant = mutation.change_type, mutation.variant
    if kind == "trap_name_split" and variant == "first_name_kept":
        (name_field,) = mutation.refuse
        parent = name_field.rpartition(".")[0]
        for field in old_fields:
            ws = N.words(_leaf(field))
            if field != name_field and field.rpartition(".")[0] == parent and "first" in ws and ws[-1] == "name":
                columns[field] = [_name_part(v, True) for v in columns[name_field]]
                profiles[field] = "derived"

    added_columns = {}
    for new_field, new_type in mutation.added.items():
        ws = N.words(_leaf(new_field))
        if kind == "trap_name_split":
            (name_field,) = mutation.refuse
            added_columns[new_field] = [_name_part(v, "first" in ws) for v in columns[name_field]]
        elif kind == "trap_type_change":
            (old_field,) = mutation.refuse
            added_columns[new_field] = [convert(v, new_type, rng) for v in columns[old_field]]
        else:
            added_columns[new_field], _ = field_values(new_field, new_type, rng, n)

    method, old_path = mutation.old_endpoint
    new_path = mutation.new_endpoint[1]
    samples = []
    for i in range(n):
        old_flat = {field: columns[field][i] for field in old_fields}
        new_flat = {mutation.mapping[field]: columns[field][i] for field in mutation.mapping}
        new_flat.update({field: values[i] for field, values in added_columns.items()})
        old_params, new_params = _params(old_path, mutation.path_params, i)
        samples.append({"old_params": old_params, "new_params": new_params,
                        "old": _nested(old_flat), "new": _nested(new_flat)})
    return {
        "entities": n,
        "old_endpoint": f"{method.upper()} {old_path}",
        "new_endpoint": f"{method.upper()} {new_path}",
        "profiles": profiles,
        "samples": samples,
    }
