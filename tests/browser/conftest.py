import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from reader import db, devices, library
from reader.language import Language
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
def server(data, model):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    queue, working = Language(db.connect, model), True

    def answer():
        while working:
            if not queue.run_once():
                time.sleep(0.02)

    threading.Thread(target=answer, daemon=True).start()
    srv = uvicorn.Server(uvicorn.Config(create_app(db.connect, language=queue), port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    while not srv.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{port}"
    working = False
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


PLACES = ["im Zimmer", "auf dem Hof", "am Fenster", "unter dem Tisch", "hinter der Tür"]


def prose(paragraphs):
    """Проза с абзацами разной длины: от одной реплики до девяти предложений."""
    n, out = 0, []
    for i in range(paragraphs):
        de, ru = [], []
        for _ in range([1, 4, 2, 9, 1, 6, 3][i % 7]):
            n += 1
            words = [2, 14, 5, 22, 8, 3, 11][n % 7]
            de.append(f"Satz {n} steht " + " und ".join(PLACES[(n + k) % 5] for k in range(words // 2)) + ".")
            ru.append(f"Фраза {n} стоит " + " и ещё ".join("рядом с окном" for _ in range(words // 2)) + ".")
        out.append((de, ru))
    return out


@pytest.fixture
def long_book(con, tmp_path):
    """Две главы прозы. Одна пара пересекает границу абзаца, другая границу главы."""
    pars = prose(42)
    halves = (pars[:28], pars[28:])
    de = [(t, [" ".join(d) for d, _ in half]) for t, half in zip(("I", "II"), halves)]
    ru = [(t, [" ".join(r) for _, r in half]) for t, half in zip(("I", "II"), halves)]
    book_id = library.add_book(con, books.epub(tmp_path / "lde.epub", de), "lde.epub")
    library.add_translation(con, book_id, books.epub(tmp_path / "lru.epub", ru, lang="ru"), "lru.epub")
    total = sum(len(d) for d, _ in pars)
    edge = sum(len(d) for d, _ in halves[0])
    joined = [4, edge - 1]  # предложения 5 и 6 стоят в разных абзацах, edge и edge + 1 в разных главах
    beads, i = [], 0
    while i < total:
        step = 2 if i in joined else 1
        beads.append((list(range(i, i + step)),) * 2)
        i += step
    worker = Worker(db.connect, FakeEngine(beads, [0.9] * len(beads)))
    while worker.run_once():
        pass
    rows = con.execute("select de_from, de_to from pair where book_id = ? and de_to > de_from", (book_id,)).fetchall()
    assert [tuple(r) for r in rows] == [(5, 6), (edge, edge + 1)]
    return book_id


# Для каждой пары: на какой странице все её строки видны целиком. Пара выше экрана может делиться.
SPLIT_PAIRS = """() => {
  const clip = document.getElementById('clip'), frame = document.getElementById('frame'), found = {}, bad = [];
  const pairs = [...document.querySelectorAll('[data-pair]:not(.missing)')].map(ru => {
    const parts = getComputedStyle(ru.parentNode).display === 'none' ? [] : [ru];
    for (let n = +ru.dataset.from; n <= +ru.dataset.to; n++) if (document.getElementById('s' + n)) parts.push(document.getElementById('s' + n));
    return [ru.dataset.from, parts] });
  const lh = e => parseFloat(getComputedStyle(e.parentNode).lineHeight);
  for (let i = 0; i < Reader.pages(); i++) { Reader.turnTo(i); const c = clip.getBoundingClientRect();
    if (c.height > frame.clientHeight + 1) bad.push('page ' + i);
    pairs.forEach(([n, parts]) => { if (parts.every(e => [...e.getClientRects()].every(q => {
      const m = (q.top + q.bottom) / 2, h = lh(e) / 2; return m - h >= c.top - 1.5 && m + h <= c.bottom + 1.5 }))) found[n] = i }) }
  pairs.forEach(([n, parts]) => { if (n in found) return;
    let columns = {}; parts.forEach(e => { const tops = new Set([...e.getClientRects()].map(q => Math.round((q.top + q.bottom) / 2 / 6)));
      const wide = frame.clientWidth >= 900; const k = wide ? e.className + e.tagName + (e.dataset.pair ? 'ru' : 'de') : 'one'; columns[k] = (columns[k] || 0) + tops.size * lh(e) });
    if (Math.max(...Object.values(columns)) < frame.clientHeight - 60) bad.push(n) });
  Reader.turnTo(0); return bad }"""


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

    def choose(self, name, value):
        """Выбирает вариант настройки в открытой панели «Вид»."""
        self.page.wait_for_timeout(450)  # сразу после выбора поля не отвечают на второе касание
        self.page.click(f"#v-{name}")
        self.page.click(f"#v-{name}-list [data-value='{value}']")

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
