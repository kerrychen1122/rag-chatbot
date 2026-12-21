"""What a person does in the browser: sign in, build a knowledge base, tick it, ask, see the answer.

These drive the JavaScript in static/ (forms, the manager dialog, the streamed answer as it is drawn),
which the API tests never run.
"""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from app import chats

from ..conftest import ALICE, add_kb, add_text


def sign_in(page: Page, base: str, user: tuple[str, str] = ALICE) -> None:
    page.goto(f"{base}/login")
    page.get_by_label("帳號").fill(user[0])
    page.get_by_label("密碼").fill(user[1])
    page.get_by_role("button", name="登入").click()
    expect(page).to_have_url(f"{base}/")
    expect(page.locator("#user-name")).to_contain_text(user[0])


def ask(page: Page, question: str) -> None:
    box = page.locator("#question")
    expect(box).to_be_enabled()
    box.fill(question)
    box.press("Enter")


def test_pages_need_login_and_a_wrong_password_is_refused(page: Page, live_server):
    page.goto(f"{live_server}/")
    expect(page).to_have_url(f"{live_server}/login")

    page.get_by_label("帳號").fill(ALICE[0])
    page.get_by_label("密碼").fill("not-the-password")
    page.get_by_role("button", name="登入").click()
    expect(page.locator("#login-error")).not_to_be_empty()
    expect(page).to_have_url(f"{live_server}/login")
    expect(page.get_by_label("密碼")).to_have_value("")  # cleared for the next try

    sign_in(page, live_server)


def test_build_a_kb_tick_it_and_get_an_answer_with_its_source(page: Page, live_server, ai, tmp_path):
    sign_in(page, live_server)

    page.locator("#kb-name").fill("勞基法")
    page.get_by_role("button", name="新增資料庫").click()
    expect(page.locator("#kb-options")).to_contain_text("📁 勞基法")

    page.get_by_role("button", name="管理資料庫 勞基法").click()
    doc = tmp_path / "加班.txt"
    doc.write_text("加班費的計算方式", encoding="utf-8")
    page.locator("#upload-file").set_input_files(doc)
    page.get_by_role("button", name="上傳文件").click()
    expect(page.locator("#upload-status")).to_contain_text("上傳完成")
    expect(page.locator("#doc-list")).to_contain_text("加班.txt")
    page.locator("#kb-dialog-close").click()
    expect(page.locator("#kb-options")).to_contain_text("📄 1")

    page.locator("#room-name").fill("問答")
    page.get_by_role("button", name="新增聊天室").click()
    expect(page.locator("#question")).to_be_disabled()  # nothing ticked yet
    page.locator("#room-list").get_by_label("勞基法").check()

    ask(page, "加班費怎麼算？")
    card = page.locator(".card-kb")
    expect(card).to_contain_text("📚 資料庫回答")
    expect(card).to_contain_text("根據資料")
    expect(card.locator(".sources")).to_contain_text("加班.txt")
    expect(card.locator(".sources")).to_contain_text("勞基法")


def test_no_answer_in_the_kb_falls_back_to_ai_and_says_so(page: Page, live_server, ai):
    kb = add_kb("acct2", "心臟病")
    add_text("acct2", kb["id"], "心臟.txt", "心肌梗塞的症狀包括胸痛與呼吸困難")
    chats.create_room("acct2", "問答", [kb["id"]])
    sign_in(page, live_server)

    ask(page, "誰發明了電燈泡？")
    card = page.locator(".card-ai")
    expect(card).to_contain_text("這是 AI 的一般知識回答")
    expect(card.locator(".ai-footer")).to_contain_text("此為 AI 回復")
    expect(page.locator(".card-kb")).to_have_count(0)


def test_the_upload_form_takes_photos_but_refuses_other_files(page: Page, live_server, ai, tmp_path):
    add_kb("acct2", "哺乳")
    sign_in(page, live_server)
    page.get_by_role("button", name="管理資料庫 哺乳").click()

    other = tmp_path / "setup.exe"
    other.write_bytes(b"MZ")
    page.locator("#upload-file").set_input_files(other)
    page.get_by_role("button", name="上傳文件").click()
    expect(page.locator("#upload-status")).to_contain_text("只支援")
    expect(page.locator("#doc-list")).not_to_contain_text("setup.exe")

    photo = tmp_path / "海報.jpg"  # refused by the browser before the fix of d854b46
    photo.write_bytes(b"\xff\xd8\xff-fake-jpeg")
    page.locator("#upload-file").set_input_files(photo)
    page.get_by_role("button", name="上傳文件").click()
    expect(page.locator("#upload-status")).to_contain_text("上傳完成")
    expect(page.locator("#doc-list")).to_contain_text("海報.jpg")


def test_a_room_only_searches_the_kbs_ticked_under_it(page: Page, live_server, ai):
    labor = add_kb("acct2", "勞基法")
    heart = add_kb("acct2", "心臟病")
    add_text("acct2", labor["id"], "加班.txt", "加班費的計算方式")
    add_text("acct2", heart["id"], "心臟.txt", "心肌梗塞的症狀")
    chats.create_room("acct2", "問答", [labor["id"]])
    sign_in(page, live_server)

    room = page.locator("#room-list")
    expect(room.get_by_label("勞基法")).to_be_checked()
    expect(room.get_by_label("心臟病")).not_to_be_checked()
    expect(room).to_contain_text("💬 問答")

    room.get_by_label("心臟病").check()
    expect(room.locator(".room-kbs")).to_contain_text(re.compile("勞基法・心臟病|心臟病・勞基法"))
    page.reload()  # the ticks are saved, not just drawn
    expect(page.locator("#room-list").get_by_label("心臟病")).to_be_checked()


def test_enter_sends_and_shift_enter_starts_a_new_line(page: Page, live_server, ai):
    """The box says "Enter 送出，Shift+Enter 換行"; for a while Enter did nothing at all."""
    kb = add_kb("acct2", "勞基法")
    add_text("acct2", kb["id"], "加班.txt", "加班費的計算方式")
    chats.create_room("acct2", "問答", [kb["id"]])
    sign_in(page, live_server)

    box = page.locator("#question")
    expect(box).to_be_enabled()
    box.fill("加班費")
    box.press("Shift+Enter")
    box.press_sequentially("怎麼算？")
    expect(box).to_have_value("加班費\n怎麼算？")
    expect(page.locator(".card-kb")).to_have_count(0)  # not sent

    box.press("Enter")
    expect(page.locator(".card-kb")).to_have_count(1)
    expect(box).to_have_value("")


def test_logging_out_ends_the_session(page: Page, live_server):
    sign_in(page, live_server)
    page.get_by_role("button", name="登出").click()
    expect(page).to_have_url(f"{live_server}/login")
    page.goto(f"{live_server}/")
    expect(page).to_have_url(f"{live_server}/login")
