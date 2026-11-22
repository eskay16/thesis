import httpx
import pytest
from fastapi.testclient import TestClient

import proxy.main as proxy_main

V2_ANNA = {"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}
V1_ANNA = {"id": 1, "customer_name": "Anna Smith", "amount": 99.9}


class FakeProvider:

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, request):
        url = str(request.url).split("?", 1)[0]
        self.calls.append((url, list(request.url.params.multi_items())))
        path = url[len(proxy_main.TARGET_URL):]
        if path in self.routes:
            return self.routes[path]
        return httpx.Response(404, json={"detail": "Not Found"})


@pytest.fixture
def client():
    return TestClient(proxy_main.app)


def use_transport(monkeypatch, handler):
    shared = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(proxy_main.app.state, "client", shared, raising=False)
    return shared


def use_provider(monkeypatch, routes):
    fake = FakeProvider(routes)
    use_transport(monkeypatch, fake)
    return fake


def test_mapped_endpoint_is_renamed_and_transformed(monkeypatch, client):
    fake = use_provider(monkeypatch, {"/customers/1": httpx.Response(200, json=V2_ANNA)})
    response = client.get("/users/1")
    assert response.status_code == 200
    assert response.json() == V1_ANNA
    assert fake.calls[0][0] == proxy_main.TARGET_URL + "/customers/1"


def test_provider_404_on_mapped_endpoint_is_passed_through(monkeypatch, client):
    use_provider(monkeypatch, {"/customers/99": httpx.Response(404, json={"detail": "User not found"})})
    response = client.get("/users/99")
    assert response.status_code == 404
    assert response.json() == {"detail": "User not found"}


def test_unmapped_path_is_forwarded_unchanged(monkeypatch, client):
    fake = use_provider(monkeypatch, {"/health": httpx.Response(200, json={"status": "ok"})})
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert fake.calls[0][0] == proxy_main.TARGET_URL + "/health"


def test_unmapped_path_keeps_the_provider_status(monkeypatch, client):
    use_provider(monkeypatch, {})
    assert client.get("/something/else").status_code == 404


def test_query_string_is_forwarded(monkeypatch, client):
    fake = use_provider(monkeypatch, {"/customers/1": httpx.Response(200, json=V2_ANNA)})
    client.get("/users/1?verbose=true")
    assert ("verbose", "true") in fake.calls[0][1]


def test_unreachable_provider_gives_502(monkeypatch, client):
    def down(request):
        raise httpx.ConnectError("connection refused", request=request)

    use_transport(monkeypatch, down)
    assert client.get("/users/1").status_code == 502


def test_path_params_are_renamed(monkeypatch, client):
    monkeypatch.setattr(proxy_main, "MAPPING_FILE", {
        "target_url": proxy_main.TARGET_URL,
        "endpoints": [{
            "method": "GET",
            "old_path": "/users/{user_id}",
            "new_path": "/customers/{customer_id}",
            "path_params": {"user_id": "customer_id"},
            "response_mappings": [{"old": "id", "new": "id"}],
        }],
    })
    fake = use_provider(monkeypatch, {"/customers/7": httpx.Response(200, json={"id": 7})})
    assert client.get("/users/7").json() == {"id": 7}
    assert fake.calls[0][0] == proxy_main.TARGET_URL + "/customers/7"


def test_entry_with_empty_mappings_is_not_activated(monkeypatch, client):
    monkeypatch.setattr(proxy_main, "MAPPING_FILE", {
        "target_url": proxy_main.TARGET_URL,
        "endpoints": [{
            "method": "GET",
            "old_path": "/users/{user_id}",
            "new_path": "/customers/{customer_id}",
            "path_params": {"user_id": "customer_id"},
            "response_mappings": [],
        }],
    })
    fake = use_provider(monkeypatch, {"/customers/7": httpx.Response(200, json={"id": 7})})
    response = client.get("/users/7")
    assert response.status_code == 404
    assert response.json() != {}
    assert fake.calls[0][0] == proxy_main.TARGET_URL + "/users/7"


def test_requests_reuse_the_shared_client(monkeypatch, client):
    fake = use_provider(monkeypatch, {"/customers/1": httpx.Response(200, json=V2_ANNA)})

    def no_new_client(*args, **kwargs):
        raise AssertionError("a new HTTP client was created for a request")

    monkeypatch.setattr(proxy_main.httpx, "get", no_new_client)
    monkeypatch.setattr(proxy_main.httpx, "AsyncClient", no_new_client)
    monkeypatch.setattr(proxy_main.httpx, "Client", no_new_client)
    for _ in range(3):
        assert client.get("/users/1").json() == V1_ANNA
    assert len(fake.calls) == 3


def test_lifespan_creates_and_closes_one_shared_client():
    with TestClient(proxy_main.app):
        shared = proxy_main.app.state.client
        assert isinstance(shared, httpx.AsyncClient)
        assert not shared.is_closed
    assert shared.is_closed
