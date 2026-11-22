def get_path(data, path):
    parts = path.split(".")
    current = data
    for part in parts:
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def has_path(data, path):
    current = data
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return False
        current = current[part]
    return True


def set_path(data, path, value):
    parts = path.split(".")
    current = data
    for part in parts[:-1]:
        current = current.setdefault(part, {})
    current[parts[-1]] = value
    return data


def flatten(data):
    if not isinstance(data, dict):
        return data

    flat = {}
    for key, value in data.items():
        if isinstance(value, dict):
            sub_flat = flatten(value)
            for sub_key, sub_value in sub_flat.items():
                flat[f"{key}.{sub_key}"] = sub_value
        else:
            flat[key] = value

    return flat

def match_path(path, parameter):
    pathObj= {}
    pathParameter = path.strip("/").split("/")
    parameter = parameter.strip("/").split("/")
    if len(pathParameter) != len(parameter):
        return None
    for t_piece, r_piece in zip(pathParameter, parameter):
        if t_piece.startswith("{") and t_piece.endswith("}"):
            
            param_name = t_piece[1:-1]
            pathObj[param_name] = r_piece
        elif t_piece != r_piece:
            return None 
    return pathObj
    
def fill_path(path, object):
    path = path.split("/")
    if not isinstance(object, dict) or len(object) < 1:
        path=  "/".join(path)
        return path
    for i, piece in enumerate(path):
        if piece.startswith("{") and piece.endswith("}"):
            param_name = piece[1:-1]
            
            path[i] = str(object[param_name])
    path=  "/".join(path)
    return path

