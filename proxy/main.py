import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import yaml
from fastapi import FastAPI, HTTPException, Request, Response

from heal.mapping import load_mapping
from heal.monitor import Contract, ResponseRecorder
from heal.paths import fill_path, match_path
from heal.transform import transform
from heal.validate import active_endpoints, rejected_endpoints

PROVIDER_TIMEOUT = 30


def make_client():
    return httpx.AsyncClient(timeout=PROVIDER_TIMEOUT)

@asynccontextmanager
async def lifespan(app):
    app.state.client = make_client()
    try:
        yield
    finally:
        await app.state.client.aclose()

app = FastAPI(lifespan=lifespan)

ROOT_DIR = Path(__file__).resolve().parent.parent
YAML_PATH = Path(os.environ.get("HEAL_MAPPING", ROOT_DIR / "mappings" / "customer_v1_v2.yaml"))
logger = logging.getLogger(__name__)


def read_mapping(path):
    if not path.exists() and os.environ.get("HEAL_TARGET_URL"):
        return {"target_url": os.environ["HEAL_TARGET_URL"], "endpoints": []}
    mapping = load_mapping(path)
    if not isinstance(mapping, dict) or not (mapping.get("target_url") or os.environ.get("HEAL_TARGET_URL")):
        raise ValueError(f"{path} is not a mapping with a target_url")
    if os.environ.get("HEAL_TARGET_URL"):
        mapping["target_url"] = os.environ["HEAL_TARGET_URL"]
    return mapping

def warn_rejected(mapping):
    for entry, problems in rejected_endpoints(mapping):
        logger.warning("not activated: %s %s (%s)", entry.get("method"), entry.get("old_path"), ", ".join(problems))

MAPPING_FILE = read_mapping(YAML_PATH)
TARGET_URL = MAPPING_FILE["target_url"]
warn_rejected(MAPPING_FILE)

CONTRACT_PATH = os.environ.get("HEAL_CONTRACT")
RECORDER = None
if CONTRACT_PATH:
    with open(CONTRACT_PATH) as _f:
        RECORDER = ResponseRecorder(Contract(json.load(_f)))

def find_endpoint(method, path):
  
    for endpoint in active_endpoints(MAPPING_FILE):
        if endpoint["method"].upper() != method.upper():
            continue
        params = match_path(endpoint["old_path"], path)
        if params is not None:
            return endpoint, params
    return None, None

def new_path_for(endpoint, params):
  
    renames = endpoint.get("path_params", {})
    params = {renames.get(name, name): value for name, value in params.items()}
    return fill_path(endpoint["new_path"], params)

def as_is(response):
    return Response(
        content=response.content,
        status_code=response.status_code,
        media_type=response.headers.get("content-type"),
    )

def activate(mapping):
    global MAPPING_FILE, TARGET_URL
    warn_rejected(mapping)
    MAPPING_FILE, TARGET_URL = mapping, mapping["target_url"]

@app.post("/_heal/reload")
async def reload_mapping():
    try:
        mapping = read_mapping(YAML_PATH)
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise HTTPException(status_code=400, detail=f"mapping not reloaded, the old one stays active: {error}")
    activate(mapping)
    return {
        "mapping": str(YAML_PATH),
        "active_endpoints": [f"{e['method']} {e['old_path']} -> {e['new_path']}" for e in active_endpoints(mapping)],
    }

@app.get("/_heal/samples")
async def samples():
    return RECORDER.export() if RECORDER is not None else {}

def _json_or_none(response):
    try:
        return response.json()
    except ValueError:
        return None

@app.get("/{file_path:path}")
async def handle_get(file_path: str, request: Request):
    path = "/" + file_path
    endpoint, params = find_endpoint("GET", path)
    target_path = path if endpoint is None else new_path_for(endpoint, params)

    try:
        response = await request.app.state.client.get(
            TARGET_URL + target_path, params=list(request.query_params.multi_items())
        )
    except httpx.RequestError:
        raise HTTPException(status_code=502, detail="Provider could not be reached")

    if endpoint is None or response.status_code != 200:
        if RECORDER is not None and response.status_code == 200 and RECORDER.tracks("GET", path):
            RECORDER.observe("GET", path, 200, _json_or_none(response))
        return as_is(response)
    body = transform(response.json(), endpoint["response_mappings"])
    if RECORDER is not None:
        RECORDER.observe("GET", path, 200, body)
    return body

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("proxy.main:app", host="127.0.0.1", port=8000, reload=True)
