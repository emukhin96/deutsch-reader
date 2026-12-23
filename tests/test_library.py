import shutil

import pytest

from reader import db, library
from reader.importer import Unreadable
from reader.worker import Worker
from tests import books
from tests.fakes import FakeEngine


@pytest.fixture
def de(tmp_path):
    return books.epub(tmp_path / "de.epub", books.DE)


@pytest.fixture
def ru(tmp_path):
    return books.epub(tmp_path / "ru.epub", books.RU, title="Превращение", lang="ru")


@pytest.fixture
def worker(con):
    return Worker(db.connect, FakeEngine())


def run(worker):
    while worker.run_once():
        pass


def states(con, book_id):
    return {r["kind"]: r["state"] for r in con.execute("select kind, state from material where book_id = ?", (book_id,))}


def files(data):
    return sorted(p.name for p in (data / "books").rglob("*") if p.is_file())


def test_s1_s10_book_appears_before_ready(con, de):
    book_id = library.add_book(con, de, "Kafka.epub")
    [row] = library.shelf(con)
    assert (row["id"], row["title"], row["author"], row["state"]) == (book_id, "Die Verwandlung", "Franz Kafka", "недоступна")
    assert states(con, book_id) == {"de": "ожидает"}


def test_s2_s17_book_opens_when_german_ready(con, de, worker):
    book_id = library.add_book(con, de, "Kafka.epub")
    run(worker)
    assert library.shelf(con)[0]["state"] == "доступна"
    assert states(con, book_id) == {"de": "готов"}
    rows = con.execute("select n, text from sentence where book_id = ? order by n", (book_id,)).fetchall()
    assert [r["n"] for r in rows] == [1, 2, 3, 4]
    assert rows[2]["text"] == "Es war kein Traum."


def test_s3_german_text_cannot_be_prepared_twice(con, de, worker):
    book_id = library.add_book(con, de, "Kafka.epub")
    run(worker)
    with pytest.raises(library.Impossible):
        library.retry(con, con.execute("select id from material").fetchone()[0])
    assert con.execute("select count(*) from sentence where book_id = ?", (book_id,)).fetchone()[0] == 4


def test_s12_bad_file_not_stored(con, tmp_path, data):
    bad = tmp_path / "roman.azw3"
    bad.write_bytes(b"x")
    with pytest.raises(Unreadable, match="roman.azw3"):
        library.add_book(con, bad, "roman.azw3")
    assert library.shelf(con) == []
    assert files(data) == []


def test_s13_duplicate_names_book(con, de, tmp_path):
    book_id = library.add_book(con, de, "Kafka.epub")
    with pytest.raises(library.Duplicate) as e:
        library.add_book(con, shutil.copy(de, tmp_path / "copy.epub"), "Andere.epub")
    assert (e.value.book_id, e.value.title) == (book_id, "Die Verwandlung")
    assert len(library.shelf(con)) == 1


def test_second_translation_is_refused(con, de, ru, tmp_path):
    book_id = library.add_book(con, de, "Kafka.epub")
    library.add_translation(con, book_id, ru, "ru.epub")
    other = books.epub(tmp_path / "ru2.epub", books.RU[:1], lang="ru")
    with pytest.raises(library.Impossible, match="уже есть перевод"):
        library.add_translation(con, book_id, other, "ru2.epub")


def test_s15_translation_waits_for_german(con, de, ru, worker, tmp_path):
    first = library.add_book(con, de, "Kafka.epub")
    con.execute("update material set state = 'ошибка'")
    con.commit()
    library.add_translation(con, first, ru, "ru.epub")
    assert worker.run_once() is False
    assert states(con, first) == {"de": "ошибка", "ru": "ожидает"}


def test_translation_makes_pairs(con, de, ru, worker):
    book_id = library.add_book(con, de, "Kafka.epub")
    library.add_translation(con, book_id, ru, "ru.epub")
    run(worker)
    assert states(con, book_id) == {"de": "готов", "ru": "готов"}
    view = library.chapter_view(con, book_id, 1)
    assert (view.title, view.n, view.total) == ("I", 1, 2)
    assert [[s["n"] for s in p.sentences] for p in view.paragraphs] == [[1], [2, 3]]
    assert [q["text"] for q in view.paragraphs[1].pairs] == ["«Что со мной случилось?» — подумал он.", "Это был не сон."]
    assert view.paragraphs[1].pairs[0]["state"] == "точная"


def test_missing_chapter(con, de, worker):
    book_id = library.add_book(con, de, "Kafka.epub")
    run(worker)
    with pytest.raises(library.NotFound):
        library.chapter_view(con, book_id, 9)


def test_s27_german_cannot_be_deleted_alone(con, de):
    book_id = library.add_book(con, de, "Kafka.epub")
    with pytest.raises(library.NotFound):
        library.delete_translation(con, book_id)
    assert states(con, book_id) == {"de": "ожидает"}


def test_s27_s36_delete_translation_keeps_text_and_place(con, de, ru, worker, data):
    book_id = library.add_book(con, de, "Kafka.epub")
    library.add_translation(con, book_id, ru, "ru.epub")
    run(worker)
    con.execute("insert into place(book_id, sentence_n, version, updated_at) values (?, 3, 1, 0)", (book_id,))
    con.commit()
    library.delete_translation(con, book_id)
    view = library.chapter_view(con, book_id, 1)
    assert [p.pairs for p in view.paragraphs] == [[], []]
    assert con.execute("select sentence_n from place").fetchone()[0] == 3
    assert con.execute("select count(*) from ru_sentence").fetchone()[0] == 0
    assert len(files(data)) == 1
    library.add_translation(con, book_id, ru, "ru.epub")  # тот же файл снова можно загрузить


def test_s6_delete_book_removes_files(con, de, ru, worker, data):
    book_id = library.add_book(con, de, "Kafka.epub")
    library.add_translation(con, book_id, ru, "ru.epub")
    run(worker)
    library.delete_book(con, book_id)
    assert library.shelf(con) == []
    assert files(data) == []


def test_second_tap_on_upload_reports_duplicate(con, tmp_path, monkeypatch):
    """Две загрузки одного файла идут одновременно: обе проверены до записи."""
    p = books.epub(tmp_path / "a.epub", books.DE)
    first = library.add_book(con, p, "a.epub")
    checks = iter([library._digest(p)])
    real = library._refuse_duplicate
    monkeypatch.setattr(library, "_refuse_duplicate", lambda c, src: next(checks, None) or real(c, src))
    with pytest.raises(library.Duplicate) as error:
        library.add_book(con, p, "a.epub")
    assert error.value.book_id == first
    assert con.execute("select count(*) from book").fetchone()[0] == 1


def test_pair_across_chapters_is_shown_in_both(con, de, ru, worker):
    book_id = library.add_book(con, de, "a.epub")
    library.add_translation(con, book_id, ru, "b.epub")
    run(worker)
    con.execute("delete from pair where de_from = 4")
    con.execute("update pair set de_to = 4, ru_to = 4 where de_from = 3")
    con.commit()
    first, second = library.chapter_view(con, book_id, 1), library.chapter_view(con, book_id, 2)
    assert first.paragraphs[-1].pairs[-1]["id"] == second.paragraphs[0].pairs[0]["id"]
