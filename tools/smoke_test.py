"""Smoke test a running server: is it up, is login protection on, does the right version answer?

Used by CI twice: against the freshly built Docker image, and against the live site after a deploy.
Only the standard library is used, so it runs anywhere Python does.

    python tools/smoke_test.py http://127.0.0.1:8765 [--wait 120] [--expect-version <commit>]
                                                     [--login]   (reads SMOKE_USERNAME / SMOKE_PASSWORD)
Exit code 0 = every check passed.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.request


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # report 3xx as-is


class Client:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(
            _NoRedirect, urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        try:
            with self.opener.open(req, timeout=30) as res:
                return res.status, res.headers, res.read()
        except urllib.error.HTTPError as err:
            return err.code, err.headers, err.read()


def wait_until(client: Client, seconds: int, version: str | None) -> None:
    """Wait for the server to answer (and, with a version, for that version to be the one answering)."""
    deadline = time.monotonic() + seconds
    last = "no answer"
    while time.monotonic() < deadline:
        try:
            status, headers, _ = client.request("GET", "/login")
            running = headers.get("X-App-Version", "")
            # Either side may be a shortened commit id: they match when one starts with the other.
            same = bool(running) and (version or "").startswith(running) or running.startswith(version or "\0")
            if status == 200 and (not version or same):
                return
            last = f"status {status}, version {running or '(none)'}"
        except OSError as exc:
            last = type(exc).__name__
        time.sleep(5)
    sys.exit(f"FAIL server not ready after {seconds}s ({last})")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url")
    parser.add_argument("--wait", type=int, default=60, help="seconds to wait for the server")
    parser.add_argument("--expect-version", help="commit that must be running (X-App-Version)")
    parser.add_argument("--login", action="store_true", help="also log in with SMOKE_USERNAME / SMOKE_PASSWORD")
    args = parser.parse_args()

    client = Client(args.base_url)
    wait_until(client, args.wait, args.expect_version)
    failures = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        print(f"{'ok  ' if ok else 'FAIL'} {name}{f'  ({detail})' if detail and not ok else ''}")
        if not ok:
            failures.append(name)

    status, headers, body = client.request("GET", "/login")
    check("login page is up", status == 200 and b"<html" in body.lower(), f"status {status}")
    check("responses carry a request id", headers.get("X-Request-ID", "").startswith("req_"))
    status, headers, _ = client.request("GET", "/")
    check("pages redirect to login", status == 303 and headers.get("Location") == "/login", f"status {status}")
    status, _, _ = client.request("GET", "/api/kbs")
    check("API refuses anonymous calls", status == 401, f"status {status}")
    status, _, _ = client.request("GET", "/static/app.js")
    check("static files are served", status == 200, f"status {status}")
    status, _, _ = client.request("POST", "/api/login", {"username": "smoke-test-nobody", "password": "wrong-password"})
    check("wrong password is refused", status == 401, f"status {status}")

    if args.login:
        username, password = os.environ.get("SMOKE_USERNAME", ""), os.environ.get("SMOKE_PASSWORD", "")
        if not username or not password:
            check("login credentials provided", False, "set SMOKE_USERNAME and SMOKE_PASSWORD")
        else:
            status, _, _ = client.request("POST", "/api/login", {"username": username, "password": password})
            check("test account can log in", status == 200, f"status {status}")
            status, _, body = client.request("GET", "/api/me")
            me = json.loads(body or b"{}") if status == 200 else {}
            check("logged-in session works", me.get("user") == username, f"status {status}")
            status, _, _ = client.request("GET", "/api/kbs")
            check("knowledge bases can be listed", status == 200, f"status {status}")
            client.request("POST", "/api/logout", {})

    if failures:
        sys.exit(f"{len(failures)} smoke check(s) failed")
    print("all smoke checks passed")


if __name__ == "__main__":
    main()
