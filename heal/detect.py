HTTP_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def resolve_ref(spec, ref):
    ref = ref.split("/")[1:]
    current = spec
    for part in ref:
        if part in current:
            current = current[part]
        else:
            return
    return current


def flatten_schema(spec, schema, prefix=""):
    if isinstance(schema, dict) and "$ref" in schema:
        ref = schema["$ref"]
        schema = resolve_ref(spec, ref)
        if schema is None:
            location = f" (at '{prefix}')" if prefix else ""
            raise ValueError(f"Unresolvable $ref '{ref}'{location}")
    if not isinstance(schema, dict):
        return schema

    flat = {}
    if "properties" in schema:
        for key, value in schema["properties"].items():
            new_prefix = f"{prefix}.{key}" if prefix else key
            sub_flat = flatten_schema(spec, value, new_prefix)
            flat.update(sub_flat)
    elif "type" in schema:
        flat[prefix] = schema["type"]

    return flat


def pick_success_response(responses):
    explicit = []
    wildcard = None
    for code, response in responses.items():
        code = str(code).upper()  
        if len(code) == 3 and code.startswith("2"):
            if code[1:].isdigit():
                explicit.append((int(code), response))
            elif code == "2XX":
                wildcard = response
    if explicit:
        return min(explicit, key=lambda item: item[0])[1]
    return wildcard


def extract_endpoints(spec):
    responses = {}
    for path, path_item in spec.get("paths", {}).items():
        for method, operation in path_item.items():
            if method not in HTTP_METHODS:
                continue
            success = pick_success_response(operation.get("responses", {}))
            schema = findSchema(success) if success is not None else None
            responses[(method, path)] = flatten_schema(spec, schema)
    return responses


def findSchema(schemaParent):
    if not isinstance(schemaParent, dict):
        return None
    for value in schemaParent.values():
        if not isinstance(value, dict):
            continue  
        if "schema" in value:
            return value["schema"]
        result = findSchema(value)
        if result is not None:
            return result
    return None


def diff_specs(old_spec, new_spec):
    old_endpoints = extract_endpoints(old_spec)
    new_endpoints = extract_endpoints(new_spec)

    result = {
        "removed_endpoints": sorted(old_endpoints.keys() - new_endpoints.keys()),
        "added_endpoints": sorted(new_endpoints.keys() - old_endpoints.keys()),
        "common_endpoints": {},
    }

    for endpoint in sorted(old_endpoints.keys() & new_endpoints.keys()):
        old_fields = old_endpoints[endpoint] or {}
        new_fields = new_endpoints[endpoint] or {}

        result["common_endpoints"][endpoint] = {
            "removed_fields": {k: old_fields[k] for k in old_fields.keys() - new_fields.keys()},
            "added_fields": {k: new_fields[k] for k in new_fields.keys() - old_fields.keys()},
        }

    return result