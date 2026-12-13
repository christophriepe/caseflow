import base64

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Mount, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from app import config
from app.auth import is_public
from app.main import app
from app.passwords import check_format, hash_password, verify_password

from conftest import TEST_PASSWORD, TEST_USER


def basic(raw: str | bytes) -> dict[str, str]:
    raw = raw.encode() if isinstance(raw, str) else raw
    return {"Authorization": "Basic " + base64.b64encode(raw).decode()}


GOOD = basic(f"{TEST_USER}:{TEST_PASSWORD}")


def assert_challenge(r):
    assert r.status_code == 401, (r.request.method, r.request.url)
    assert r.headers["www-authenticate"].startswith("Basic ")
    if r.request.method == "HEAD":  # no body
        return
    if r.request.url.path.startswith("/api/"):  # API errors are always FHIR
        assert r.headers["content-type"] == "application/fhir+json"
        assert r.json()["issue"][0]["code"] == "login"
    else:                                        # pages: readable if the prompt is cancelled
        assert r.headers["content-type"].startswith("text/html")
        assert "Login required" in r.text


def every_request():
    """(method, path) for every route and mount the app has, now or added later.

    Walks nested routers too (FastAPI 0.16x lists ``include_router`` results as
    a container with ``effective_route_contexts()``). An unknown route type
    fails the test instead of being skipped silently.
    """
    def walk(routes):
        for route in routes:
            if isinstance(route, Mount):
                yield "GET", route.path + "/anything.js"
            elif isinstance(route, WebSocketRoute):
                continue  # see test_websocket_needs_login
            elif getattr(route, "methods", None) and hasattr(route, "path_format"):
                path = route.path_format.replace("{", "").replace("}", "")  # {case_id} -> case_id
                for method in route.methods:
                    yield method, path
            elif hasattr(route, "effective_route_contexts"):
                yield from walk(route.effective_route_contexts())
            else:
                raise AssertionError(f"Unknown route type {type(route).__name__}: extend every_request()")
    return list(walk(app.routes))


def test_every_route_needs_login(client):
    """Everything except the web app's own files (GET/HEAD of /, /src, /styles)."""
    client.auth = None
    requests = every_request()
    # Safety net for the walk itself: every documented API path must have been found.
    found = {path for _, path in requests}
    for path in app.openapi()["paths"]:
        assert path.replace("{", "").replace("}", "") in found, f"every_request() missed {path}"
    for method, path in requests:
        if not is_public(method, path):
            assert_challenge(client.request(method, path))


@pytest.mark.parametrize("path", ["/", "/src/main.js", "/styles/app.css"])
def test_web_app_files_need_no_login(client, path):
    """The app shell holds no data; the app shows its own login form."""
    client.auth = None
    assert client.get(path).status_code == 200
    assert client.head(path).status_code != 401  # "/" has no HEAD route (405), but no login either


@pytest.mark.parametrize("path", [
    "/src/../api/cases", "/src/%2e%2e/api/cases",  # no way out of the public folders
    "/styles/../../app/data",
])
def test_public_folders_do_not_leak(client, path):
    client.auth = None
    r = client.get(path)
    assert r.status_code in (401, 404)
    assert "entry" not in r.text


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
def test_web_app_files_only_get(client, method):
    client.auth = None
    assert client.request(method, "/src/main.js").status_code == 401


def test_app_requests_get_no_browser_popup(client):
    """With X-Requested-With: XMLHttpRequest (sent by the web app) a 401 has no challenge,
    so the browser shows no login dialog of its own."""
    client.auth = None
    r = client.get("/api/cases", headers={"X-Requested-With": "XMLHttpRequest"})
    assert r.status_code == 401
    assert "www-authenticate" not in r.headers
    assert r.json()["issue"][0]["code"] == "login"
    bad = {**basic(f"{TEST_USER}:wrong"), "X-Requested-With": "XMLHttpRequest"}
    assert "www-authenticate" not in client.get("/api/cases", headers=bad).headers
    good = {**GOOD, "X-Requested-With": "XMLHttpRequest"}
    assert client.get("/api/cases", headers=good).status_code == 200


@pytest.mark.parametrize("path", [
    "/api/docs", "/api/openapi.json",
    "/api/cases/abc.js",   # what NPM's "Cache Assets" let through
    "/does-not-exist",     # no route at all: still 401, not 404
])
def test_known_paths_need_login(client, path):
    client.auth = None
    assert_challenge(client.get(path))


@pytest.mark.parametrize("method", ["HEAD", "OPTIONS", "PATCH", "POST"])
def test_other_methods_need_login(client, method):
    client.auth = None
    r = client.request(method, "/api/cases")
    assert r.status_code == 401


@pytest.mark.parametrize("headers", [
    basic(f"{TEST_USER}:wrong"),
    basic(f"wrong:{TEST_PASSWORD}"),
    basic(f"{TEST_USER}:"),
    basic(f"{TEST_USER}{TEST_PASSWORD}"),            # no colon
    basic(b"\xff:\xfe"),                             # not UTF-8
    {"Authorization": "Basic not-base64!"},
    {"Authorization": f"Bearer {TEST_PASSWORD}"},    # wrong scheme
])
def test_bad_credentials(client, headers):
    client.auth = None
    assert_challenge(client.get("/api/cases", headers=headers))


def test_good_credentials(client):
    assert client.get("/api/cases").status_code == 200


def test_scheme_is_case_insensitive(client):
    client.auth = None
    headers = {"Authorization": GOOD["Authorization"].replace("Basic", "basic")}
    assert client.get("/api/cases", headers=headers).status_code == 200


@pytest.fixture
def ws_route(monkeypatch):
    async def echo_user(ws: WebSocket):
        await ws.accept()
        await ws.send_text(ws.scope["user"])
        await ws.close()
    monkeypatch.setattr(app.router, "routes", [*app.router.routes, WebSocketRoute("/ws-test", echo_user)])


def test_websocket_needs_login(client, ws_route):
    client.auth = None
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws-test"):
            pass
    assert e.value.code == 1008
    with client.websocket_connect("/ws-test", headers=GOOD) as ws:
        assert ws.receive_text() == TEST_USER


def test_auth_off_when_not_configured(client, monkeypatch):
    monkeypatch.setattr(config, "AUTH_USER", "")
    monkeypatch.setattr(config, "AUTH_PASSWORD_HASH", "")
    client.auth = None
    assert client.get("/api/cases").status_code == 200


@pytest.mark.parametrize("user, password_hash, message", [
    ("someone", "", "or neither"),
    ("", hash_password("x" * 12), "or neither"),
    ("someone", "my-plain-password", "CASEFLOW_PASSWORD_HASH is invalid"),
])
def test_bad_config_refuses_to_start(monkeypatch, user, password_hash, message):
    monkeypatch.setattr(config, "AUTH_USER", user)
    monkeypatch.setattr(config, "AUTH_PASSWORD_HASH", password_hash)
    with pytest.raises(RuntimeError, match=message):
        with TestClient(app):
            pass


def test_password_hash():
    stored = hash_password("correct horse")
    assert "correct horse" not in stored and "$" not in stored  # "$" would break docker compose .env
    check_format(stored)
    assert verify_password("correct horse", stored)
    assert not verify_password("correct horsE", stored)
    assert hash_password("correct horse") != stored            # random salt
    assert not verify_password("x", "scrypt:broken")
    assert not verify_password("x", "")
