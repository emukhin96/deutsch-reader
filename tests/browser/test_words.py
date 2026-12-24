"""Слова, разбор и закладки глазами читателя."""
import re
import threading

import pytest

from reader import bookmarks, places
from reader.language import Silent

ALL = pytest.mark.parametrize("kind", ["phone", "kindle", "computer"])


def word(r, n, text):
    """Отмечает предложение и нажимает на слово в нём."""
    if not r.page.locator(f"#s{n}.sel").count():
        r.tap(n)
    press(r, n, text)


def press(r, n, text):
    x, y = r.page.evaluate("""([n, text]) => { const s = document.getElementById('s' + n).firstChild, i = s.data.indexOf(text), g = document.createRange();
      g.setStart(s, i); g.setEnd(s, i + text.length); const q = g.getClientRects()[0]; return [q.left + q.width / 2, q.top + q.height / 2] }""", [n, text])
    r.page.mouse.click(x, y)


def sheet(r):
    return r.page.locator("#sheet")


def note(r, text):
    r.page.locator("#note", has_text=text).wait_for()


def entries(con):
    return con.execute("select * from entry order by id").fetchall()


@pytest.fixture
def offline():
    """Сеть пропадает и возвращается, событие браузера об этом приходит."""
    def switch(r, value):
        r.page.context.set_offline(value)
        if not value:
            r.page.evaluate("Reader.check()")
    return switch


@ALL
def test_s171_s173_word_shows_meaning(open_reader, kind):
    r = open_reader(kind).open()
    word(r, 2, "Traum")
    sheet(r).get_by_text("сон", exact=True).wait_for()
    assert "der Traum" in sheet(r).inner_text() and "die Träume" in sheet(r).inner_text()
    mark, box = r.page.locator("#marks .word").bounding_box(), sheet(r).bounding_box()
    assert mark["y"] + mark["height"] <= box["y"] or mark["y"] >= box["y"] + box["height"], "панель закрыла слово"
    r.page.click("#sheet-close")
    assert r.page.locator("#marks i").count() == 0


@ALL
def test_s60_s67_word_is_saved(open_reader, con, kind):
    r = open_reader(kind).open()
    word(r, 2, "Traum")
    sheet(r).get_by_text("сон", exact=True).wait_for()
    sheet(r).get_by_role("button", name="Сохранить").click()
    note(r, "Сохранено в словарик")
    row, = entries(con)
    assert (row["met"], row["de"], row["state"]) == ("Traum", "der Traum", "сохранена")
    r.page.click("#sheet-close")
    word(r, 2, "Traum")  # S63: читатель узнаёт, что запись уже есть
    sheet(r).get_by_role("link", name="Открыть в словарике").click()
    r.page.wait_for_url(re.compile(r"/words/\d+$"))


def test_s60_saved_before_answer(open_reader, con, model):
    gate = threading.Event()
    model.before_answer = lambda: gate.wait(8)
    r = open_reader().open()
    word(r, 2, "Traum")
    sheet(r).get_by_role("button", name="Сохранить").click()
    sheet(r).get_by_role("link", name="Открыть в словарике").wait_for()
    assert "Ищем перевод" in sheet(r).inner_text() and entries(con)[0]["state"] == "без перевода"
    gate.set()
    sheet(r).get_by_text("сон", exact=True).wait_for()
    assert entries(con)[0]["state"] == "сохранена"


def collect(r, n, first, *more):
    word(r, n, first)
    sheet(r).get_by_role("button", name="Выбрать фразу").click()
    for text in more:
        press(r, n, text)


def chosen(r):
    """Слова, которые попадут в перевод: их показывает заливка."""
    return r.page.evaluate("""() => { const s = document.querySelector('.de .sel').parentNode, bars = [...document.querySelectorAll('#marks .word')].map(b => b.getBoundingClientRect()), out = [];
      for (const el of s.querySelectorAll('.sel')) for (const m of el.firstChild.data.matchAll(/[\\wäöüßÄÖÜ]+/g)) {
        const g = document.createRange(); g.setStart(el.firstChild, m.index); g.setEnd(el.firstChild, m.index + m[0].length); const q = g.getClientRects()[0], x = (q.left + q.right) / 2, y = (q.top + q.bottom) / 2;
        if (bars.some(b => x > b.left && x < b.right && y > b.top && y < b.bottom)) out.push(m[0]); }
      return out.join(' ') }""")


def translate(r):
    r.page.locator("#passage").get_by_role("button", name="Перевести").click()
    sheet(r).get_by_role("button", name="Сохранить").wait_for()


