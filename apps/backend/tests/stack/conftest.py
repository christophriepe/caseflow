"""Stack tests: a real browser drives the real web app against the real backend.

By default a backend is started for the test session (uvicorn, same app as in Docker) with an
empty data folder and a login made up for this run, so no real credentials are needed and no
real cases are touched. To test a running stack instead (e.g. the Docker container), set
    CASEFLOW_STACK_URL=http://localhost:8014  CASEFLOW_STACK_USER=...  CASEFLOW_STACK_PASSWORD=...
That creates, edits and transfers test cases on that server.

Run: uv run playwright install --with-deps chromium (once), then uv run pytest -m stack
"""

import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import Browser, Page, sync_playwright

from app.passwords import hash_password
from .support import CONTEXT, PHONE, Stack

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def stack(tmp_path_factory):
    url = os.environ.get("CASEFLOW_STACK_URL")
    proc = None
    if url:
        user, password = os.environ.get("CASEFLOW_STACK_USER"), os.environ.get("CASEFLOW_STACK_PASSWORD")
        if not (user and password):
            pytest.fail("CASEFLOW_STACK_URL needs CASEFLOW_STACK_USER and CASEFLOW_STACK_PASSWORD")
    else:
        user, password = "Doctor", secrets.token_urlsafe(12)  # made up for this run
        port = _free_port()
        url = f"http://127.0.0.1:{port}"
        env = {
            **os.environ,
            "CASEFLOW_USER": user,
            "CASEFLOW_PASSWORD_HASH": hash_password(password),
            "DATA_DIR": str(tmp_path_factory.mktemp("stack-data")),
        }
        log = open(tmp_path_factory.mktemp("stack-log") / "uvicorn.log", "w")
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=BACKEND_DIR, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        for _ in range(100):
            try:
                if httpx.get(url + "/api/cases").status_code == 401:
                    break
            except httpx.TransportError:
                pass
            if proc.poll() is not None:
                pytest.fail(f"Backend did not start, see {log.name}")
            time.sleep(0.1)
        else:
            proc.terminate()
            pytest.fail(f"Backend did not answer, see {log.name}")
    api = httpx.Client(base_url=url, auth=(user, password), headers={"Accept": "application/fhir+json"})
    yield Stack(url, user, password, api)
    api.close()
    if proc:
        proc.terminate()
        proc.wait(10)


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def new_page(browser: Browser, stack: Stack):
    """new_page(viewport) -> a page in a fresh browser profile (empty IndexedDB / localStorage)."""
    contexts = []

    def make(viewport=PHONE) -> Page:
        ctx = browser.new_context(viewport=viewport, accept_downloads=True, **CONTEXT)
        ctx.set_default_timeout(5_000)
        contexts.append(ctx)
        page = ctx.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(stack.url + "/")
        return page

    yield make
    for ctx in contexts:
        for page in ctx.pages:
            assert not page.errors, f"JavaScript errors: {page.errors}"
        ctx.close()
