import re

import pytest

from reader import bookmarks, places
from tests.browser.conftest import SPLIT_PAIRS

ALL = pytest.mark.parametrize("kind", ["phone", "kindle", "computer"])


def put_place(con, book, n):
    base = places.open_place(con, book).version
    places.save_place(con, book, n, base, con.execute("select max(id) from device").fetchone()[0])


@ALL
def test_s5_opens_at_place(open_reader, con, book, kind):
    r = open_reader(kind)
    put_place(con, book, 33)
    r.open()
    assert r.page.url.endswith("/chapters/2")
    box = r.page.locator("#s33").evaluate("e => e.getClientRects()[0].top")
    frame = r.page.locator("#frame").bounding_box()
    assert frame["y"] <= box < frame["y"] + frame["height"]
    assert not r.visible("#return")


@ALL
def test_pages_show_every_line_once(open_reader, kind):
    """Строки не режутся краем страницы, не пропадают и не повторяются."""
    r = open_reader(kind).open()
    report = r.page.evaluate("""() => {
      const lines = p => { const f = document.getElementById('clip').getBoundingClientRect(), out = [];
        document.querySelectorAll('.par span, #text h2').forEach((e, i) => { [...e.getClientRects()].filter(q => q.width).forEach((q, j) => {
          const c = (q.top + q.bottom) / 2; if (c > f.top && c < f.bottom) out.push([i + ':' + j, q.top + q.height * .18 >= f.top - 1 && q.bottom - q.height * .18 <= f.bottom + 1]) }) });
        return out };
      const seen = {}, cut = []; let total = 0;
      document.querySelectorAll('.par span, #text h2').forEach(e => total += [...e.getClientRects()].filter(q => q.width).length);
      for (let i = 0; i < Reader.pages(); i++) { Reader.turnTo(i); lines(i).forEach(([k, whole]) => { seen[k] = (seen[k] || 0) + 1; if (!whole) cut.push(k) }) }
      return { total, seen: Object.keys(seen).length, twice: Object.values(seen).filter(n => n > 1).length, cut: cut.length, pages: Reader.pages() }
    }""")
    assert report["pages"] > 1
    assert (report["seen"], report["twice"], report["cut"]) == (report["total"], 0, 0), report


@ALL
def test_s30_tap_marks_both_texts(open_reader, kind):
    r = open_reader(kind).open()
    r.tap(1)
    marked = r.page.locator(".sel").all_inner_texts()
    assert marked == ["»Was ist mit mir geschehen?« dachte er.", "«Что со мной случилось?» — подумал он."]
    r.page.locator('[data-from="4"]').click()
    assert r.page.locator(".sel").first.get_attribute("data-s") == "4"


def test_s31_doubtful_pair_looks_like_others(open_reader):
    r = open_reader().open()
    assert "?" not in r.page.locator('[data-from="2"]').inner_text()
    r.tap(2)
    assert not r.visible("#sheet") and r.visible("#pair")
    assert r.page.get_by_text("может не совпадать").count() == 0


def test_s32_missing(open_reader):
    r = open_reader().open()
    r.tap(3)
    assert "В переводе этого предложения нет." in r.page.locator("#sheet").inner_text()


def test_s33_boundary(open_reader, con):
    r = open_reader().open()
    r.tap(3)
    r.page.click("#pair-more")
    r.page.get_by_role("link", name="Исправить пару").click()
    r.page.wait_for_url(re.compile("/pairs/"))
    choices = r.page.locator(".pick")
    assert choices.count() == 3
    choices.nth(1).click()
    r.page.get_by_role("button", name="Сохранить пару").click()
    r.page.wait_for_url(re.compile(r"/chapters/1#at-3$"))
    r.page.wait_for_function("() => window.Reader && Reader.ready")
    row = con.execute("select ru_from, ru_to, state from pair where de_from = 3").fetchone()
    assert row["state"] == "исправленная" and row["ru_from"] == row["ru_to"]
    assert r.page.locator('[data-from="3"]').inner_text()


@ALL
def test_s42_s43_no_player(open_reader, kind):
    r = open_reader(kind).open()
    assert r.page.locator("audio, [aria-label=Слушать]").count() == 0


@ALL
def test_s81_next_moves_place(open_reader, saved, kind):
    r = open_reader(kind).open()
    r.next()
    n = r.first()
    assert n > 1 and saved(n) == n


def test_s81_next_chapter_moves_place(open_reader, con, book, saved):
    r = open_reader()
    put_place(con, book, 20)
    r.open()
    while r.page.url.endswith("/chapters/1"):
        r.next()
    assert r.page.url.endswith("/chapters/2")
    assert saved(21) == 21
    assert not r.visible("#return")


def test_last_page_stays(open_reader, con, book):
    r = open_reader()
    put_place(con, book, 60)
    r.open()
    while not r.page.locator("#next").is_disabled():
        r.next()
    assert r.page.url.endswith("/chapters/3")


@ALL
def test_s88_s159_paging_back_asks_nothing(open_reader, saved, kind):
    r = open_reader(kind).open()
    r.next(3)
    n = saved(r.first())
    r.prev()
    assert not r.visible("#return")
    r.prev()
    assert not r.visible("#return") and saved() == n
    r.next(2)
    assert saved() == n
    r.next()
    assert saved(r.first()) > n


