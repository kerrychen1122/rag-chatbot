"""把本機 SQLite（data/app.db）的所有資料複製到 PostgreSQL（例如 Neon）。

用法（在專案資料夾執行）：
    .venv\\Scripts\\python.exe tools\\migrate_to_postgres.py

程式會：
1. 請你貼上目標資料庫的連線網址（輸入時不顯示，不會留在畫面或紀錄裡）。
2. 在目標資料庫建立資料表，並確認裡面還沒有資料（避免重複匯入）。
3. 複製帳號、資料庫、文件（含原始檔與向量）、聊天室、聊天紀錄、用量紀錄。
4. 逐一詢問每個帳號的新密碼（直接按 Enter＝保留原密碼）。部署到網路上請換成強密碼。

選項：
    --source PATH   來源 SQLite 檔（預設 data/app.db）
    --keep-passwords  不詢問新密碼，全部保留原密碼
"""

import argparse
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BATCH = 200


def main() -> int:
    parser = argparse.ArgumentParser(description="把 SQLite 資料複製到 PostgreSQL")
    parser.add_argument("--source", default=str(ROOT / "data" / "app.db"))
    parser.add_argument("--keep-passwords", action="store_true")
    args = parser.parse_args()

    source = Path(args.source)
    if not source.exists():
        print(f"找不到來源資料庫：{source}")
        return 1

    target_url = os.environ.get("TARGET_DATABASE_URL") or getpass.getpass(
        "貼上 PostgreSQL 連線網址（postgresql://...，輸入時不會顯示）：").strip()
    if not target_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
        print("網址格式不對：應該以 postgresql:// 開頭。")
        return 1

    # 讓 app 的 engine() 連到目標資料庫（一定要在 import app 之前設定）
    os.environ["DATABASE_URL"] = target_url
    sys.path.insert(0, str(ROOT))
    from sqlalchemy import create_engine, func, inspect, select, text

    from app import accounts, chats, knowledge, usage  # noqa: F401  註冊所有資料表
    from app.knowledge import metadata

    src = create_engine(f"sqlite:///{source.as_posix()}")
    dst = knowledge.engine()
    tables = metadata.sorted_tables  # 依外鍵順序：先父表再子表

    try:
        metadata.create_all(dst)
    except Exception as exc:  # noqa: BLE001
        print(f"無法連線或建立資料表：{exc.__class__.__name__}: {exc}")
        return 1

    with dst.connect() as conn:
        filled = [t.name for t in tables if conn.execute(select(func.count()).select_from(t)).scalar()]
    if filled:
        print("目標資料庫已經有資料，為了避免重複匯入而停止：" + "、".join(filled))
        print("如果要重新匯入，請先在 Neon 清空資料庫（或建立一個新的資料庫）。")
        return 1

    src_columns = {name: {c["name"] for c in inspect(src).get_columns(name)}
                   for name in inspect(src).get_table_names()}
    with src.connect() as s, dst.begin() as d:
        for table in tables:
            if table.name not in src_columns:
                print(f"  {table.name}：來源沒有這個資料表，略過")
                continue
            cols = [c for c in table.columns if c.name in src_columns[table.name]]
            result = s.execute(select(*cols))
            total = 0
            while True:
                rows = result.mappings().fetchmany(BATCH)
                if not rows:
                    break
                d.execute(table.insert(), [dict(r) for r in rows])
                total += len(rows)
            print(f"  {table.name}：{total} 筆")
        # 讓自動編號從目前最大的 id 之後繼續
        for table in tables:
            pk = list(table.primary_key.columns)
            if len(pk) == 1 and pk[0].autoincrement is not False and pk[0].type.python_type is int:
                d.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table.name}', '{pk[0].name}'), "
                    f"COALESCE((SELECT MAX({pk[0].name}) FROM {table.name}), 1), "
                    f"(SELECT MAX({pk[0].name}) FROM {table.name}) IS NOT NULL)"))

    if not args.keep_passwords:
        print("\n設定新密碼（直接按 Enter＝保留原密碼；輸入時不會顯示）：")
        with dst.begin() as d:
            for acct_id, username in d.execute(select(accounts.accounts.c.id, accounts.accounts.c.username)).all():
                while True:
                    pw = getpass.getpass(f"  {acct_id}（帳號 {username}）新密碼：")
                    if not pw:
                        break
                    if len(pw) < 8:
                        print("    至少 8 個字元，請重新輸入。")
                        continue
                    if getpass.getpass("    再輸入一次：") != pw:
                        print("    兩次不一樣，請重新輸入。")
                        continue
                    d.execute(accounts.accounts.update().where(accounts.accounts.c.id == acct_id)
                              .values(password_hash=accounts.hash_password(pw)))
                    print("    已更新。")
                    break

    print("\n完成。Render 的 APP_ACCOUNTS 只會新增資料庫裡還沒有的帳號，"
          "已搬過去的帳號以這裡設定的密碼登入。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