@ALL
def test_s60_s183_s184_s187_s191_s193_phrase_of_many_words(open_reader, con, kind):
    r = open_reader(kind).open()
    collect(r, 3, "Als", "Gregor", "Samsa", "eines", "Morgens")
    assert chosen(r) == "Als Gregor Samsa eines Morgens" and not r.visible("#sheet")
    translate(r)
    assert not r.visible("#passage")
    sheet(r).get_by_role("button", name="Сохранить").click()
    note(r, "Сохранено в словарик")
    assert (entries(con)[0]["met"], entries(con)[0]["kind"]) == ("Als Gregor Samsa eines Morgens", "фраза")


def test_s184_phrase_grows_both_ways_without_requests(open_reader, model, con):
    r = open_reader().open()
    collect(r, 3, "Samsa", "Morgens", "Als")
    assert chosen(r) == "Als Gregor Samsa eines Morgens"
    assert con.execute("select count(*) from lookup").fetchone()[0] == 1, "перевод запрошен до кнопки"


def test_s185_words_are_taken_back(open_reader):
    r = open_reader().open()
    collect(r, 3, "Als", "Morgens")
    for text, left in (("Morgens", "Als Gregor Samsa eines"), ("Als", "Gregor Samsa eines"), ("Samsa", "Gregor Samsa"), ("Gregor", "Samsa"), ("Samsa", "Samsa")):
        r.page.wait_for_timeout(550)
        press(r, 3, text)
        assert chosen(r) == left


def test_s185_double_tap_keeps_the_word(open_reader):
    r = open_reader().open()
    collect(r, 3, "Als", "Gregor", "Gregor")
    assert chosen(r) == "Als Gregor"


@ALL
def test_s186_tap_outside_keeps_the_phrase(open_reader, kind):
    r = open_reader(kind).open()
    collect(r, 3, "Als", "Gregor", "Samsa")
    r.page.locator("#s2").click()
    note(r, "внутри одного предложения")
    assert chosen(r) == "Als Gregor Samsa" and r.visible("#passage")
    box = r.page.locator("#frame").bounding_box()
    r.page.mouse.click(box["x"] + 3, box["y"] + box["height"] - 3)  # пустое место у края, на Kindle оно листает
    assert chosen(r) == "Als Gregor Samsa" and r.page.evaluate("Reader.page()") == 0


@ALL
def test_s188_s189_s192_translated_phrase_can_change(open_reader, kind):
    r = open_reader(kind).open()
    collect(r, 3, "Als", "Gregor")
    translate(r)
    press(r, 3, "Samsa")
    assert chosen(r) == "Als Gregor Samsa" and not r.visible("#sheet")
    translate(r)
    press(r, 3, "Als")
    assert chosen(r) == "Gregor Samsa" and not r.visible("#sheet")
    translate(r)
    sheet(r).get_by_role("button", name="Изменить фразу").click()
    assert chosen(r) == "Gregor Samsa" and r.visible("#passage")


def test_s190_s194_phrase_is_left(open_reader):
    r = open_reader().open()
    collect(r, 3, "Als", "Gregor")
    r.page.click("#passage-close")
    assert r.page.locator("#marks i").count() == 0 and not r.visible("#passage")
    collect(r, 3, "Als", "Gregor")
    translate(r)
    r.page.locator("#s2").click()
    assert r.page.locator("#s2.sel").count() == 1 and r.page.locator("#marks .word").count() == 0
    collect(r, 3, "Als", "Gregor")
    r.page.click("#next")
    assert r.page.locator("#marks i").count() == 0 and not r.visible("#passage")


def test_s195_s196_phrase_survives_new_layout(open_reader):
    r = open_reader().open()
    collect(r, 3, "Als", "Gregor", "Samsa")
    r.page.set_viewport_size({"width": 430, "height": 800})
    r.page.wait_for_timeout(300)
    assert chosen(r) == "Als Gregor Samsa" and r.visible("#passage")
    press(r, 3, "eines")
    translate(r)
    r.page.set_viewport_size({"width": 390, "height": 844})
    r.page.wait_for_timeout(300)
    assert chosen(r) == "Als Gregor Samsa eines" and r.visible("#sheet")


def test_s69_s175_s177_model_is_silent(open_reader, con, model):
    model.error = Silent()
    r = open_reader().open()
    word(r, 2, "Traum")
    sheet(r).get_by_text("Языковая модель не ответила.").wait_for()
    sheet(r).get_by_role("button", name="Сохранить").click()
    sheet(r).get_by_role("link", name="Открыть в словарике").wait_for()
    assert entries(con)[0]["state"] == "без перевода"
    model.error = None
    r.page.click("#sheet-close")
    word(r, 2, "Traum")
    sheet(r).get_by_text("сон", exact=True).wait_for()


