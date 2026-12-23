"""Проверяет страницы настоящей книги: каждая пара видна целиком на одной странице.
Запуск из корня репозитория: uv run python -m tools.check_pages [номер книги]
Работает с копией базы, поэтому место чтения и устройства не меняются."""
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

from reader import db, devices
from reader.web import create_app
from tests.browser.conftest import SIZES, SPLIT_PAIRS

PORT = 8799
ALL_SPLIT = SPLIT_PAIRS.replace("< frame.clientHeight - 60", "< 1e9")


def main() -> None:
    source = db.data_dir()
    copy = Path(tempfile.mkdtemp())
    with sqlite3.connect(source / "reader.db") as a, sqlite3.connect(copy / "reader.db") as b:
        a.backup(b)
    os.environ["READER_DATA"] = str(copy)
    con = db.connect()
    book = int(sys.argv[1]) if len(sys.argv) > 1 else con.execute("select min(id) from book").fetchone()[0]
    chapters = con.execute("select count(*) from chapter where book_id = ?", (book,)).fetchone()[0]
    server = uvicorn.Server(uvicorn.Config(create_app(db.connect), port=PORT, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    failed = False
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        for kind, (width, height) in SIZES.items():
            token = devices.login(con, devices.new_code(con, time.time()), {"kindle": "Kindle", "phone": "iPhone"}.get(kind, "Macintosh"), time.time())
            for size in ("17", "24"):
                context = browser.new_context(viewport={"width": width, "height": height})
                context.add_cookies([{"name": "reader_device", "url": f"http://127.0.0.1:{PORT}", "value": token}])
                context.add_init_script(f"localStorage.setItem('view', '{{\"fs\":\"{size}\"}}')")
                page, pages, bad, tall, slow = context.new_page(), 0, [], [], 0
                for n in range(1, chapters + 1):
                    page.goto(f"http://127.0.0.1:{PORT}/books/{book}/chapters/{n}#at-1")
                    page.wait_for_function("() => window.Reader && Reader.ready")
                    pages += page.evaluate("Reader.pages()")
                    slow = max(slow, page.evaluate("() => { const t = performance.now(); window.dispatchEvent(new Event('resize')); return performance.now() - t }"))
                    bad += page.evaluate(SPLIT_PAIRS)
                    tall += page.evaluate(ALL_SPLIT)
                print(f"{kind}, размер {size}: страниц {pages}, разорвано {len(bad)} {bad[:10]}, выше экрана {len(tall)} {tall[:20]}, раскладка до {slow:.0f} мс", flush=True)
                failed |= bool(bad)
                context.close()
        browser.close()
    server.should_exit = True
    con.close()
    shutil.rmtree(copy)
    sys.exit(failed)


if __name__ == "__main__":
    main()