def test_s88_paging_back_to_other_chapter_asks_nothing(open_reader, con, book, saved):
    r = open_reader()
    put_place(con, book, 21)
    r.open()
    r.prev()
    assert r.page.url.endswith("/chapters/1") and not r.visible("#return")
    r.page.reload()
    r.page.wait_for_function("() => window.Reader && Reader.ready")
    assert not r.visible("#return")
    r.next()
    assert saved() == 21


def jump(r, title):
    r.page.click("[aria-label=Оглавление]")
    r.page.get_by_role("link", name=title, exact=True).click()
    r.page.wait_for_function("() => window.Reader && Reader.ready")


def test_s80_s150_s151_new_book_starts_from_chosen_chapter(open_reader, saved):
    r = open_reader().open()
    assert r.page.locator("#prev").is_disabled()
    jump(r, "III")
    assert not r.visible("#return") and saved(41) == 41
    r.next()
    assert saved(r.first()) > 41


@ALL
def test_s152_s155_s160_jump_asks(open_reader, con, book, saved, kind):
    r = open_reader(kind)
    put_place(con, book, 4)
    r.open()
    jump(r, "III")
    assert r.visible("#return")
    r.next()
    assert r.visible("#return") and saved() == 4
    r.page.click("#to-place")
    r.page.wait_for_url(re.compile("/chapters/1"))
    r.page.wait_for_function("() => window.Reader && Reader.ready")
    assert not r.visible("#return")


def test_jump_opens_beginning_of_chapter_with_place(open_reader, con, book, saved):
    r = open_reader()
    put_place(con, book, 40)
    r.open()
    jump(r, "II Место чтения")
    assert r.first() == 21 and r.visible("#return") and saved() == 40
    r.page.click("#to-place")
    assert r.page.evaluate("Reader.pageOf(40) === Reader.page()") and not r.visible("#return")


def test_s156_s157_s158_s161_closed_question_waits_for_next_jump(open_reader, con, book, saved):
    r = open_reader()
    put_place(con, book, 4)
    r.open()
    jump(r, "II")
    r.page.click("#return [aria-label=Закрыть]")
    assert not r.visible("#return") and saved() == 4
    while r.page.url.endswith("/chapters/2"):
        r.next()
    assert not r.visible("#return") and saved() == 4
    jump(r, "II")
    assert r.visible("#return")


def test_s162_question_ends_at_place(open_reader, con, book, saved):
    r = open_reader()
    put_place(con, book, 21)
    r.open()
    jump(r, "I")
    while r.page.url.endswith("/chapters/1"):
        assert r.visible("#return")
        r.next()
    assert not r.visible("#return")
    r.prev()
    assert not r.visible("#return") and saved() == 21


def test_contents_lead_to_place(open_reader, con, book):
    r = open_reader()
    put_place(con, book, 33)
    r.open("/books/1/chapters/1")
    r.page.click("[aria-label=Оглавление]")
    r.page.get_by_role("link", name="К месту чтения").click()
    r.page.wait_for_function("() => window.Reader && Reader.ready")
    assert r.page.evaluate("Reader.pageOf(33) === Reader.page()") and r.page.url.endswith("/chapters/2")


def test_s153_waiting_place_is_sent_before_jump(open_reader, con, book, saved):
    r = open_reader()
    put_place(con, book, 4)
    r.open()
    r.page.context.set_offline(True)
    r.next(2)
    n = r.first()
    r.page.get_by_text("Место чтения сохранено").wait_for()
    r.page.context.set_offline(False)
    jump(r, "III")
    assert saved(n) == n and r.visible("#return")


def test_s97_s163_read_from_here_and_undo(open_reader, con, book, saved):
    r = open_reader()
    put_place(con, book, 4)
    r.open("/books/1/chapters/2#jump")
    r.page.click("#from-here")
    r.page.get_by_text("Теперь вы читаете отсюда").wait_for()
    assert saved(21) == 21 and not r.visible("#return")
    r.page.click("#undo")
    assert saved(4) == 4 and r.visible("#return")


def test_s97_reads_from_marked_sentence(open_reader, saved):
    r = open_reader().open("/books/1/chapters/2")
    r.tap(22)
    r.page.click("#pair-more")
    r.page.click("#pair-here")
    assert saved(22) == 22


@ALL
def test_s82_s92_s94_offline_paging(open_reader, saved, kind):
    r = open_reader(kind).open()
    r.page.context.set_offline(True)
    r.next()
    r.page.get_by_text("Нет связи с Mac mini. Место чтения сохранено").wait_for()
    r.next()
    n = r.first()
    assert saved() == 1
    r.page.context.set_offline(False)
    assert saved(n) == n
    r.page.locator("#offline").wait_for(state="hidden")


def test_s84_s86_s95_saved_place_is_not_sent_again(open_reader, saved):
    r = open_reader().open()
    r.next()
    n = saved(r.first())
    sent = []
    r.page.on("request", lambda q: q.method == "POST" and sent.append(q.url))
    with r.page.expect_response("**/ping"):
        r.page.evaluate("Reader.check()")
    r.page.wait_for_timeout(200)
    assert sent == [] and saved() == n and not r.visible("#offline")


