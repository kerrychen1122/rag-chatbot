"""Failed-login limits: guessing is slowed down, but a stranger cannot lock someone else out."""

from __future__ import annotations

import pytest

from app import accounts, config, loginguard

from .conftest import ALICE, login


def _client_from(client, address: str):
    """Requests through Render's proxy: the visitor's address arrives as the last X-Forwarded-For entry."""
    client.headers["X-Forwarded-For"] = address
    return client


@pytest.fixture
def behind_proxy(monkeypatch):
    monkeypatch.setattr(config, "BEHIND_PROXY", True)


def test_five_wrong_passwords_lock_that_username_from_that_address(client):
    for _ in range(loginguard.MAX_PER_USER_AND_IP):
        assert login(client, "alice", "wrong-password").status_code == 401
    locked = login(client, *ALICE)  # even the right password: the lock is checked first
    assert locked.status_code == 429
    assert "分鐘後再試" in locked.json()["error"]
    assert 0 < int(locked.headers["Retry-After"]) <= loginguard.WINDOW_SECONDS + 1


def test_the_lock_ends_after_the_window(client, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(loginguard.time, "monotonic", lambda: clock[0])
    for _ in range(loginguard.MAX_PER_USER_AND_IP):
        login(client, "alice", "wrong-password")
    assert login(client, *ALICE).status_code == 429
    clock[0] += loginguard.WINDOW_SECONDS
    assert login(client, *ALICE).status_code == 200


def test_a_successful_login_clears_the_count(client):
    for _ in range(loginguard.MAX_PER_USER_AND_IP - 1):
        login(client, "alice", "wrong-password")
    assert login(client, *ALICE).status_code == 200
    for _ in range(loginguard.MAX_PER_USER_AND_IP - 1):
        assert login(client, "alice", "wrong-password").status_code == 401  # counting starts again


def test_a_stranger_cannot_lock_the_owner_out(client, behind_proxy):
    _client_from(client, "203.0.113.9")
    for _ in range(loginguard.MAX_PER_USER_AND_IP + 3):
        login(client, "alice", "wrong-password")
    assert login(client, *ALICE).status_code == 429
    _client_from(client, "198.51.100.7")  # alice, from her own address
    assert login(client, *ALICE).status_code == 200


def test_one_address_trying_many_usernames_is_stopped(client):
    for i in range(loginguard.MAX_PER_IP):
        assert login(client, f"user{i}", "wrong-password").status_code == 401
    assert login(client, "someone-new", "wrong-password").status_code == 429


def test_a_forged_forwarded_for_entry_does_not_change_the_address(client, behind_proxy):
    """A visitor can put anything at the front of X-Forwarded-For; the proxy's own entry is the last one."""
    for i in range(loginguard.MAX_PER_USER_AND_IP):
        _client_from(client, f"10.0.0.{i}, 203.0.113.9")
        login(client, "alice", "wrong-password")
    _client_from(client, "10.9.9.9, 203.0.113.9")
    assert login(client, *ALICE).status_code == 429


def test_without_a_proxy_the_header_is_ignored(client):
    """Run directly (locally, in Docker), anyone could send X-Forwarded-For: it must not pick the address."""
    for i in range(loginguard.MAX_PER_USER_AND_IP):
        _client_from(client, f"10.0.0.{i}")
        login(client, "alice", "wrong-password")
    assert login(client, *ALICE).status_code == 429


def test_an_empty_form_or_a_disabled_account_is_not_counted(client):
    """Only a wrong username/password pair is a guess; the right password of a disabled account is not."""
    for _ in range(loginguard.MAX_PER_USER_AND_IP + 1):
        assert client.post("/api/login", json={"username": "alice", "password": ""}).status_code == 400
    accounts.update_flags("acct2", "acct1", disabled=True)
    for _ in range(loginguard.MAX_PER_USER_AND_IP + 1):
        response = login(client, *ALICE)
        assert response.status_code == 401 and "停用" in response.json()["error"]
    accounts.update_flags("acct2", "acct1", disabled=False)
    assert login(client, *ALICE).status_code == 200


def test_memory_stays_bounded(monkeypatch):
    monkeypatch.setattr(loginguard, "MAX_KEYS", 10)
    for i in range(50):
        loginguard.record_failure(f"user{i}", "203.0.113.9")
    assert len(loginguard._failures) <= 11


def test_new_passwords_need_eight_characters(admin_client):
    short = admin_client.post("/api/admin/accounts", json={"username": "bob", "password": "seven-7"})
    assert short.status_code == 400 and "8" in short.json()["error"]
    assert admin_client.post("/api/admin/accounts", json={"username": "bob", "password": "eight-88"}).status_code == 200
