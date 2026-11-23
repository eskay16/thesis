from collections import OrderedDict

from heal.detect import extract_endpoints
from heal.paths import get_path, has_path, match_path
from heal.validate import json_kind

_SCHEMA_KINDS = {
    "integer": "number",
    "number": "number",
    "string": "string",
    "boolean": "boolean",
    "array": "array",
    "object": "object",
    "null": "null",
}


class Contract:

    def __init__(self, spec):
        self.spec = spec
        endpoints = extract_endpoints(spec)
        self.endpoints = {(method.upper(), path): fields or {} for (method, path), fields in endpoints.items()}
        self._order = sorted(self.endpoints, key=lambda key: (key[1].count("{"), key[1], key[0]))

    def match(self, method, path):
        method = method.upper()
        for key in self._order:
            if key[0] != method:
                continue
            params = match_path(key[1], path)
            if params is not None:
                return key, params
        return None, None

    def fields(self, key):
        return {field: kind for field, kind in (self.endpoints.get(key) or {}).items() if field}

    def problems(self, key, body):
        problems = []
        for field, schema_type in self.fields(key).items():
            if not has_path(body, field):
                problems.append(f"{field} missing")
                continue
            value = get_path(body, field)
            expected = _SCHEMA_KINDS.get(schema_type) if isinstance(schema_type, str) else None
            if value is None or expected is None:
                continue
            if json_kind(value) != expected:
                problems.append(f"{field} is {json_kind(value)}, contract says {schema_type}")
        return problems

    def conforms(self, key, body):
        return isinstance(body, dict) and not self.problems(key, body)

class ResponseRecorder:

    def __init__(self, contract, per_endpoint=20):
        self.contract = contract
        self.per_endpoint = per_endpoint
        self._samples = {}

    def tracks(self, method, path):
        return self.contract.match(method, path)[0] is not None

    def observe(self, method, path, status, body):
        if status != 200:
            return False
        key, params = self.contract.match(method, path)
        if key is None or not self.contract.conforms(key, body):
            return False
        entities = self._samples.setdefault(key, OrderedDict())
        entity = tuple(sorted(params.items()))
        entities.pop(entity, None)
        entities[entity] = (dict(params), body)
        while len(entities) > self.per_endpoint:
            entities.popitem(last=False)
        return True

    def samples(self, key):
        return [{"params": params, "body": body} for params, body in self._samples.get(key, {}).values()]

    def export(self):
        return {f"{method} {path}": self.samples((method, path)) for method, path in self._samples}