def test_s89_back_while_waiting(open_reader, saved):
    r = open_reader().open()
    r.page.context.set_offline(True)
    r.next(2)
    n = r.first()
    r.page.get_by_text("Место чтения сохранено").wait_for()
    r.prev()
    assert not r.visible("#return")
    r.page.context.set_offline(False)
    assert saved(n) == n
    r.next()
    assert r.first() == n


def test_s93_still_offline(open_reader, saved):
    r = open_reader().open()
    r.page.context.set_offline(True)
    r.next()
    r.page.get_by_text("Место чтения сохранено").wait_for()
    with r.page.expect_event("requestfailed"):
        r.page.evaluate("Reader.check()")
    assert r.visible("#offline") and "Место чтения сохранено" in r.page.locator("#offline").inner_text()
    assert saved() == 1


def test_s92_s154_opened_chapter_survives_links_offline(open_reader):
    r = open_reader().open()
    r.page.context.set_offline(True)
    r.page.click("[aria-label=Оглавление]")
    r.page.get_by_text("Нет связи с Mac mini. Открытая глава доступна.").wait_for()
    assert r.page.locator("#s1").count() == 1


def test_s98_moved_offline_is_sent_later(open_reader, con, book, saved):
    r = open_reader()
    put_place(con, book, 4)
    r.open("/books/1/chapters/2#jump")
    r.page.context.set_offline(True)
    r.page.click("#from-here")
    r.page.get_by_text("Место чтения сохранено").wait_for()
    r.page.context.set_offline(False)
    assert saved(21) == 21


def test_s82_waiting_place_survives_closing(open_reader, server, saved):
    r = open_reader().open()
    r.page.context.set_offline(True)
    r.next()
    n = r.first()
    r.page.get_by_text("Место чтения сохранено").wait_for()
    context = r.page.context
    r.page.close()
    context.set_offline(False)
    r.page = context.new_page()
    r.open()
    assert saved(n) == n
    assert r.first() == n


@pytest.mark.parametrize("choice", ["go", "stay"])
def test_s85_offers_server_place(open_reader, con, book, saved, choice):
    kindle, phone = open_reader("kindle").open(), open_reader("phone").open()
    device = con.execute("select id from device where name = 'iPhone'").fetchone()[0]
    places.save_place(con, book, 45, places.open_place(con, book).version, device)
    kindle.next()
    kindle.page.get_by_text("На iPhone вы ушли дальше").wait_for()
    assert "Там глава 3, здесь глава 1." in kindle.page.locator("#sheet").inner_text()
    assert saved() == 45
    if choice == "go":
        kindle.page.get_by_role("button", name="Перейти к главе 3").click()
        kindle.page.wait_for_url(re.compile("/chapters/3"))
        assert saved() == 45
    else:
        kindle.page.get_by_role("button", name="Остаться здесь").click()
        assert saved(kindle.first()) == kindle.first()


@ALL
def test_font_size_keeps_sentence(open_reader, saved, kind):
    r = open_reader(kind).open()
    r.next(2)
    n = saved(r.first())
    r.page.click("#look")
    r.choose("fs", "24")
    r.page.click("#view-done")
    pages = r.page.evaluate("[Reader.pageOf(%d), Reader.page()]" % n)
    assert pages[0] == pages[1] and saved() == n and not r.visible("#return")


def test_settings_survive_reload_and_stay_on_device(open_reader):
    r, other = open_reader().open(), open_reader("computer").open()
    r.page.click("#look")
    r.choose("bg", "d")
    r.choose("ff", "golos")
    r.page.reload()
    r.page.wait_for_function("() => window.Reader && Reader.ready")
    assert r.page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(27, 29, 35)"
    assert "Golos" in r.page.locator(".de").first.evaluate("e => getComputedStyle(e).fontFamily")
    other.page.reload()
    assert other.page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(255, 255, 255)"


def test_translation_can_be_hidden(open_reader):
    r = open_reader().open()
    before = r.page.evaluate("Reader.pages()")
    r.page.click("#look")
    r.choose("tr", "hide")
    r.page.click("#view-done")
    assert not r.visible(".ru >> nth=0")
    assert r.page.evaluate("Reader.pages()") < before
    r.tap(1)
    assert "«Что со мной случилось?» — подумал он." in r.page.locator("#sheet").inner_text()


def test_kindle_edges_turn_pages(open_reader):
    r = open_reader("kindle").open()
    r.page.mouse.click(600, 400)
    assert r.page.evaluate("Reader.page()") == 1
    r.page.mouse.click(15, 400)
    assert r.page.evaluate("Reader.page()") == 0
    assert r.page.locator(".sel").count() == 0


def test_phone_swipe_turns_page(open_reader):
    r = open_reader("phone", has_touch=True).open()
    swipe = """([from, to]) => { const f = document.getElementById('frame');
      const t = (type, x) => f.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true,
        changedTouches: [new Touch({ identifier: 1, target: f, clientX: x, clientY: 400 })] }));
      t('touchstart', from); t('touchend', to) }"""
    r.page.evaluate(swipe, [300, 100])
    assert r.page.evaluate("Reader.page()") == 1
    r.page.evaluate(swipe, [100, 300])
    assert r.page.evaluate("Reader.page()") == 0


def test_arrow_keys(open_reader):
    r = open_reader("computer").open()
    r.page.keyboard.press("ArrowRight")
    assert r.page.evaluate("Reader.page()") == 1
    r.page.keyboard.press("ArrowLeft")
    assert r.page.evaluate("Reader.page()") == 0


