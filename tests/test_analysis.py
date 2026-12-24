import json

import pytest

from reader import align, analysis, library, words
from reader.language import Silent


@pytest.fixture
def ask(con, language, small_book):
    return lambda n=3, again=False: analysis.request(con, language, small_book, n, again)


def pair(con, n):
    return con.execute("select * from pair where de_from = ?", (n,)).fetchone()


def test_s100_s102_s103_ready(con, language, model, ask, small_book):
    first = ask()
    assert first["state"] == "готовится"
    language.answer()
    row = ask()
    assert row["state"] == "готов" and row["literal"] and row["word_order"] and row["differences"]
    assert json.loads(row["idioms"])[0]["meaning"] == "быть явью"
    model.error = Silent()
    analysis.run(con, model, small_book, 3, first["attempt"])  # S103, S105: запроса уже нет
    assert ask()["state"] == "готов"


def test_s104_s105_s110_failure(language, model, ask):
    model.error = Silent()
    ask()
    language.answer()
    assert ask()["state"] == "ошибка"
    assert not language.run_once()  # открытие не повторяет запрос само


def test_s106_s109_second_request_is_not_sent(language, model, ask):
    ask()
    assert ask()["state"] == "готовится" and ask(again=True)["state"] == "готовится"
    language.answer()
    assert len(model.asked) == 1


def test_s107_again(language, model, ask):
    ask()
    language.answer()
    assert ask(again=True)["state"] == "готовится"
    language.answer()
    assert ask()["state"] == "готов" and len(model.asked) == 2


def test_s108_opens_from_memory(language, model, ask):
    ask()
    language.answer()
    ask()
    assert not language.run_once() and len(model.asked) == 1


def test_s111_s112_restart(language, ask):
    ask()
    language.answer()
    ask(2)
    language.recover()
    assert ask()["state"] == "готов" and ask(2)["state"] == "ошибка"


def test_s113_pair_changed(con, language, small_book, ask):
    for n in (1, 2, 3):
        ask(n)
    language.answer()
    align.move_boundary(con, pair(con, 3)["id"], 2, 3)
    assert analysis.get(con, small_book, 3) is None and analysis.get(con, small_book, 1)["state"] == "готов"


def test_s113_pairs_joined(con, language, small_book, ask):
    for n in (2, 3):
        ask(n)
    language.answer()
    align.merge(con, pair(con, 2)["id"], pair(con, 3)["id"])
    assert analysis.get(con, small_book, 2) is None and analysis.get(con, small_book, 3) is None


def test_s113_translation_deleted(con, language, small_book, ask):
    ask()
    language.answer()
    library.delete_translation(con, small_book)
    assert analysis.get(con, small_book, 3) is None
    ask()
    language.answer()
    assert ask()["state"] == "готов"


def test_s113_pair_changed_while_model_answers(con, language, model, small_book, ask):
    ask()
    model.before_answer = lambda: align.move_boundary(con, pair(con, 3)["id"], 2, 3)
    language.answer()
    assert analysis.get(con, small_book, 3) is None


def test_confirmed_pair_keeps_analysis(con, language, small_book, ask):
    ask(2)
    language.answer()
    align.confirm(con, pair(con, 2)["id"])
    assert analysis.get(con, small_book, 2)["state"] == "готов"


def test_s114_book_deleted(con, language, small_book, ask):
    ask()
    language.answer()
    words.save(con, language, small_book, 3, "kein Traum sein", ru="быть явью")
    library.delete_book(con, small_book)
    assert con.execute("select count(*) from analysis").fetchone()[0] == 0
    assert con.execute("select ru from entry").fetchone()[0] == "быть явью"
