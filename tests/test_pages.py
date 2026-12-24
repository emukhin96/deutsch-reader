"""Страницы библиотеки. Тексты взяты из docs/system/mockups.html."""
import re

import pytest
from starlette.testclient import TestClient

from reader import db, devices, library
from reader.web import create_app
from reader.worker import Worker
from tests import books
from tests.fakes import FakeEngine


@pytest.fixture
def client(con):
    with TestClient(create_app(db.connect), follow_redirects=False) as c:
        c.cookies.set("reader_device", devices.login(con, devices.new_code(con, 1), "iPhone", 1))
        yield c


@pytest.fixture
def run(con):
    def go(engine=None):
        worker = Worker(db.connect, engine or FakeEngine())
        while worker.run_once():
            pass
    return go


@pytest.fixture
def upload(client, tmp_path):
    def send(name="de.epub", chapters=books.DE, to="/books", **kw):
        path = books.epub(tmp_path / name, chapters, **kw)
        return client.post(to, files={"file": (name, path.read_bytes())})
    return send


def text(response):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", response.text))


def set_state(con, kind, state, progress=0, error=None):
    con.execute("update material set state = ?, progress = ?, error = ? where kind = ?", (state, progress, error, kind))
    con.commit()


def test_empty_library_invites(client):
    assert "Добавьте первую книгу" in text(client.get("/"))


def test_s1_library_shows_progress(client, con, upload):
    assert upload().headers["location"] == "/books/1/materials"
    set_state(con, "de", "готовится", 60)
    page = client.get("/")
    assert "Die Verwandlung" in page.text and "Franz Kafka" in page.text
    assert "Готовится, 60 %" in text(page)
    assert 'http-equiv="refresh" content="5"' in page.text


def test_kindle_refreshes_rarely(client, con, upload):
    con.execute("update device set kind = 'kindle'")
    con.commit()
    upload()
    page = client.get("/").text
    assert 'content="30"' in page
    assert 'href="/books/new"' not in page  # на Kindle нет файлов, которые можно загрузить


def test_s2_library_ready(client, con, upload, run):
    upload()
    run()
    page = client.get("/")
    assert "Можно читать. Перевода нет" in text(page)
    assert "http-equiv" not in page.text
    upload("ru.epub", books.RU, "/books/1/translation", lang="ru")
    assert "Можно читать. Перевод готовится" in text(client.get("/"))
    run()
    con.execute("insert into place(book_id, sentence_n, version, updated_at) values (1, 2, 1, 0)")
    con.commit()
    assert "Глава 1, 50 %. Есть перевод" in text(client.get("/"))


def test_s4_open_before_ready(client, con, upload):
    upload()
    set_state(con, "de", "готовится", 60)
    page = text(client.get("/books/1"))
    assert "Готовим немецкий текст" in page
    assert "Делим текст на предложения, готово 60 %. Книга откроется, когда этот шаг закончится." in page
    set_state(con, "de", "ошибка", error="Файл повреждён.")
    page = text(client.get("/books/1"))
    assert "Файл повреждён." in page and "Повторить" in page


def test_s8_both_texts_not_ready(client, upload):
    upload()
    upload("ru.epub", books.RU, to="/books/1/translation", lang="ru")
    page = text(client.get("/books/1"))
    assert "Готовим немецкий текст" in page and "перевод" not in page


def test_s10_s15_s17_s19_s21_materials(client, con, upload, run):
    upload()
    upload("ru.epub", books.RU, "/books/1/translation", lang="ru")
    page = text(client.get("/books/1/materials"))
    assert "Немецкий текст Ожидает" in page and "Перевод Ожидает немецкий текст" in page
    run(FakeEngine(error=RuntimeError("x")))
    page = client.get("/books/1/materials")
    assert "Немецкий текст Готов" in text(page) and "Подготовка остановилась." in text(page)
    material = con.execute("select id from material where kind = 'ru'").fetchone()[0]
    assert client.post(f"/materials/{material}/retry").headers["location"] == "/books/1/materials"
    assert "Перевод Ожидает" in text(client.get("/books/1/materials"))
    assert client.post(f"/materials/{material}/retry").status_code == 409