@ALL
def test_sentence_longer_than_page(open_reader, con, kind):
    from tests.browser.conftest import LONG
    con.execute("update sentence set text = ? where n = 4", (LONG,))
    con.commit()
    r = open_reader(kind).open()
    for _ in range(8):
        r.next()
    assert r.page.locator("#return").is_hidden()


@ALL
def test_nothing_sticks_out(open_reader, kind):
    r = open_reader(kind).open()
    for path in ("/", "/books/1/materials", "/books/1/contents", "/devices", "/books/new", "/books/1/chapters/1"):
        r.page.goto(r.url + path)
        assert r.page.evaluate("document.documentElement.scrollWidth <= innerWidth"), path
        small = r.page.evaluate("""[...document.querySelectorAll('a.button, button, a.round')].filter(e => e.offsetParent && (e.offsetHeight < 44 || e.offsetWidth < 44)).map(e => e.outerHTML.slice(0, 80))""")
        assert small == [], path


def test_s85_other_device_moved_before_chapter_change(open_reader, con, book, saved):
    """Телефон переходит в следующую главу, а на другом устройстве место уже дальше."""
    kindle, r = open_reader("kindle").open(), open_reader("phone").open()
    while r.page.evaluate("Reader.page() < Reader.pages() - 1"):
        r.next()
    saved(r.page.evaluate("Reader.first()"))
    r.page.wait_for_load_state("networkidle")
    device = con.execute("select id from device where name = 'Kindle'").fetchone()[0]
    places.save_place(con, book, 50, places.open_place(con, book).version, device)
    r.next()
    r.page.get_by_text("На Kindle вы ушли дальше").wait_for()
    assert "Там глава 3, здесь глава 2." in r.page.locator("#sheet").inner_text()
    r.page.get_by_role("button", name="Остаться здесь").click()
    assert saved(21) == 21


@ALL
def test_rereading_into_chapter_with_place_starts_at_its_beginning(open_reader, con, book, saved, kind):
    r = open_reader(kind)
    put_place(con, book, 37)
    r.open("/books/1/chapters/1")
    while r.page.url.endswith("/chapters/1"):
        r.next()
    assert r.first() == 21 and r.page.evaluate("Reader.page()") == 0
    assert saved() == 37 and not r.visible("#return")


def test_deleted_book_can_be_left(open_reader, con, book):
    r = open_reader().open()
    from reader import library
    library.delete_book(con, book)
    r.page.click("#next")
    r.page.get_by_text("Возможно, книгу удалили.").wait_for()


def test_s94_place_is_sent_from_library_page(open_reader, saved):
    r = open_reader().open()
    r.page.context.set_offline(True)
    r.next()
    n = r.first()
    r.page.get_by_text("Место чтения сохранено").wait_for()
    context = r.page.context
    r.page.close()
    context.set_offline(False)
    page = context.new_page()
    page.goto(r.url + "/")
    assert saved(n) == n
    page.wait_for_function("() => localStorage.length === 0")


def test_slow_fonts_do_not_cut_lines(open_reader):
    r = open_reader()
    held = []
    r.page.route("**/*.woff2", lambda route: held.append(route))
    r.page.goto(r.url + "/books/1", wait_until="domcontentloaded")
    r.page.wait_for_function("() => window.Reader && Reader.ready", timeout=10000)
    before = r.page.evaluate("document.querySelector('.par').offsetHeight + ':' + Reader.pages()")
    for route in held:
        route.continue_()
    r.page.evaluate("document.fonts.ready")
    r.page.wait_for_timeout(300)
    cut = r.page.evaluate("""() => { let cut = 0; const f = document.getElementById('clip');
      for (let i = 0; i < Reader.pages(); i++) { Reader.turnTo(i); const b = f.getBoundingClientRect();
        document.querySelectorAll('.par span').forEach(e => [...e.getClientRects()].forEach(q => {
          const c = (q.top + q.bottom) / 2, h = q.height * .32; if (c > b.top && c < b.bottom && (c - h < b.top - 1 || c + h > b.bottom + 1)) cut++ })) }
      return cut }""")
    assert held and cut == 0, before


@ALL
@pytest.mark.parametrize("path, leads", [("/books/1/materials", "/"), ("/devices", "/"), ("/books/new", "/"), ("/books/1/contents", "/books/1/chapters/1"),
                                         ("/pairs/3", "/books/1/chapters/1"), ("/books/1/translation", "/books/1/materials"), ("/books/1/chapters/1", "/")])
def test_cross_closes_every_page(open_reader, kind, path, leads):
    r = open_reader(kind).open()
    r.page.goto(r.url + path)
    cross = r.page.locator("header [aria-label^=Закрыть]")
    assert cross.evaluate("e => { const h = e.parentNode; return Math.abs(h.getBoundingClientRect().right - parseFloat(getComputedStyle(h).paddingRight) - e.getBoundingClientRect().right) < 1 && !e.nextElementSibling }")
    cross.click()
    r.page.wait_for_url(lambda url: url.split("#")[0] == r.url + leads)


