import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request, Response

from heal.mapping import load_mapping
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
MAPPING_FILE = load_mapping(YAML_PATH)
TARGET_URL = MAPPING_FILE["target_url"]

for _entry, _problems in rejected_endpoints(MAPPING_FILE):
    logging.getLogger(__name__).warning(
        "not activated: %s %s (%s)", _entry.get("method"), _entry.get("old_path"), ", ".join(_problems)
    )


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
        return as_is(response)
    return transform(response.json(), endpoint["response_mappings"])


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("proxy.main:app", host="127.0.0.1", port=8000, reload=True)
