import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from reader import db, devices, library
from reader.web import create_app
from reader.worker import Worker
from tests import books
from tests.fakes import FakeEngine

SIZES = {"phone": (390, 844), "kindle": (620, 820), "computer": (1280, 900)}
LONG = "Und " + ", ".join(f"er sah das Zimmer Nummer {i}" for i in range(140)) + "."


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="chrome", args=["--no-proxy-server"])
        except Exception:
            b = p.chromium.launch(args=["--no-proxy-server"])
        yield b
        b.close()


@pytest.fixture
def server(data):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(db.connect), port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    while not srv.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join()


@pytest.fixture
def book(con, tmp_path):
    """Три главы по 15 абзацев. В первой: вторая пара сомнительная, у третьей нет перевода."""
    def chapters(source):
        a, b = source[0][1], source[1][1][0][:-1]
        long = ", ".join([b] + [b.lower()] * 5) + "."  # глава занимает несколько страниц и на широком экране
        return [(t, [a[1], a[0], long] * 5) for t in ("I", "II", "III")]

    ru = [(t, ps) for t, ps in chapters(books.RU)]
    book_id = library.add_book(con, books.epub(tmp_path / "de.epub", chapters(books.DE)), "de.epub")
    library.add_translation(con, book_id, books.epub(tmp_path / "ru.epub", ru, lang="ru"), "ru.epub")
    beads = [([i], [i]) for i in range(60)]
    beads[2] = ([2], [])
    scores = [0.9] * 59
    scores[1] = 0.2
    worker = Worker(db.connect, FakeEngine(beads, scores))
    while worker.run_once():
        pass
    return book_id


class Reader:
    """Страница чтения глазами читателя."""

    def __init__(self, page, url, book_id):
        self.page, self.url, self.book = page, url, book_id

    def open(self, path=None):
        self.page.goto(self.url + (path or f"/books/{self.book}"))
        self.page.wait_for_function("() => window.Reader && Reader.ready")
        return self

    def first(self):
        """Номер первого предложения, которое начинается на странице."""
        return self.page.evaluate("Reader.first()")

    def next(self, times=1):
        for _ in range(times):
            before = self.page.evaluate("location.href + Reader.page()")
            self.page.click("#next")
            self.page.wait_for_function("b => window.Reader && Reader.ready && location.href + Reader.page() !== b", arg=before)

    def prev(self):
        before = self.page.evaluate("location.href + Reader.page()")
        self.page.click("#prev")
        self.page.wait_for_function("b => window.Reader && Reader.ready && location.href + Reader.page() !== b", arg=before)

    def tap(self, n):
        self.page.evaluate("n => Reader.show(n)", n)
        box = self.page.evaluate("n => { const r = document.getElementById('s' + n).getClientRects()[0]; return [r.left + r.width / 2, r.top + r.height / 2] }", n)
        self.page.mouse.click(*box)

    def visible(self, selector):
        return self.page.locator(selector).is_visible()


@pytest.fixture
def open_reader(browser, server, con, book):
    contexts = []

    def make(kind="phone", **kw):
        width, height = SIZES[kind]
        context = browser.new_context(viewport={"width": width, "height": height}, **kw)
        context.set_default_timeout(8000)
        contexts.append(context)
        agent = {"phone": "iPhone", "kindle": "Kindle", "computer": "Macintosh"}[kind]
        context.add_cookies([{"name": "reader_device", "url": server,
                              "value": devices.login(con, devices.new_code(con, time.time()), agent, time.time())}])
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and page.errors.append(m.text))
        return Reader(page, server, book)

    make.contexts = contexts
    yield make
    for c in contexts:
        for page in c.pages:
            assert not getattr(page, "errors", []), page.errors
        c.close()


@pytest.fixture
def saved(con, book):
    """Место чтения на сервере; ждёт нужного значения."""
    def read(expected=None):
        for _ in range(100):
            n = con.execute("select sentence_n from place where book_id = ?", (book,)).fetchone()[0]
            if expected is None or n == expected:
                return n
            time.sleep(0.05)
        return n
    return read
