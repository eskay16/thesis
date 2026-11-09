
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
            schema = resolve_ref(spec, schema["$ref"])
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
        
def extract_endpoints(spec):
    responses = {}
    paths = spec["paths"]
    for eachPath in paths:
        for method in paths[eachPath]:
            value = findSchema(paths[eachPath][method]["responses"]["200"])
            updatedValue = flatten_schema(spec,value)
            responses.update({(method, eachPath): updatedValue})
    return responses


def findSchema(schemaParent):
    if not isinstance(schemaParent, dict):
        return 
    for key, value in schemaParent.items():
        if isinstance(value, dict) and not "schema" in value:
            result = findSchema(value)
            if result is not None:
                return result
        elif "schema" in value:
            
            return schemaParent[key]["schema"]
            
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
