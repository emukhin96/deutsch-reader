"""Страницы словарика и закладок, ответы для страницы чтения."""
import pytest
from starlette.testclient import TestClient

from reader import bookmarks, cli, db, devices, words
from reader.web import create_app
from tests.test_pages import text

SENTENCE = "/books/1/sentences/3"


@pytest.fixture
def client(con, language, small_book):
    with TestClient(create_app(db.connect, language=language), follow_redirects=False) as c:
        c.cookies.set("reader_device", devices.login(con, devices.new_code(con, 1), "iPhone", 1))
        yield c


@pytest.fixture
def entry(con, client, language):
    client.post("/words", json={"book": 1, "sentence": 3, "text": "Traum"})
    language.answer()
    return words.get(con, 1)


def test_s171_s173_s179_lookup(client, language):
    assert client.post(SENTENCE + "/lookup", json={"text": "Traum"}).json()["state"] == "готовится"
    language.answer()
    found = client.get(SENTENCE + "/lookup", params={"text": "Traum"}).json()
    assert (found["state"], found["headword"], found["entry"]) == ("готов", "der Traum", None)


def test_s63_second_save_answers_with_same_entry(client):
    body = {"book": 1, "sentence": 3, "text": "Traum"}
    first, again = client.post("/words", json=body), client.post("/words", json=body)
    assert (first.status_code, again.status_code) == (201, 200) and first.json()["id"] == again.json()["id"]


@pytest.mark.parametrize("path, body", [
    ("/words", {}), ("/words", []), ("/words", {"book": 1, "sentence": "3", "text": "x"}), ("/words", {"book": 1, "sentence": 3, "text": " "}),
    ("/bookmarks", {"book": 1, "from": 1}), (SENTENCE + "/lookup", {}), (SENTENCE + "/lookup", {"text": "x" * 3000}), (SENTENCE + "/lookup", {"text": ""})])
def test_bad_requests(client, path, body):
    assert client.post(path, json=body).status_code == 400


def test_unknown_places_are_404(client):
    assert client.post("/books/1/sentences/99/lookup", json={"text": "x"}).status_code == 404
    assert client.post("/books/9/sentences/1/analysis", json={}).status_code == 404
    assert client.post("/bookmarks", json={"book": 1, "from": 1, "to": 99}).status_code == 404
    for path in ("/words/9", "/words/9/delete", "/books/9/bookmarks"):
        assert client.get(path).status_code == 404


def test_s100_s102_analysis(client, language):
    assert client.post(SENTENCE + "/analysis", json={"again": False}).json()["state"] == "готовится"
    language.answer()
    found = client.get(SENTENCE + "/analysis").json()
    assert found["state"] == "готов" and found["idioms"][0]["de"] == "kein Traum sein"


def test_s64_s76_list_shows_every_source(client, con, entry, tmp_path):
    path = tmp_path / "f.tsv"
    path.write_text("Wir verlieren an Höhe.\tМы теряем высоту.\t\tMayday 12:31\n", encoding="utf-8")
    con.execute("insert into setting values ('films', ?)", (str(path),))
    con.commit()
    page = text(client.get("/words"))
    assert "der Traum сон; мечта Die Verwandlung, глава 1" in page and "Фильм: Mayday 12:31" in page
    assert "der Traum" not in text(client.get("/words?origin=film"))
    client.post("/books/1/delete")
    assert "глава 1. Книга удалена" in text(client.get("/words?origin=book&page=1"))
    assert client.get("/words?page=99999999&origin=x").status_code == 200


def test_unreadable_film_file_is_shown(client, con):
    con.execute("insert into setting values ('films', '/nowhere/f.tsv')")
    con.commit()
    assert "нет на месте" in text(client.get("/words"))


def test_s73_edit_page(client, con, entry):
    page = client.get("/words/1").text
    assert "/books/1/chapters/1#at-3" in page and "die Träume" in page
    assert client.post("/words/1", data={"de": "der Traum", "ru": "", "example": ""}).status_code == 400
    assert client.post("/words/1", data={"de": "der Traum", "ru": "сновидение", "example": "x"}).headers["location"] == "/words"
    assert words.get(con, 1)["ru"] == "сновидение"


def test_s77_delete_page(client, con, entry):
    assert "Удалить «der Traum»?" in text(client.get("/words/1/delete"))
    client.post("/words/1/delete")
    assert "der Traum" not in text(client.get("/words"))


def test_markup_in_entry_is_escaped(client, con, entry):
    words.edit(con, 1, "<img src=x>", "<b>", "")
    for path in ("/words", "/words/1", "/words/1/delete"):
        assert "<img" not in client.get(path).text


def test_s167_anki_file(client, entry):
    answer = client.get("/words/anki")
    assert "attachment" in answer.headers["content-disposition"] and "der Traum" in answer.text


def test_s138_s140_s142_bookmarks_page(client, con):
    assert client.post("/bookmarks", json={"book": 1, "from": 2, "to": 3}).status_code == 201
    assert client.post("/bookmarks", json={"book": 1, "from": 2, "to": 3}).status_code == 200
    assert "Повторить: 1" in text(client.get("/books/1/bookmarks")) and "2 предложения" in text(client.get("/books/1/bookmarks"))
    client.post("/bookmarks/1", data={"learned": "1"})
    assert "Освоены: 1" in text(client.get("/books/1/bookmarks"))
    assert client.post("/bookmarks/1", data={"learned": "1"}).status_code == 409
    client.post("/bookmarks/1", data={})
    assert bookmarks.get(con, 1)["state"] == "к повторению"
    assert "Закладки 1" in text(client.get("/books/1/contents"))
    client.post("/bookmarks/1/delete")
    assert "Закладки" not in text(client.get("/books/1/contents"))


def test_films_command(con, tmp_path, capsys):
    path = tmp_path / "f.tsv"
    path.write_text("Ja.\tДа.\t\tFilm 0:01\n", encoding="utf-8")
    cli.main(["films", str(path)])
    cli.main(["films"])
    out = capsys.readouterr().out
    assert out.count(str(path)) == 2 and "словарике: 1" in out
