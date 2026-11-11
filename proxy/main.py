from fastapi import FastAPI, HTTPException
from heal.transform import transform
from heal.paths import  fill_path, match_path, get_path, set_path
from heal.mapping import load_mapping
from pathlib import Path 
import os
import httpx
app = FastAPI()

 
ROOT_DIR = Path(__file__).resolve().parent.parent
# HEAL_MAPPING selects another mapping file, e.g. mappings/v1_v2.generated.yaml
YAML_PATH = Path(os.environ.get("HEAL_MAPPING", ROOT_DIR / "mappings" / "customer_v1_v2.yaml"))
MAPPING_FILE = load_mapping(YAML_PATH)
TARGET_URL= MAPPING_FILE["target_url"]

@app.get("/{file_path:path}")
def get_customer(file_path: str):
       
    for elements in MAPPING_FILE["endpoints"]:
        if elements["method"] == "GET":
            params = match_path(elements["old_path"],"/" +file_path)
            if params == None: continue
            # path_params renames old parameter names to new ones ({user_id} -> {customer_id})
            renames = elements.get("path_params", {})
            params = {renames.get(name, name): value for name, value in params.items()}
            path = fill_path(elements["new_path"], params)
            response =   httpx.get(TARGET_URL + path)
            if response.status_code == 200:
                v2_data = response.json()
                newData = transform(v2_data, elements["response_mappings"])
                return newData
            elif response.status_code == 404:
                raise HTTPException(status_code=response.status_code, detail="User not found")
            else:
                raise HTTPException(status_code=response.status_code, detail="Unexpected status code")
    raise HTTPException(status_code=404, detail="User not found")            





if __name__ == "__main__":
    import uvicorn
    uvicorn.run("proxy.main:app", host="127.0.0.1", port=8000, reload=True)