@ALL
def test_cross_closes_panels(open_reader, kind):
    r = open_reader(kind).open()
    r.tap(3)
    r.page.click("#sheet [aria-label=Закрыть]")
    assert not r.visible("#sheet") and r.page.locator(".sel").count() == 0
    r.page.click("#look")
    r.page.click("#view [aria-label=Закрыть]")
    assert not r.visible("#view")


def test_closing_contents_returns_to_open_page(open_reader):
    r = open_reader().open("/books/1/chapters/2")
    r.next()
    n = r.first()
    r.page.click("[aria-label=Оглавление]")
    r.page.wait_for_url(re.compile("/contents"))
    r.page.click("[aria-label=Закрыть]")
    r.page.wait_for_url(re.compile("/chapters/2"))
    r.page.wait_for_function("() => window.Reader && Reader.ready")
    assert r.first() == n


def test_s7_translation_appears_without_reopening(open_reader, con, saved):
    pairs = [tuple(p) for p in con.execute("select * from pair")]
    con.execute("delete from pair")
    con.execute("update material set state = 'готовится', progress = 40 where kind = 'ru'")
    con.commit()
    r = open_reader().open()
    r.next()
    n = r.first()
    r.page.get_by_text("Русский перевод готовится. Он появится сам.").wait_for()
    con.executemany(f"insert into pair values ({','.join('?' * len(pairs[0]))})", pairs)
    con.execute("update material set state = 'готов' where kind = 'ru'")
    con.commit()
    with r.page.expect_navigation():
        r.page.evaluate("Reader.checkTranslation()")
    r.page.wait_for_function("() => window.Reader && Reader.ready")
    assert r.page.locator(".ru").count() and not r.visible("#translation")
    assert r.page.evaluate("n => Reader.pageOf(n) === Reader.page()", n)


def test_s7_failed_translation(open_reader, con):
    con.execute("delete from pair")
    con.execute("update material set state = 'ошибка', error = 'x' where kind = 'ru'")
    con.commit()
    r = open_reader().open()
    r.page.get_by_text("Русский перевод не подготовился.").wait_for()
    assert r.page.locator("#translation a").get_attribute("href") == "/books/1/materials"


def test_s85_question_survives_rotation(open_reader, con, book):
    kindle, phone = open_reader("kindle").open(), open_reader("phone").open()
    device = con.execute("select id from device where name = 'iPhone'").fetchone()[0]
    places.save_place(con, book, 45, places.open_place(con, book).version, device)
    kindle.next()
    kindle.page.get_by_text("На iPhone вы ушли дальше").wait_for()
    kindle.page.set_viewport_size({"width": 820, "height": 620})
    kindle.page.wait_for_timeout(200)
    assert kindle.page.get_by_text("На iPhone вы ушли дальше").is_visible()


# ---------------------------------------------------------------- страница и пара

VIEWS = [("literata", "17", "1.5", "16"), ("golos", "20", "1.75", "28"), ("ptserif", "24", "1.35", "10"), ("literata", "29", "1.5", "16")]


@ALL
@pytest.mark.parametrize("view", VIEWS, ids=lambda v: v[1])
def test_s164_s166_pair_is_whole_on_one_page(open_reader, long_book, kind, view):
    r = open_reader(kind)
    for chapter in (1, 2):
        r.open(f"/books/{long_book}/chapters/{chapter}")
        assert r.page.evaluate("Reader.pages()") > 1
        assert r.page.evaluate(SPLIT_PAIRS) == []
        r.page.click("#look")
        for name, value in zip(("ff", "fs", "lh", "pd"), view):
            r.choose(name, value)
        r.page.click("#view-done")
        r.page.wait_for_timeout(100)
        assert r.page.evaluate(SPLIT_PAIRS) == []


@ALL
def test_s166_rotation_keeps_pairs_and_text(open_reader, long_book, kind):
    r = open_reader(kind).open(f"/books/{long_book}/chapters/1")
    words = "[...document.querySelectorAll('#text .de')].map(e => e.textContent.trim()).join(' ').replace(/\\s+/g, ' ')"
    before, pages = r.page.evaluate(words), r.page.evaluate("Reader.pages()")
    size = r.page.viewport_size
    r.page.set_viewport_size({"width": size["height"], "height": max(size["width"], 480)})
    r.page.wait_for_timeout(200)
    assert r.page.evaluate(SPLIT_PAIRS) == [] and r.page.evaluate(words) == before
    r.page.set_viewport_size(size)
    r.page.wait_for_timeout(200)
    assert r.page.evaluate("Reader.pages()") == pages and r.page.evaluate(words) == before


@ALL
def test_pages_are_filled(open_reader, long_book, kind):
    """Страница кончается рано, только если следующая пара на неё не помещается."""
    r = open_reader(kind).open(f"/books/{long_book}/chapters/1")
    used = r.page.evaluate("""() => { const out = []; for (let i = 0; i < Reader.pages() - 1; i++) { Reader.turnTo(i);
      out.push(document.getElementById('clip').offsetHeight / document.getElementById('frame').clientHeight) } return out }""")
    assert sum(used) / len(used) > 0.75, used


