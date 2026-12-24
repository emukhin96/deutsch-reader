import csv
import threading
import time

import pytest

from reader import analysis, db, library, words
from reader.language import HOUR, Silent


@pytest.fixture
def save(con, language, small_book):
    def go(text="Traum", n=3, book=small_book, **kw):
        return words.save(con, language, book, n, text, **kw)
    return go


@pytest.fixture
def films(con, tmp_path):
    path = tmp_path / "films.tsv"
    con.execute("insert into setting values ('films', ?)", (str(path),))
    con.commit()
    return path


def entries(con):
    return con.execute("select * from entry order by id").fetchall()


def test_s60_s67_s68_word_waits_then_gets_translation(con, language, model, save):
    row, created = save()
    assert created and (row["state"], row["kind"], row["example"], row["source"]) == (
        "без перевода", "слово", "Es war kein Traum.", "Die Verwandlung, глава 1")
    language.answer()
    row = words.get(con, row["id"])
    assert (row["state"], row["de"], row["ru"], row["met"]) == ("сохранена", "der Traum", "сон; мечта", "Traum")
    words.run_entry(con, model, row["id"])  # S68: перевод уже есть
    assert len(model.asked) == 1


def test_s60_seen_translation_is_taken_at_once(con, language, model, small_book, save):
    from reader.language import look_up
    look_up(con, language, small_book, 3, "Traum")
    language.answer()
    assert save()[0]["ru"] == "сон; мечта" and len(model.asked) == 1


def test_s60_phrase(save):
    assert save("kein Traum")[0]["kind"] == "фраза"


def test_s61_sentence_takes_pair(save, model, language):
    row, _ = save("x", n=3, whole=True)
    assert (row["state"], row["kind"], row["de"], row["ru"]) == ("сохранена", "предложение", "Es war kein Traum.", "Это был не сон.")
    assert not language.run_once()


def test_s61_missing_sentence_takes_analysis(con, language, small_book, save):
    analysis.request(con, language, small_book, 2)
    language.answer()
    assert save("x", n=2, whole=True)[0]["ru"] == "Это было никакой сон."


def test_s170_sentence_without_pair_and_analysis(con, language, save):
    row, _ = save("x", n=2, whole=True)
    assert row["state"] == "без перевода"
    language.answer()
    row = words.get(con, row["id"])
    assert row["state"] == "сохранена" and row["de"].startswith("»Was ist")  # начальная форма не заменяет предложение


def test_s61_whole_pair_of_two_sentences(con, small_book, save):
    con.execute("update pair set de_to = 3, ru_from = 2, ru_to = 3 where de_from = 2")
    con.execute("delete from pair where de_from = 3")
    con.commit()
    row, _ = save("x", n=3, whole=True)
    assert row["de"].endswith("dachte er. Es war kein Traum.") and row["sentence_n"] == 2
    assert not save("x", n=2, whole=True)[1]


def test_s63_same_word_twice(con, save):
    first, _ = save()
    again, created = save()
    assert not created and again["id"] == first["id"] and len(entries(con)) == 1
    assert save("Traum", n=4)[1]  # из другого предложения это новая запись


def test_s65_s66_late_sending_keeps_own_translation(con, save):
    """Ответ сервера потерялся, а читатель за это время дописал перевод."""
    save()
    row, created = save(ru="сновидение")
    assert not created and (row["state"], row["ru"]) == ("сохранена", "сновидение")
    assert save(ru="другое")[0]["ru"] == "сновидение"


def test_s74_sent_after_book_was_deleted(con, language, small_book, save):
    library.delete_book(con, small_book)
    row, created = save(example="Es war kein Traum.", source="Die Verwandlung, глава 1")
    assert created and row["book_id"] is None and row["example"] == "Es war kein Traum."
    assert not save(example="Es war kein Traum.")[1]
    language.answer()
    assert words.get(con, row["id"])["state"] == "сохранена"


def test_s69_s70_silence_is_repeated_every_hour(con, language, model, save):
    model.error = Silent()
    row, _ = save()
    language.answer()
    now = time.time()
    language.tick(now + HOUR - 60)
    assert not language.run_once()
    language.tick(now + HOUR + 60)
    language.answer()
    assert words.get(con, row["id"])["state"] == "без перевода" and len(model.asked) == 2
    model.error = None
    language.tick(now + 2 * HOUR + 120)
    language.answer()
    assert words.get(con, row["id"])["state"] == "сохранена"
    language.tick(now + 9 * HOUR)
    assert not language.run_once()


def test_restart_repeats_waiting_entries(con, language, save):
    row, _ = save()
    language.jobs.queue.clear()
    language.recover()
    language.tick(time.time())
    language.answer()
    assert words.get(con, row["id"])["state"] == "сохранена"


def test_s72_own_translation_replaces_request(con, language, save):
    row, _ = save()
    words.edit(con, row["id"], "der Traum", "сновидение", "")
    language.answer()
    row = words.get(con, row["id"])
    assert (row["state"], row["ru"]) == ("сохранена", "сновидение")


def test_s73_edit(con, language, save):
    row, _ = save()
    language.answer()
    words.edit(con, row["id"], " das  Bild ", "картина", "Пример")
    row = words.get(con, row["id"])
    assert (row["de"], row["ru"], row["example"], row["state"]) == ("das Bild", "картина", "Пример", "сохранена")
    for de, ru in (("", "x"), ("x", " "), ("x" * 3000, "x")):
        with pytest.raises(words.BadEntry):
            words.edit(con, row["id"], de, ru, "")


