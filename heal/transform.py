from heal.paths import get_path,set_path

def transform(new_response, mapping):
    old_response = {}
    for key in mapping:
       value = get_path(new_response, key[1])
       if value == None:
           print(key[1], "provided the value of None")
       set_path(old_response, key[0], value)
    return old_response