@ALL
def test_s165_pair_taller_than_page(open_reader, long_book, con, kind):
    from tests.browser.conftest import LONG
    con.execute("update sentence set text = ? where book_id = ? and n = 8", (LONG, long_book))
    con.commit()
    r = open_reader(kind).open(f"/books/{long_book}/chapters/1")
    assert r.page.evaluate(SPLIT_PAIRS) == []
    r.tap(8)
    ru = r.page.locator('[data-from="8"]').evaluate("e => e.getClientRects()[0].top")
    clip = r.page.locator("#clip").bounding_box()
    seen = clip["y"] <= ru < clip["y"] + clip["height"]
    assert seen or "Фраза 8 стоит" in r.page.locator("#sheet").inner_text()


def test_hidden_translation_pages_keep_sentences_whole(open_reader, long_book):
    r = open_reader().open(f"/books/{long_book}/chapters/1")
    r.page.click("#look")
    r.choose("tr", "hide")
    r.page.click("#view-done")
    assert r.page.evaluate(SPLIT_PAIRS) == []


# ---------------------------------------------------------------- правила вида, docs/look.md

@ALL
@pytest.mark.parametrize("lh", ["1.35", "1.5", "1.75"])
def test_marks_are_solid_background(open_reader, kind, lh):
    r = open_reader(kind).open()
    r.page.click("#look")
    r.choose("lh", lh)
    r.page.click("#view-done")
    r.page.wait_for_timeout(100)
    r.tap(4)
    report = r.page.evaluate("""() => {
      const marks = [...document.querySelectorAll('#marks i')].map(e => e.getBoundingClientRect());
      const lines = [...document.querySelectorAll('.sel')].map(e => { const lh = parseFloat(getComputedStyle(e.parentNode).lineHeight);
        return [...e.getClientRects()].map(q => [q.left, q.right, (q.top + q.bottom) / 2 - lh / 2, (q.top + q.bottom) / 2 + lh / 2]) });
      const open = lines.flat().filter(l => !marks.some(m => m.left <= l[0] + 1 && m.right >= l[1] - 1 && m.top <= l[2] + 2 && m.bottom >= l[3] - 2)).length;
      let gaps = 0; lines.forEach(ls => { const own = marks.filter(m => ls.some(l => Math.abs((l[2] + l[3]) / 2 - (m.top + m.bottom) / 2) < 3 && m.left <= l[0] + 1 && m.right >= l[1] - 1)).sort((a, b) => a.top - b.top);
        for (let i = 1; i < own.length; i++) if (own[i].top !== own[i - 1].bottom) gaps++ });
      const s = getComputedStyle(document.querySelector('.sel')), m = getComputedStyle(document.querySelector('#marks i'));
      return { lines: lines.map(l => l.length), open, gaps, line: s.textDecorationLine, border: m.borderTopWidth, fill: m.backgroundColor } }""")
    assert len(report["lines"]) == 2 and max(report["lines"]) > 1
    assert (report["open"], report["gaps"], report["line"], report["border"]) == (0, 0, "none", "0px"), report
    assert report["fill"] not in ("rgba(0, 0, 0, 0)", "rgb(255, 255, 255)")


@ALL
@pytest.mark.parametrize("size", ["15", "17", "29"])
def test_both_texts_have_one_size(open_reader, kind, size):
    r = open_reader(kind).open()
    r.page.click("#look")
    r.choose("fs", size)
    r.page.click("#view-done")
    look = "e => { const s = getComputedStyle(e); return [s.fontSize, s.lineHeight, s.fontFamily] }"
    assert r.page.locator(".par .de").first.evaluate(look) == r.page.locator(".par .ru").first.evaluate(look)


@ALL
def test_no_lines_and_frames(open_reader, con, book, kind):
    r = open_reader(kind)
    put_place(con, book, 4)
    r.open("/books/1/chapters/2#jump")
    borders = """e => { const s = getComputedStyle(e); return ['Top', 'Right', 'Bottom', 'Left'].map(k => parseFloat(s['border' + k + 'Width'])).reduce((a, b) => a + b) + (s.boxShadow === 'none' ? 0 : 1) }"""
    r.page.click("#look")
    for selector in (".close", ".sheet", ".turn", ".top", ".pill"):
        for i in range(r.page.locator(selector).count()):
            assert r.page.locator(selector).nth(i).evaluate(borders) == 0, selector
    for i in range(r.page.locator(".close").count()):
        cross = r.page.locator(".close").nth(i)
        if cross.is_visible():
            assert min(cross.bounding_box()["width"], cross.bounding_box()["height"]) >= 44


@ALL
def test_pair_actions_do_not_cover_text(open_reader, kind):
    r = open_reader(kind).open()
    r.tap(1)
    bar, clip = r.page.locator("#pair").bounding_box(), r.page.locator("#frame").bounding_box()
    assert bar["y"] >= clip["y"] + clip["height"] and not r.visible("#sheet")
    r.page.click("#pair [aria-label=Закрыть]")
    assert not r.visible("#pair") and r.page.locator(".sel").count() == 0


@ALL
def test_returning_to_sentence_does_not_shift_page(open_reader, long_book, kind):
    """Браузер сам прокручивает страницу к адресу предложения и сдвигает её край."""
    r = open_reader(kind).open(f"/books/{long_book}/chapters/1")
    r.next(2)
    r.page.click("[aria-label=Оглавление]")
    r.page.wait_for_url(re.compile("/contents"))
    r.page.click("[aria-label=Закрыть]")
    r.page.wait_for_url(re.compile("/chapters/1"))
    r.page.wait_for_function("() => window.Reader && Reader.ready")
    r.page.wait_for_timeout(200)
    assert r.page.evaluate("Reader.page()") == 2
    assert r.page.evaluate("document.getElementById('clip').scrollTop + document.getElementById('frame').scrollTop") == 0
    assert r.page.evaluate(SPLIT_PAIRS) == []


