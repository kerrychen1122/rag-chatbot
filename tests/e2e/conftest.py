"""Browser tests: the real pages in Chromium (Playwright), against the app served on a local port.

The server runs in a thread of the test process itself, so it uses the same throwaway database and,
with the `ai` fixture, the same fake AI as the API tests: no key, no cost, no network.

Chromium must be installed once: `python -m playwright install chromium`. Without it these tests are
skipped, unless E2E_REQUIRED=1 is set (CI sets it, so a missing browser fails there instead of passing).
"""

from __future__ import annotations

import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from app import main


def _chromium_installed() -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    with sync_playwright() as p:
        return Path(p.chromium.executable_path).exists()


def pytest_collection_modifyitems(config, items):
    e2e = [item for item in items if "tests/e2e/" in item.nodeid.replace("\\", "/")]
    if not e2e or os.environ.get("E2E_REQUIRED") == "1" or _chromium_installed():
        return
    skip = pytest.mark.skip(reason="Chromium for Playwright is not installed (python -m playwright install chromium)")
    for item in e2e:
        item.add_marker(skip)


@pytest.fixture(scope="session")
def live_server() -> str:
    """The app on a free local port, for the length of the test session."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("the test server did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def page(page):
    """pytest-playwright's page, failing fast: 10 s instead of 30 s per step."""
    page.set_default_timeout(10_000)
    return page