@ALL
def test_s61_sentence(open_reader, con, kind):
    r = open_reader(kind).open()
    for words in ("Предложение и перевод в словарике", "Предложение уже в словарике"):
        r.tap(1)
        r.page.click("#pair-more")
        r.page.click("#pair-save")
        note(r, words)
    row, = entries(con)
    assert row["de"] == "»Was ist mit mir geschehen?« dachte er." and row["ru"] == "«Что со мной случилось?» — подумал он."


def test_s62_s65_s172_word_without_network(open_reader, con, offline):
    r = open_reader().open()
    offline(r, True)
    word(r, 2, "Traum")
    sheet(r).get_by_text("Нет связи с Mac mini.").wait_for()
    sheet(r).get_by_role("button", name="Сохранить").click()
    sheet(r).get_by_text("Сохранено на этом устройстве").wait_for()
    assert entries(con) == []
    r.page.click("#sheet-close")
    offline(r, False)
    r.page.wait_for_function("() => Outbox.list('entry').length === 0")
    r.page.wait_for_timeout(300)
    row, = entries(con)
    assert (row["met"], row["state"], row["example"]) == ("Traum", "сохранена", "Es war kein Traum.")


def test_s71_s77_waiting_entry_is_edited_and_deleted(open_reader, con, offline):
    r = open_reader().open()
    offline(r, True)
    for text in ("Traum", "kein"):
        word(r, 2, text)
        sheet(r).get_by_text("Нет связи с Mac mini.").wait_for()
        sheet(r).get_by_role("button", name="Сохранить").click()
        sheet(r).get_by_text("Сохранено на этом устройстве").wait_for()
    sheet(r).get_by_role("button", name="Удалить").click()
    word(r, 2, "Traum")
    sheet(r).get_by_label("Свой перевод").fill("сновидение")
    sheet(r).get_by_role("button", name="Сохранить перевод").click()
    offline(r, False)
    r.page.wait_for_function("() => Outbox.list('entry').length === 0")
    row, = entries(con)
    assert (row["met"], row["ru"], row["state"]) == ("Traum", "сновидение", "сохранена")


def test_waiting_entry_leaves_from_any_page(open_reader, con, offline):
    r = open_reader().open()
    r.page.evaluate("b => Outbox.add('entry', { book: b, sentence: 2, text: 'Traum' })", r.book)
    r.page.goto(r.url + "/")
    r.page.wait_for_function("() => Outbox.list('entry').length === 0")
    assert len(entries(con)) == 1


# ---------------------------------------------------------------- разбор

@ALL
def test_s100_s102_s78_analysis(open_reader, con, model, kind):
    gate = threading.Event()
    model.before_answer = lambda: gate.wait(8)
    r = open_reader(kind).open()
    r.tap(2)
    r.page.click("#pair-analysis")
    sheet(r).get_by_text("Готовим разбор.").wait_for()
    r.page.click("#sheet-close")
    r.next()  # пока разбор готовится, книга листается
    r.prev()
    gate.set()
    r.tap(2)
    r.page.click("#pair-analysis")
    sheet(r).get_by_text("Буквально", exact=True).wait_for()
    for words in ("Это было никакой сон.", "kein Traum sein", "Порядок слов", "Отличие перевода"):
        assert words in sheet(r).inner_text()
    sheet(r).get_by_role("button", name="Сохранить выражение").click()
    note(r, "Выражение в словарике")
    assert (entries(con)[0]["de"], entries(con)[0]["ru"]) == ("kein Traum sein", "быть явью")
    r.page.wait_for_function("() => document.getElementById('sheet').scrollWidth <= document.getElementById('sheet').clientWidth")


def test_s104_s107_repeat(open_reader, model):
    model.error = Silent()
    r = open_reader().open()
    r.tap(2)
    r.page.click("#pair-analysis")
    sheet(r).get_by_text("Языковая модель не ответила.").wait_for()
    model.error = None
    sheet(r).get_by_role("button", name="Повторить разбор").click()
    sheet(r).get_by_text("Буквально", exact=True).wait_for()
    sheet(r).get_by_role("button", name="Сделать разбор заново").click()
    sheet(r).get_by_text("Готовим разбор.").wait_for()
    sheet(r).get_by_text("Буквально", exact=True).wait_for()


def test_s101_no_network(open_reader, offline):
    r = open_reader().open()
    r.tap(2)
    offline(r, True)
    r.page.click("#pair-analysis")
    sheet(r).get_by_text("Разбор откроется, когда она вернётся.").wait_for()


# ---------------------------------------------------------------- закладки