PAGES = ("/books/1/materials", "/books/1/contents", "/devices", "/books/new", "/pairs/1", "/books/1/delete", "/books/999",
         "/words", "/words/1", "/words/1/delete", "/books/1/bookmarks")


@pytest.fixture
def filled(con, book):
    """Запись и закладка, чтобы страницы словарика и закладок были не пустыми."""
    with con:
        con.execute("insert into entry(kind, state, met, de, ru, note, example, source, origin) values"
                    " ('слово', 'сохранена', 'x', 'das Ungeziefer', 'насекомое', 'без множественного числа', 'Beispiel', 'Die Verwandlung', 'book'),"
                    " ('фраза', 'сохранена', 'y', 'Wir verlieren an Höhe.', 'Мы теряем высоту.', '', '', 'Mayday 12:31', 'film')")
    bookmarks.save(con, book, 1, 2)
    bookmarks.save(con, book, 3, 3)


CENTER = "e => { const b = e.getBoundingClientRect(); return [(b.left + b.right) / 2, (b.top + b.bottom) / 2] }"
TEXT = "e => { const g = document.createRange(); g.selectNodeContents(e); const b = g.getClientRects()[0]; return [b.left, b.right, (b.top + b.bottom) / 2] }"
INK = "e => { const b = e.querySelector('path').getBoundingClientRect(), s = 1.3 * e.querySelector('svg').clientWidth / 24; return [b.left - s, b.right + s] }"


@ALL
@pytest.mark.parametrize("hide", [False, True])
def test_edges_and_axes_match(open_reader, filled, kind, hide):
    r = open_reader(kind).open()
    page = r.page
    if hide:
        page.click("#look")
        r.choose("tr", "hide")
        page.click("#view-done")
    at = lambda selector, js: page.locator(selector).first.evaluate(js)
    left, _, _ = at("#text h2", TEXT)
    right = at("#text h2", "e => e.getBoundingClientRect().right")
    axis = at(".top .close", CENTER)[0]
    assert abs(at("#title", TEXT)[0] - left) < 1
    assert abs(at(".top .close", INK)[1] - right) < 2
    assert abs(at("#next", CENTER)[0] - axis) < 1
    assert abs(at("#prev", CENTER)[0] - (left + right - axis)) < 1
    page.click("#look")
    assert abs(at("#view h2", TEXT)[0] - left) < 1 and abs(at("#view .field", "e => e.getBoundingClientRect().left") - left) < 1
    assert abs(at("#view .close", CENTER)[0] - axis) < 1 and abs(at("#view .close", CENTER)[1] - at("#view h2", TEXT)[2]) < 1.5
    page.click("#view-done")
    r.tap(3)
    assert abs(at("#sheet p", TEXT)[0] - left) < 1
    assert abs(at("#sheet .close", CENTER)[0] - axis) < 1 and abs(at("#sheet .close", CENTER)[1] - at("#sheet p", TEXT)[2]) < 1.5
    for path in PAGES:
        page.goto(r.url + path)
        title, cross = at(".top h1", TEXT), at(".top .close", INK)
        assert abs(at(".top .close", CENTER)[1] - title[2]) < 1.5, path
        for box in page.locator(".row > :first-child, .row > .button, .pad > *, form > *").evaluate_all("es => es.map(e => { const b = e.getBoundingClientRect(); return [b.left, b.right] })"):
            assert box[0] > title[0] - 1 and box[1] < cross[1] + 2, path
        for line in page.locator(".row + .row").evaluate_all("es => es.map(e => { const s = getComputedStyle(e, '::before'), b = e.getBoundingClientRect(); return [b.left + parseFloat(s.left), b.right - parseFloat(s.right)] })"):
            assert abs(line[0] - title[0]) < 1 and abs(line[1] - cross[1]) < 2, path


@ALL
def test_bottom_group_is_centered(open_reader, con, book, kind):
    r = open_reader(kind).open()
    middle = r.page.viewport_size["width"] / 2
    assert abs(r.page.locator("#where").evaluate(CENTER)[0] - middle) < 1
    r.tap(1)
    assert abs(r.page.locator("#pair").evaluate(CENTER)[0] - middle) < 1
    r.tap(3)
    assert abs(r.page.locator("#pair").evaluate(CENTER)[0] - middle) < 1
    put_place(con, book, 4)
    r.open("/books/1/chapters/2#jump")
    assert abs(r.page.locator("#return").evaluate(CENTER)[0] - middle) < 1
    # Кнопки в одну строку, крестик группы не касается стрелки.
    assert r.page.locator("#return .button").evaluate_all("es => es.every(e => { const g = document.createRange(); g.selectNodeContents(e); return g.getBoundingClientRect().height < 25 })")
    group, arrow = r.page.locator("#return").bounding_box(), r.page.locator("#next").bounding_box()
    assert group["x"] + group["width"] <= arrow["x"]


