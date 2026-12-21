"""Accounts: password hashing, login, and the owner / self-protection rules."""

import pytest

from app import accounts, chats, knowledge, usage

from .conftest import add_kb, add_text


def test_hash_is_salted_pbkdf2_and_verifies():
    first, second = accounts.hash_password("pw-123456"), accounts.hash_password("pw-123456")
    assert first.startswith("pbkdf2_sha256$") and first != second  # a new salt every time
    assert accounts._verify("pw-123456", first)
    assert not accounts._verify("wrong-pass", first)


def test_production_rounds_are_200k():
    import importlib

    source = importlib.util.find_spec("app.accounts").loader.get_source("app.accounts")
    assert "PBKDF2_ROUNDS = 200_000" in source


@pytest.mark.parametrize("stored", ["", "garbage", "a$b$c", "pbkdf2_sha256$notanumber$salt$digest"])
def test_verify_rejects_malformed_hashes(stored):
    assert accounts._verify("anything", stored) is False


def test_env_accounts_are_imported_with_first_as_owner_admin():
    admin, alice = accounts.get("acct1"), accounts.get("acct2")
    assert admin["is_admin"] and admin["is_owner"]
    assert not alice["is_admin"] and not alice["is_owner"]


def test_authenticate_success_records_last_login():
    match, error = accounts.authenticate(" alice ", "alice-pass-1")
    assert error is None and match["id"] == "acct2"
    assert accounts.get("acct2")["last_login_at"]


@pytest.mark.parametrize("username, password", [("alice", "wrong"), ("nobody", "alice-pass-1")])
def test_authenticate_failure_gives_one_generic_message(username, password):
    assert accounts.authenticate(username, password) == (None, "帳號或密碼不正確。")


def test_disabled_account_cannot_log_in():
    accounts.update_flags("acct2", "acct1", disabled=True)
    assert accounts.authenticate("alice", "alice-pass-1") == (None, "這個帳號已被停用，請聯絡管理員。")
    assert accounts.is_active("acct2") is False
    assert accounts.is_active(None) is False


def test_create_account_validation():
    with pytest.raises(accounts.AccountError, match="帳號名稱"):
        accounts.create("bad name!", "pass-123")
    with pytest.raises(accounts.AccountError, match="至少要 8"):
        accounts.create("bob", "1234567")
    with pytest.raises(accounts.AccountError, match="太長"):
        accounts.create("bob", "x" * 101)
    with pytest.raises(accounts.AccountError, match="已經有人使用"):
        accounts.create("ALICE", "another-pass")
    bob = accounts.create("bob", "bob-pass-1", is_admin=True)
    assert bob["id"].startswith("u") and bob["is_admin"]


def test_owner_cannot_be_deleted_disabled_or_demoted():
    with pytest.raises(accounts.AccountError):
        accounts.delete("acct1", "acct2")
    with pytest.raises(accounts.AccountError):
        accounts.update_flags("acct1", "acct2", disabled=True)
    with pytest.raises(accounts.AccountError):
        accounts.update_flags("acct1", "acct2", is_admin=False)
    with pytest.raises(accounts.AccountError, match="主帳號自己"):
        accounts.reset_password("acct1", "new-pass-1", acting_id="acct2")
    assert accounts.reset_password("acct1", "new-pass-1", acting_id="acct1")["id"] == "acct1"


def test_admin_cannot_lock_themselves_out():
    bob = accounts.create("bob", "bob-pass-1", is_admin=True)
    with pytest.raises(accounts.AccountError, match="自己"):
        accounts.update_flags(bob["id"], bob["id"], disabled=True)
    with pytest.raises(accounts.AccountError, match="自己"):
        accounts.delete(bob["id"], bob["id"])


def test_unknown_account_errors():
    with pytest.raises(accounts.AccountError, match="找不到"):
        accounts.update_flags("nope", "acct1", disabled=False)
    with pytest.raises(accounts.AccountError, match="找不到"):
        accounts.reset_password("nope", "pass-1234")
    with pytest.raises(accounts.AccountError, match="找不到"):
        accounts.delete("nope", "acct1")


def test_same_username_and_password_pair_is_refused():
    bob = accounts.create("bob", "bob-pass-1")
    with accounts.engine().begin() as conn:  # a second "bob" (allowed: told apart by password)
        conn.execute(accounts.accounts.insert().values(
            id="bob2", username="bob", password_hash=accounts.hash_password("other-pass"),
            is_admin=0, disabled=0, created_at="2026-01-01T00:00:00+00:00"))
    with pytest.raises(accounts.AccountError, match="同名"):
        accounts.reset_password("bob2", "bob-pass-1")
    assert accounts.authenticate("bob", "other-pass")[0]["id"] == "bob2"
    assert accounts.authenticate("bob", "bob-pass-1")[0]["id"] == bob["id"]


def test_delete_account_removes_everything_it_owns():
    bob = accounts.create("bob", "bob-pass-1")
    kb = add_kb(bob["id"], "筆記")
    add_text(bob["id"], kb["id"], "a.txt", "內容")
    room = chats.create_room(bob["id"], "房間", [kb["id"]])
    conv = chats.today_conversation(bob["id"], room["key"], [kb["id"]])
    chats.add_message(conv["id"], "user", "hi")
    meter = usage.Meter(bob["id"])
    meter.question("kb", False)
    meter.flush()

    accounts.delete(bob["id"], "acct1")

    assert accounts.get(bob["id"]) is None
    assert knowledge.list_kbs(bob["id"]) == []
    assert chats.list_rooms(bob["id"]) == []
    assert chats.get(bob["id"], conv["id"]) is None
    assert usage.summary(bob["id"])["questions"] == 0
