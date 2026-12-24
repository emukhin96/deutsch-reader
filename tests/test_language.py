import json
import subprocess

import pytest

from reader import language as lang
from reader import library
from reader.language import ClaudeModel, Context, Silent, find_lookup, look_up


@pytest.fixture
def ask(con, language, small_book):
    return lambda text="Traum", n=3: look_up(con, language, small_book, n, text)


def state(con, book, text="Traum", n=3):
    row = find_lookup(con, book, n, text)
    return row and row["state"]


def test_s171_s173_s174_word_gets_meaning(con, language, model, ask, small_book):
    assert ask()["state"] == "готовится"
    language.answer()
    row = ask()
    assert (row["state"], row["headword"], row["here"], row["meaning"], row["note"]) == ("готов", "der Traum", "сон", "мечта", "die Träume")
    model.error = Silent()
    lang.run_lookup(con, model, row["id"])  # запоздавший повтор ничего не меняет (S174, S176)
    assert state(con, small_book) == "готов" and len(model.asked) == 1


def test_model_sees_neighbours_and_pair_not_the_book(language, model, ask):
    ask()
    language.answer()
    text, context = model.asked[0]
    assert text == "Traum" and context.sentence == "Es war kein Traum." and context.russian == "Это был не сон."
    assert context.before.endswith("»Was ist mit mir geschehen?« dachte er.") and context.after.startswith("Seine vielen")


def test_s175_s176_s177_failure_and_repeat(con, language, model, ask, small_book):
    model.error = Silent("нет ответа")
    ask()
    language.answer()
    assert state(con, small_book) == "ошибка"
    model.error = None
    assert ask()["state"] == "готовится"
    language.answer()
    assert state(con, small_book) == "готов"


def test_s178_s179_one_request_for_one_word(language, model, ask):
    ask(), ask()
    language.answer()
    ask()
    language.answer()
    assert len(model.asked) == 1


def test_s180_s181_restart(con, language, model, ask, small_book):
    ask()
    language.answer()
    ask("Es")
    language.recover()
    assert state(con, small_book) == "готов" and state(con, small_book, "Es") is None


def test_s182_book_deleted(con, language, ask, small_book):
    ask()
    library.delete_book(con, small_book)
    language.answer()
    assert con.execute("select count(*) from lookup").fetchone()[0] == 0


def test_unknown_sentence(ask):
    with pytest.raises(library.NotFound):
        ask(n=99)


# ---------------------------------------------------------------- вызов программы claude

@pytest.fixture
def claude(monkeypatch):
    def reply(out="", code=0, error=None):
        def run(command, **kw):
            reply.command, reply.kw = command, kw
            if error:
                raise error
            return subprocess.CompletedProcess(command, code, out, "")
        monkeypatch.setattr(lang.subprocess, "run", run)
        monkeypatch.setattr(lang.shutil, "which", lambda *a, **k: "/bin/claude")
        return ClaudeModel()
    return reply


GOOD = {"headword": "der Traum", "here": "сон", "meaning": "мечта", "note": ""}


def test_program_runs_without_tools_and_gets_text_as_data(claude, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    model = claude(json.dumps(GOOD))
    assert model.translate("Traum", Context("Es war kein Traum.")).here == "сон"
    command = claude.command
    assert command[command.index("--tools") + 1] == "" and "Traum" not in " ".join(command)
    assert json.loads(claude.kw["input"])["sentence"] == "Es war kein Traum." and "CLAUDECODE" not in claude.kw["env"]


def test_fenced_answer_is_read(claude):
    assert claude(f"```json\n{json.dumps(GOOD)}\n```").translate("x", Context("x")).headword == "der Traum"


@pytest.mark.parametrize("kw", [{"out": "Не могу ответить"}, {"out": "{}"}, {"out": '{"headword": "x", "here": 5}'}, {"out": "{"},
                                {"code": 1}, {"error": subprocess.TimeoutExpired("claude", 1)}, {"error": OSError()}])
def test_bad_answers_are_silence(claude, kw):
    with pytest.raises(Silent):
        claude(**kw).translate("x", Context("x"))


def test_analysis_drops_broken_idioms(claude):
    model = claude(json.dumps({"literal": "б", "idioms": ["x", {"de": "", "meaning": "y"}, {"de": "a c", "meaning": "b"}], "word_order": None}))
    found = model.analyse(Context("x"))
    assert found.idioms == [{"de": "a c", "meaning": "b", "literal": ""}] and found.word_order == ""


def test_queue_survives_a_broken_job(language):
    language.submit(lambda con, model: 1 / 0)
    assert language.run_once() and not language.run_once()


def test_single_verb_is_not_an_idiom(claude):
    idioms = [{"de": de, "meaning": "м"} for de in ("stattfinden", "sich verengen", "im Griff haben")]
    found = claude(json.dumps({"literal": "б", "idioms": idioms})).analyse(Context("x")).idioms
    assert [i["de"] for i in found] == ["im Griff haben"]
