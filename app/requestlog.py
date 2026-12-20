"""Request ids: every request gets one, sent back as the X-Request-ID header and put on every log line.

A tester who sees a problem reports the id shown in the browser console (or in the error message);
searching the server log (Render → Logs) for that id finds what happened on the server, including
the Python traceback of an unexpected error."""

from __future__ import annotations

import contextvars
import json
import logging
import re
import secrets
import time

from . import config

log =logging.getLogger("request")

request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
_VALID_ID = re.compile(r"^[A-Za-z0-9_-]{6,40}$")


class RequestIdFilter(logging.Filter):
    """Adds %(request_id)s to every log record (including those from worker threads)."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get()
        return True


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)


def _quiet(method: str, path: str, status: int) -> bool:
    """Static files and the health check (GET /login) would flood the log."""
    return path.startswith("/static/") or (method == "GET" and path == "/login" and status < 400)


class RequestId:
    """Outermost ASGI middleware: assigns the id, adds the header, logs one line per request,
    and turns an unexpected exception into a JSON 500 that carries the id."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        rid = incoming if _VALID_ID.match(incoming) else "req_" + secrets.token_hex(4)
        token = request_id.set(rid)
        started = time.perf_counter()
        status = {"code": 500, "sent": False}

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                status["sent"] = True
                message.setdefault("headers", [])
                message["headers"] = [*message["headers"], (b"x-request-id", rid.encode()),
                                      (b"access-control-expose-headers", b"X-Request-ID")]
                if config.APP_VERSION:
                    message["headers"].append((b"x-app-version", config.APP_VERSION.encode()))
            await send(message)

        method, path = scope.get("method", ""), scope.get("path", "")
        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            log.exception("未預期的錯誤：%s %s", method, path)
            if not status["sent"]:
                body = json.dumps({"error": f"伺服器發生錯誤，請再試一次。（請求編號 {rid}）", "request_id": rid},
                                  ensure_ascii=False).encode()
                await send_with_id({"type": "http.response.start", "status": 500,
                                    "headers": [(b"content-type", b"application/json; charset=utf-8")]})
                await send({"type": "http.response.body", "body": body})
            status["code"] = 500
        finally:
            ms = (time.perf_counter() - started) * 1000
            if not _quiet(method, path, status["code"]):
                account = (scope.get("session") or {}).get("account") or "-"
                level = logging.WARNING if status["code"] >= 500 else logging.INFO
                log.log(level, "%s %s → %s %.0fms 帳號=%s", method, path, status["code"], ms, account)
            request_id.reset(token)