@ALL
def test_every_page_has_one_heading(open_reader, filled, kind):
    r = open_reader(kind).open()
    looks = set()
    for path in PAGES + ("/",):
        r.page.goto(r.url + path)
        looks.add(r.page.locator("h1").evaluate("e => { const s = getComputedStyle(e), b = e.getBoundingClientRect(); return [s.fontFamily, s.fontSize, s.fontWeight, b.left, b.top].join() }"))
        assert r.page.locator(".top .close").count() == (path != "/"), path
    assert len(looks) == 1, looks


@ALL
def test_buttons_are_soft_and_even(open_reader, con, book, kind):
    r = open_reader(kind).open()
    r.tap(1)
    widths = r.page.locator("#pair .button").evaluate_all("es => es.map(e => e.getBoundingClientRect().width)")
    assert max(widths) - min(widths) < 1
    # Между кнопками столько же, сколько от кнопки до края подложки. Крестик стоит посередине между кнопкой и краем.
    group = r.page.locator("#pair").bounding_box()
    first, second = [b.bounding_box() for b in r.page.locator("#pair .button").all()]
    assert abs((second["x"] - first["x"] - first["width"]) - (first["x"] - group["x"])) < 1
    left, right = r.page.locator("#pair-close").evaluate(INK)
    assert abs((left - second["x"] - second["width"]) - (group["x"] + group["width"] - right)) < 1.5
    r.page.click("#pair-more")
    widths = r.page.locator("#more .actions .button:visible").evaluate_all("es => es.map(e => e.getBoundingClientRect().width)")
    assert len(widths) > 2 and max(widths) - min(widths) < 1
    put_place(con, book, 4)
    r.open("/books/1/chapters/2#jump")
    widths = r.page.locator("#return .button").evaluate_all("es => es.map(e => e.getBoundingClientRect().width)")
    assert max(widths) - min(widths) < 1
    for path in PAGES + ("/", "/books/1/chapters/1"):
        r.page.goto(r.url + path)
        assert r.page.locator(".button").evaluate_all("es => es.every(e => getComputedStyle(e).borderTopWidth === '0px')"), path


def test_kindle_leaves_no_trace_after_tap(open_reader):
    r = open_reader("kindle").open()
    r.page.click("#next")
    r.page.keyboard.press("Tab")
    look = "e => { e.focus(); const s = getComputedStyle(e); return [s.outlineStyle, s.backgroundColor, s.webkitTapHighlightColor] }"
    for arrow in ("#next", "#prev"):
        r.page.hover(arrow)
        assert r.page.locator(arrow).evaluate(look) == ["none", "rgba(0, 0, 0, 0)", "rgba(0, 0, 0, 0)"]


def test_keyboard_focus_is_visible_on_computer(open_reader):
    r = open_reader("computer").open()
    r.page.keyboard.press("Tab")
    assert r.page.evaluate("getComputedStyle(document.activeElement).outlineStyle") == "solid"


@ALL
def test_choices_are_large_targets(open_reader, kind):
    r = open_reader(kind).open()
    page, least = r.page, 68 if kind == "kindle" else 56
    page.click("#look")
    for name in page.locator(".field").evaluate_all("es => es.map(e => e.id)"):
        field = page.locator("#" + name).bounding_box()
        assert field["height"] >= least and field["width"] >= 140, name
        page.click(f"#{name} small")  # название поля тоже открывает варианты
        boxes = [b.bounding_box() for b in page.locator(f"#{name}-list button").all()]
        assert len(boxes) > 1 and all(b["height"] >= least and b["width"] >= 140 for b in boxes), name
        sheet, bar = page.locator("#view").bounding_box(), page.locator(".turn").bounding_box()
        assert boxes[0]["y"] > sheet["y"] and boxes[-1]["y"] + boxes[-1]["height"] <= bar["y"], "варианты видны без прокрутки"
        # Касание в промежутке между вариантами достаётся соседнему варианту.
        a, b = boxes[:2]
        x, y = ((a["x"] + a["width"] + b["x"]) / 2, a["y"] + 20) if a["y"] == b["y"] else (a["x"] + 60, (a["y"] + a["height"] + b["y"]) / 2)
        assert page.evaluate("p => document.elementFromPoint(p[0], p[1]).tagName", [x, y]) == "BUTTON"
        page.click("#view-done")
        assert r.visible("#fields") and not r.visible(f"#{name}-list")
    page.click("#view-done")
    assert not r.visible("#view")


def test_choice_applies_and_returns_to_fields(open_reader):
    r = open_reader().open()
    r.page.click("#look")
    r.page.click("#v-fs")
    assert r.page.locator("#v-fs-list .main").inner_text() == "Средний" and r.page.locator("#view h2").inner_text() == "Размер букв"
    r.page.locator("#v-fs-list button").last.dblclick()  # второе касание не открывает поле под пальцем
    assert r.visible("#fields") and r.page.locator("#v-fs span").inner_text() == "Самый крупный"
    assert r.page.locator(".de").first.evaluate("e => getComputedStyle(e).fontSize") == "29px"
    r.page.wait_for_timeout(450)
    r.page.click("#v-fs")
    assert r.page.locator("#v-fs-list .main").inner_text() == "Самый крупный"
    r.page.keyboard.press("Escape")
    assert r.visible("#fields")
    r.page.keyboard.press("Escape")
    assert not r.visible("#view")