@ALL
def test_s130_s135_s138_passage(open_reader, con, book, saved, kind):
    r = open_reader(kind).open()
    r.tap(1)
    r.page.click("#pair-more")
    r.page.click("#mark-passage")
    r.tap(3)
    assert r.page.locator(".par .de .sel").count() == 3
    r.page.click("#passage-main")
    note(r, "Отрывок в закладках")
    mark, = bookmarks.listing(con, book)
    assert (mark["de_from"], mark["de_to"]) == (1, 3)

    base = places.open_place(con, book)
    places.save_place(con, book, 33, base.version, 1)
    r.page.goto(f"{r.url}/books/{book}/bookmarks")
    r.page.locator(".mark > a").click()
    r.page.wait_for_url(re.compile("bookmark="))
    r.page.wait_for_function("() => window.Reader && Reader.ready")
    assert r.page.locator(".par .de .sel").count() == 3 and saved() == 33
    r.page.click("#passage-second")
    note(r, "Закладка освоена")
    assert bookmarks.get(con, mark["id"])["state"] == "освоена" and saved() == 33


def test_s135_to_place(open_reader, con, book):
    r = open_reader().open()
    mark, _ = bookmarks.save(con, book, 1, 1)
    places.save_place(con, book, 33, places.open_place(con, book).version, 1)
    r.open(f"/books/{book}/chapters/1?bookmark={mark['id']}")
    r.page.click("#passage-main")
    r.page.wait_for_url(re.compile("/chapters/2$"))


def test_s136_learned_bookmark_opens(open_reader, con, book):
    mark, _ = bookmarks.save(con, book, 5, 6)
    bookmarks.move(con, mark["id"], bookmarks.LEARNED)
    r = open_reader().open(f"/books/{book}/chapters/1?bookmark={mark['id']}")
    assert r.page.locator("#s5.sel").count() == 1
    r.page.get_by_role("button", name="Повторить снова").click()
    note(r, "снова ждёт повторения")


def test_passage_over_pages(open_reader, con, book):
    r = open_reader().open()
    r.tap(8)
    r.page.click("#pair-more")
    r.page.click("#mark-passage")
    r.prev()
    r.tap(2)
    r.page.click("#passage-main")
    note(r, "Отрывок в закладках")
    assert [(m["de_from"], m["de_to"]) for m in bookmarks.listing(con, book)] == [(2, 8)]


def test_s131_s133_s137_s142_bookmark_without_network(open_reader, con, book, offline):
    r = open_reader().open()
    offline(r, True)
    for n in (1, 2):
        r.tap(n)
        r.page.click("#pair-more")
        r.page.click("#mark-save")
        note(r, "Закладка сохранена на этом устройстве")
    r.page.click("[aria-label=Оглавление]")
    sheet(r).get_by_text("Закладки ждут отправки").wait_for()
    sheet(r).get_by_role("button", name="Удалить").first.click()
    r.page.click("[aria-label=Оглавление]")
    sheet(r).get_by_role("button", name="Открыть").click()
    assert r.page.locator("#s2.sel").count() == 1
    offline(r, False)
    r.page.wait_for_function("() => Outbox.list('bookmark').length === 0")
    assert [m["de_from"] for m in bookmarks.listing(con, book)] == [2]


def test_marks_survive_new_layout(open_reader, con, book):
    r = open_reader().open()
    word(r, 2, "Traum")
    sheet(r).get_by_text("сон", exact=True).wait_for()
    r.page.set_viewport_size({"width": 430, "height": 800})
    r.page.wait_for_function("() => document.querySelectorAll('#marks .word').length === 1")
    assert "der Traum" in sheet(r).inner_text() and r.visible("#sheet")
    mark, _ = bookmarks.save(con, book, 1, 3)
    r.open(f"/books/{book}/chapters/1?bookmark={mark['id']}")
    r.page.set_viewport_size({"width": 390, "height": 844})
    r.page.wait_for_timeout(200)
    assert r.page.locator(".par .de .sel").count() == 3 and r.visible("#passage")


def test_kindle_edge_turns_except_on_marked_words(open_reader):
    r = open_reader("kindle").open()
    r.tap(1)
    r.page.mouse.click(600, 400)
    assert r.page.evaluate("Reader.page()") == 1


def test_kindle_first_word_of_a_line_opens(open_reader):
    r = open_reader("kindle").open()
    word(r, 3, "Als")
    sheet(r).get_by_role("button", name="Сохранить").wait_for()
    assert r.page.evaluate("Reader.page()") == 0


def test_passage_end_can_be_moved(open_reader):
    r = open_reader().open()
    r.tap(1)
    r.page.click("#pair-more")
    r.page.click("#mark-passage")
    for n, size in ((2, 2), (3, 3), (2, 2)):
        r.page.locator(f"#s{n}").click()
        assert r.page.locator(".par .de .sel").count() == size and r.visible("#passage")