def test_s12_file_refused(client):
    r = client.post("/books", files={"file": ("roman.azw3", b"x")})
    assert r.status_code == 400
    assert "Файл roman.azw3 не открывается. Выберите EPUB или TXT." in text(r)


def test_s12_no_file_chosen(client):
    r = client.post("/books", files={"file": ("", b"")})
    assert r.status_code == 400 and "Выберите файл" in text(r)


def test_s12_too_big(client, monkeypatch):
    monkeypatch.setattr("reader.web.MAX_FILE", 10)
    r = client.post("/books", files={"file": ("a.txt", b"Es war kein Traum.")})
    assert r.status_code == 400 and "больше 100 МБ" in text(r)


def test_s13_duplicate(client, upload):
    upload(title="Effi Briest")
    r = upload("other.epub", title="Effi Briest")
    assert r.status_code == 409
    assert "Этот файл уже загружен в книгу «Effi Briest»." in text(r)
    assert "Открыть «Effi Briest»" in text(r) and "Выбрать другой файл" in text(r)


def test_s27_delete_translation(client, con, upload, run):
    upload()
    upload("ru.epub", books.RU, "/books/1/translation", lang="ru")
    run()
    page = text(client.get("/books/1/translation/delete"))
    assert "Удалить перевод?" in page and "Параллельный текст и разборы исчезнут. Немецкий текст, закладки и словарик останутся." in page
    assert library.material(con, 1, "ru")
    assert client.post("/books/1/translation/delete").headers["location"] == "/books/1/materials"
    assert not library.material(con, 1, "ru")


def test_s6_delete_book(client, con, upload):
    upload(title="Effi Briest")
    page = text(client.get("/books/1/delete"))
    assert "Удалить «Effi Briest»?" in page and "Оставить" in page
    assert client.post("/books/1/delete").headers["location"] == "/"
    assert library.shelf(con) == []


def test_title_with_markup_is_escaped(client, upload):
    upload(title="&lt;script&gt;alert(1)&lt;/script&gt;")
    for path in ("/", "/books/1/materials", "/books/1/delete"):
        assert "<script>alert" not in client.get(path).text


def test_missing_book(client):
    for path in ("/books/9", "/books/9/materials", "/books/9/delete", "/books/9/chapters/1"):
        r = client.get(path)
        assert r.status_code == 404 and "Такой страницы нет" in text(r), path


def test_no_outside_requests(client, upload):
    upload()
    for path in ("/", "/books/new", "/books/1/materials", "/devices", "/static/reader.css"):
        r = client.get(path)
        assert "http://" not in r.text and "https://" not in r.text
    assert "default-src 'self'" in client.get("/").headers["content-security-policy"]


def test_place_route(client, con, upload, run):
    upload()
    run()
    client.get("/books/1")
    r = client.post("/books/1/place", json={"sentence": 3, "base": 1})
    assert r.status_code == 200 and r.json() == {"sentence": 3, "chapter": 1, "version": 2, "device": "iPhone"}
    r = client.post("/books/1/place", json={"sentence": 2, "base": 1})
    assert r.status_code == 409 and r.json()["sentence"] == 3
    assert client.post("/books/1/place", json={"sentence": 99, "base": 2}).status_code == 400
    assert client.post("/books/1/place", json={"sentence": "x", "base": 2}).status_code == 400
    assert client.post("/books/1/place", content=b"{").status_code == 400


def test_updated_files_replace_old_copies(client):
    """После обновления читалки браузер не показывает старое оформление."""
    page = client.get("/devices").text
    links = re.findall(r'"(/static/[^"]+)"', page)
    assert links and all(re.search(r"\?v=[0-9a-f]{8}$", link) for link in links)
    assert all(client.get(link).status_code == 200 for link in links)
    assert client.get("/static/reader.css").headers["cache-control"] == "no-cache"