@pytest.mark.parametrize("answered, state", [pytest.param(False, "без перевода", id="s75"), pytest.param(True, "сохранена", id="s76")])
def test_book_deleted_entry_stays(con, language, small_book, save, answered, state):
    row, _ = save()
    if answered:
        language.answer()
    library.delete_book(con, small_book)
    row = words.get(con, row["id"])
    assert (row["state"], row["book_id"], row["example"]) == (state, None, "Es war kein Traum.")
    language.tick(time.time() + 2 * HOUR)
    language.answer()
    assert words.get(con, row["id"])["state"] == "сохранена"


def test_s78_idiom_from_analysis(save, language):
    row, _ = save("kein Traum sein", ru="быть явью", note="Буквально: никаким сном быть")
    assert (row["state"], row["ru"], row["note"]) == ("сохранена", "быть явью", "Буквально: никаким сном быть")
    assert not language.run_once()


LINE = "Wir verlieren an Höhe.\tМы теряем высоту.\tWe are losing altitude.\tMayday 12:31\n"


def test_s64_film_phrases(con, films):
    films.write_text(LINE, encoding="utf-8")
    assert words.read_films(con) is None
    words.read_films(con)
    row, = entries(con)
    assert (row["state"], row["origin"], row["de"], row["ru"], row["source"]) == (
        "сохранена", "film", "Wir verlieren an Höhe.", "Мы теряем высоту.", "Mayday 12:31")
    assert films.read_text(encoding="utf-8") == LINE


def test_s64_unfinished_line_waits(con, films):
    films.write_text(LINE + "Bitte ansch", encoding="utf-8")
    words.read_films(con)
    assert len(entries(con)) == 1
    films.write_text(LINE + "Bitte anschnallen!\tПристегнитесь!\t\tMayday 13:00\r\n\n", encoding="utf-8")
    words.read_films(con)
    assert [r["de"] for r in entries(con)] == ["Wir verlieren an Höhe.", "Bitte anschnallen!"]


def test_s169_film_phrase_without_russian(con, language, films):
    films.write_text("Alles klar.\t\tAll clear.\tMayday 1:00\n", encoding="utf-8")
    language.tick(time.time())
    assert entries(con)[0]["state"] == "без перевода"
    language.answer()
    row = entries(con)[0]
    assert (row["state"], row["de"]) == ("сохранена", "Alles klar.")


def test_s77_deleted_film_phrase_does_not_return(con, films):
    films.write_text(LINE, encoding="utf-8")
    words.read_films(con)
    words.delete(con, entries(con)[0]["id"])
    words.read_films(con)
    assert entries(con) == []


def test_unreadable_film_file_is_explained(con, films):
    assert "нет на месте" in words.read_films(con)
    films.mkdir()
    assert "не разрешает" in words.read_films(con)


def test_s167_s168_anki(con, language, films, save):
    films.write_text('Sagte "ja" & <b>\tСказал\t\tFilm 1:00\n', encoding="utf-8")
    words.read_films(con)
    save()
    save("Es", n=3)
    language.jobs.queue.clear()  # у двух записей из книги перевода ещё нет
    text = words.anki(con)
    assert text.startswith("#separator:tab\n#html:true\n#guid column:1\n")
    row, = csv.reader(text.splitlines()[4:], delimiter="\t")
    assert row[0].startswith("deutsch-reader-") and row[1] == "Sagte &quot;ja&quot; &amp; &lt;b&gt;" and row[3] == "Фильмы"
    assert words.anki(con) == text


def test_listing_by_pages_and_origin(con, films, save):
    films.write_text("".join(f"Satz {i}.\tФраза {i}.\t\tFilm {i}:00\n" for i in range(60)), encoding="utf-8")
    words.read_films(con)
    save()
    first, more = words.listing(con, None, 1)
    assert len(first) == 50 and more and first[0]["met"] == "Traum"
    assert len(words.listing(con, None, 2)[0]) == 11
    assert [r["met"] for r in words.listing(con, "book", 1)[0]] == ["Traum"]


@pytest.mark.parametrize("text", ["", " \n", "x" * 3000])
def test_bad_entry(save, text):
    with pytest.raises(words.BadEntry):
        save(text)


def test_old_database_gets_new_tables(tmp_path):
    con = db.connect(tmp_path / "old.db")
    for name in ("entry", "bookmark", "lookup", "analysis"):
        con.execute(f"drop table {name}")
    con.close()
    con = db.connect(tmp_path / "old.db")
    assert con.execute("select count(*) from entry").fetchone()[0] == 0
    con.close()


def test_hanging_film_file_does_not_hold_the_page(con, films, monkeypatch):
    free, started = threading.Event(), []
    monkeypatch.setattr(words.Path, "read_bytes", lambda _: started.append(1) or free.wait(10) and LINE.encode())
    monkeypatch.setattr(words._bytes, "__defaults__", (0.05,))
    assert "долго не открывает" in words.read_films(con)
    assert "долго не открывает" in words.read_films(con) and started == [1]
    free.set()
    words._reading[0].join()
    monkeypatch.undo()
    films.write_text(LINE, encoding="utf-8")
    assert words.read_films(con) is None and words.listing(con, "film", 1)[0]
