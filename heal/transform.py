from heal.paths import get_path,set_path

def transform(new_response, mapping):
    old_response = {}
    for key in mapping:
       value = get_path(new_response, key["new"])
       if value is None:
           print(key["new"], "provided the value of None")
       set_path(old_response, key["old"], value)
    return old_response

