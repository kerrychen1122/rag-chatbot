"""Security regression tests: each one pins a protection so a later change cannot quietly remove it."""

import time

import pytest
from fastapi.testclient import TestClient

from app import accounts, chats, config, main

from .conftest import ALICE, add_kb, add_text, login

PROTECTED_API = [
    ("get", "/api/me"), ("get", "/api/kbs"), ("post", "/api/kbs"), ("get", "/api/documents"),
    ("get", "/api/documents/1/file"), ("get", "/api/rooms"), ("post", "/api/ask"), ("get", "/api/usage"),
    ("post", "/api/tts"), ("get", "/api/chat-search?q=x"), ("get", "/api/admin/accounts"),
    ("delete", "/api/admin/accounts/acct2"),
]


# ---------- default deny ----------

@pytest.mark.parametrize("method, path", PROTECTED_API)
def test_every_api_needs_login(client, method, path):
    response = getattr(client, method)(path)
    assert response.status_code == 401 and response.json() == {"error": "請先登入。"}


def test_pages_redirect_to_login(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"


def test_forged_session_cookie_is_rejected(client):
    client.cookies.set("session", "eyJhY2NvdW50IjogImFjY3QxIn0=.forged.signature")
    assert client.get("/api/me").status_code == 401


def test_idle_session_expires(alice_client, monkeypatch):
    real_time = time.time
    monkeypatch.setattr(main.time, "time", lambda: real_time() + config.SESSION_IDLE_SECONDS + 1)
    assert alice_client.get("/api/me").status_code == 401


def test_disabled_account_is_logged_out_on_next_request(alice_client):
    assert alice_client.get("/api/me").status_code == 200
    accounts.update_flags("acct2", "acct1", disabled=True)
    assert alice_client.get("/api/me").status_code == 401
    accounts.update_flags("acct2", "acct1", disabled=False)
    assert alice_client.get("/api/me").status_code == 401  # the session was cleared, not just refused


def test_deleted_account_session_stops_working(alice_client):
    accounts.delete("acct2", "acct1")
    assert alice_client.get("/api/me").status_code == 401


# ---------- session cookie ----------

def test_session_cookie_is_httponly_and_samesite_strict(client):
    response = login(client, *ALICE)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_session_cookie_is_not_https_only_locally(client):
    """Tests (like a local run) are plain http: a Secure cookie would never come back and login would fail."""
    assert config.HTTPS_ONLY is False
    assert "secure" not in login(client, *ALICE).headers["set-cookie"].lower()


def test_session_middleware_uses_the_https_only_setting():
    session = next(m for m in main.app.user_middleware if m.cls.__name__ == "SessionMiddleware")
    assert session.kwargs["https_only"] is config.HTTPS_ONLY


@pytest.mark.parametrize("env, expected", [
    ({}, False),                                     # local: http://127.0.0.1
    ({"RENDER": "true"}, True),                      # Render serves HTTPS: on by default
    ({"RENDER": "true", "HTTPS_ONLY": "false"}, False),  # explicit setting wins
    ({"HTTPS_ONLY": "1"}, True),
    ({"HTTPS_ONLY": "on"}, True),
    ({"HTTPS_ONLY": "  "}, False),
])
def test_https_only_setting(monkeypatch, env, expected):
    for name in ("RENDER", "HTTPS_ONLY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert config._flag("HTTPS_ONLY", bool(config.os.getenv("RENDER"))) is expected


# ---------- security headers ----------

@pytest.mark.parametrize("path", ["/login", "/api/kbs", "/static/app.js", "/"])
def test_security_headers_on_every_response(client, path):
    """Pages, API errors (401), static files and redirects all carry them."""
    response = client.get(path, follow_redirects=False)
    csp = response.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "same-origin"
    assert "microphone=(self)" in response.headers["permissions-policy"]


def test_hsts_only_when_https_only(client, monkeypatch):
    assert "strict-transport-security" not in client.get("/login").headers
    monkeypatch.setattr(config, "HTTPS_ONLY", True)
    assert client.get("/login").headers["strict-transport-security"] == "max-age=31536000"


def test_security_headers_are_not_duplicated(alice_client):
    """The document route sets its own X-Content-Type-Options; the middleware must not add a second one."""
    doc = add_text("acct2", add_kb("acct2", "文件")["id"], "a.txt", "內容")
    response = alice_client.get(f"/api/documents/{doc['id']}/file")
    assert response.status_code == 200
    assert response.headers.get_list("x-content-type-options") == ["nosniff"]


def test_security_headers_on_unexpected_errors(admin_client, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(main.knowledge, "list_kbs", boom)
    response = TestClient(main.app, raise_server_exceptions=False, cookies=admin_client.cookies).get("/api/kbs")
    assert response.status_code == 500 and "content-security-policy" in response.headers


def test_pages_have_no_inline_scripts_or_styles():
    """The CSP blocks inline <script>, event handler attributes and style="" attributes: none may be left."""
    import re

    for name in ("index.html", "login.html"):
        page = (config.BASE_DIR / "static" / name).read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", page), f"inline <script> in {name}"
        assert not re.search(r"\son[a-z]+\s*=", page), f"event handler attribute in {name}"
        assert not re.search(r"\sstyle\s*=", page), f"style attribute in {name}"
    for name in ("app.js", "avatar.js", "login.js"):
        source = (config.BASE_DIR / "static" / name).read_text(encoding="utf-8")
        assert not re.search(r"""style\s*:\s*[`'"]|setAttribute\(\s*["']style""", source), f"style attribute in {name}"


def test_login_replaces_any_previous_session(client):
    login(client, *ALICE)
    old_cookie = client.cookies.get("session")
    login(client, "admin", "admin-pass-1")
    assert client.cookies.get("session") != old_cookie
    assert client.get("/api/me").json()["account"] == "acct1"


def test_wrong_password_does_not_reveal_whether_the_user_exists(client):
    unknown = client.post("/api/login", json={"username": "ghost", "password": "whatever-1"})
    wrong = client.post("/api/login", json={"username": "alice", "password": "whatever-1"})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


# ---------- authorisation ----------

ADMIN_CALLS = [
    ("get", "/api/admin/accounts", None),
    ("post", "/api/admin/accounts", {"username": "evil", "password": "evil-pass-1", "is_admin": True}),
    ("patch", "/api/admin/accounts/acct1", {"password": "hijacked-1"}),
    ("delete", "/api/admin/accounts/acct1", None),
]


@pytest.mark.parametrize("method, path, body", ADMIN_CALLS)
def test_admin_api_is_403_for_ordinary_users(alice_client, method, path, body):
    kwargs = {"json": body} if body is not None else {}
    assert getattr(alice_client, method)(path, **kwargs).status_code == 403
    assert accounts.authenticate("admin", "admin-pass-1")[0] is not None  # owner untouched


def test_other_accounts_data_is_404_not_403(admin_client, alice_client):
    """Another account's ids behave exactly like ids that do not exist (no information leaks)."""
    kb = add_kb("acct1", "機密")
    doc = add_text("acct1", kb["id"], "薪資.txt", "機密內容")
    room = chats.create_room("acct1", "管理員房間", [kb["id"]])
    conv = chats.today_conversation("acct1", room["key"], [kb["id"]])
    chats.add_message(conv["id"], "user", "機密問題")

    assert alice_client.get(f"/api/documents/{doc['id']}/file").status_code == 404
    assert alice_client.delete(f"/api/documents/{doc['id']}").status_code == 404
    assert alice_client.patch(f"/api/kbs/{kb['id']}", json={"ai_fallback": False}).status_code == 404
    assert alice_client.delete(f"/api/kbs/{kb['id']}").status_code == 404
    assert alice_client.get(f"/api/kbs/{kb['id']}/overview").status_code == 404
    assert alice_client.delete(f"/api/rooms/{room['id']}").status_code == 404
    assert alice_client.get("/api/conversations", params={"room": room["key"]}).status_code == 404
    assert alice_client.get(f"/api/conversations/{conv['id']}/messages").status_code == 404
    assert alice_client.delete(f"/api/conversations/{conv['id']}").status_code == 404
    assert alice_client.post("/api/ask", json={"room": room["key"], "question": "機密"}).status_code == 400
    assert alice_client.get("/api/chat-search", params={"q": "機密"}).json() == []
    assert alice_client.get("/api/documents").json() == []
    # ...and the owner still has everything.
    assert admin_client.get(f"/api/documents/{doc['id']}/file").status_code == 200


def test_room_cannot_tick_another_accounts_kb(alice_client):
    theirs = add_kb("acct1", "機密")
    room = alice_client.post("/api/rooms", json={"name": "偷看", "kb_ids": [theirs["id"]]}).json()
    assert room["kb_ids"] == []
    patched = alice_client.patch(f"/api/rooms/{room['id']}", json={"kb_ids": [theirs["id"]]}).json()
    assert patched["kb_ids"] == []


def test_ask_ignores_kb_ids_sent_by_the_browser(alice_client):
    theirs = add_kb("acct1", "機密")
    add_text("acct1", theirs["id"], "薪資.txt", "機密內容")
    mine = add_kb("acct2", "我的")
    add_text("acct2", mine["id"], "a.txt", "公開內容")
    room = chats.create_room("acct2", "房間", [mine["id"]])
    response = alice_client.post("/api/ask", json={"room": room["key"], "question": "機密",
                                                    "kb_ids": [theirs["id"]]})
    assert "薪資.txt" not in response.text and "機密內容" not in response.text


# ---------- injection ----------

def test_sql_injection_in_login_is_just_a_wrong_password(client):
    response = client.post("/api/login", json={"username": "admin' OR '1'='1", "password": "' OR '1'='1"})
    assert response.status_code == 401


def test_sql_wildcards_in_chat_search_are_literal(alice_client):
    room = chats.create_room("acct2", "房間")
    conv = chats.today_conversation("acct2", room["key"], [])
    chats.add_message(conv["id"], "user", "abc")
    for pattern in ("%", "_", "a_c", "' OR 1=1 --"):
        assert alice_client.get("/api/chat-search", params={"q": pattern}).json() == []


def test_uploaded_html_is_never_served_as_html(alice_client):
    kb = add_kb("acct2", "筆記")
    doc = alice_client.post("/api/documents", data={"kb_id": str(kb["id"])},
                            files={"file": ("x.md", b"<script>alert(1)</script>", "text/html")}).json()
    opened = alice_client.get(f"/api/documents/{doc['id']}/file")
    assert opened.headers["content-type"].startswith("text/plain")
    assert opened.headers["x-content-type-options"] == "nosniff"


def test_html_and_svg_uploads_are_refused(alice_client):
    kb = add_kb("acct2", "筆記")
    for name in ("page.html", "image.svg", "script.js"):
        response = alice_client.post("/api/documents", data={"kb_id": str(kb["id"])},
                                     files={"file": (name, b"<script>alert(1)</script>", "text/html")})
        assert response.status_code == 400


def test_file_name_in_header_cannot_inject_headers(alice_client):
    kb = add_kb("acct2", "筆記")
    doc = add_text("acct2", kb["id"], 'a"\r\nX-Evil: 1.txt', "x")
    opened = alice_client.get(f"/api/documents/{doc['id']}/file")
    assert "x-evil" not in opened.headers
    assert "\r" not in opened.headers["content-disposition"]


def test_frontend_never_uses_innerhtml():
    """XSS: answers, file names and chat titles must be inserted as text, never parsed as HTML."""
    for name in ("app.js", "avatar.js"):
        source = (config.BASE_DIR / "static" / name).read_text(encoding="utf-8")
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
            assert sink not in source, f"{sink} found in {name}"


# ---------- secrets ----------

def test_no_secret_is_hardcoded_in_the_source():
    import re

    pattern = re.compile(r"sk-[A-Za-z0-9_-]{20,}|postgres(?:ql)?://[^\s'\"]+:[^\s'\"@]+@")
    for path in (config.BASE_DIR / "app").glob("*.py"):
        assert not pattern.search(path.read_text(encoding="utf-8")), path.name


def test_password_hashes_are_never_returned(admin_client):
    listing = admin_client.get("/api/admin/accounts").text
    assert "password" not in listing and "pbkdf2" not in listing


def test_session_secret_from_environment_is_used():
    assert config.SESSION_SECRET == "test-session-secret"


def test_new_client_without_cookie_is_anonymous():
    assert TestClient(main.app).get("/api/kbs").status_code == 401
