import pytest

from reader import db, library
from reader.worker import Worker
from tests import books
from tests.fakes import FakeEngine


def add(con, tmp_path, name, text="Es war kein Traum."):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return library.add_book(con, p, name)


def material(con, book_id, kind="de"):
    return con.execute("select * from material where book_id = ? and kind = ?", (book_id, kind)).fetchone()


def test_s10_queue_order(con, tmp_path):
    a, b = add(con, tmp_path, "a.txt", "Eins."), add(con, tmp_path, "b.txt", "Zwei.")
    worker = Worker(db.connect, FakeEngine())
    assert worker.run_once()
    assert [material(con, x)["state"] for x in (a, b)] == ["готов", "ожидает"]


def with_translation(con, tmp_path, engine):
    book_id = add(con, tmp_path, "a.txt")
    ru = tmp_path / "ru.txt"
    ru.write_text("Это был не сон.", encoding="utf-8")
    library.add_translation(con, book_id, ru, "ru.txt")
    worker = Worker(db.connect, engine)
    worker.run_once()
    worker.run_once()
    return book_id, worker


def test_s19_failure_keeps_reason_and_book_stays_open(con, tmp_path):
    book_id, _ = with_translation(con, tmp_path, FakeEngine(error=RuntimeError("память")))
    row = material(con, book_id, "ru")
    assert row["state"] == "ошибка"
    assert row["error"] == "Подготовка остановилась. Повторите её, а при новой ошибке посмотрите журнал на Mac mini."
    assert library.shelf(con)[0]["state"] == "доступна"
    assert con.execute("select count(*) from ru_sentence").fetchone()[0] == 0


def test_s19_missing_program_is_named(con, tmp_path):
    book_id, _ = with_translation(con, tmp_path, FakeEngine(error=ModuleNotFoundError("bertalign")))
    assert "uv sync --extra align" in material(con, book_id, "ru")["error"]


def test_s21_retry_goes_to_end(con, tmp_path):
    book_id, worker = with_translation(con, tmp_path, FakeEngine(error=RuntimeError("x")))
    other = add(con, tmp_path, "b.txt", "Zwei.")
    library.retry(con, material(con, book_id, "ru")["id"])
    row = material(con, book_id, "ru")
    assert (row["state"], row["error"]) == ("ожидает", None)
    worker.run_once()
    assert material(con, other)["state"] == "готов"
    assert material(con, book_id, "ru")["state"] == "ожидает"


@pytest.mark.parametrize("state", [pytest.param("ожидает"), pytest.param("готовится"), pytest.param("готов")])
def test_s22_retry_only_after_error(con, tmp_path, state):
    book_id = add(con, tmp_path, "a.txt")
    con.execute("update material set state = ?", (state,))
    con.commit()
    with pytest.raises(library.Impossible):
        library.retry(con, material(con, book_id)["id"])
    assert material(con, book_id)["state"] == state


@pytest.mark.parametrize("state", ["готовится", "готов", "ошибка"])
def test_s16_s18_s20_worker_takes_only_waiting(con, tmp_path, state):
    book_id = add(con, tmp_path, "a.txt")
    con.execute("update material set state = ?", (state,))
    con.commit()
    assert Worker(db.connect, FakeEngine()).run_once() is False
    assert material(con, book_id)["state"] == state


@pytest.mark.parametrize("before, after", [
    pytest.param("готовится", "ожидает", id="s23"), pytest.param("ожидает", "ожидает", id="s24"),
    pytest.param("готов", "готов", id="s25"), pytest.param("ошибка", "ошибка", id="s26")])
def test_restart(con, tmp_path, before, after):
    book_id = add(con, tmp_path, "a.txt")
    con.execute("update material set state = ?", (before,))
    con.commit()
    Worker(db.connect, FakeEngine()).recover()
    assert material(con, book_id)["state"] == after


def test_book_deleted_while_preparing(con, tmp_path):
    class Deleting(FakeEngine):
        def beads(self, de, ru):
            other = db.connect()
            library.delete_book(other, book_id)
            other.close()
            return super().beads(de, ru)

    book_id = add(con, tmp_path, "a.txt")
    ru = tmp_path / "ru.txt"
    ru.write_text("Это был не сон.", encoding="utf-8")
    library.add_translation(con, book_id, ru, "ru.txt")
    worker = Worker(db.connect, Deleting())
    worker.run_once()
    worker.run_once()
    assert con.execute("select count(*) from ru_sentence").fetchone()[0] == 0
    assert worker.run_once() is False
