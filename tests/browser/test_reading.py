import re

import pytest

from reader import places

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
        document.querySelectorAll('.par span, #text h2').forEach((e, i) => { [...e.getClientRects()].forEach((q, j) => {
          const c = (q.top + q.bottom) / 2; if (c > f.top && c < f.bottom) out.push([i + ':' + j, q.top + q.height * .18 >= f.top - 1 && q.bottom - q.height * .18 <= f.bottom + 1]) }) });
        return out };
      const seen = {}, cut = []; let total = 0;
      document.querySelectorAll('.par span, #text h2').forEach(e => total += e.getClientRects().length);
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
    assert not r.visible(".doubt >> nth=1")


def test_s31_s34_confirm(open_reader, con):
    r = open_reader().open()
    assert r.page.locator(".doubt").count() == 1
    r.tap(2)
    assert "Перевод может не совпадать с этим предложением." in r.page.locator("#sheet").inner_text()
    r.page.get_by_role("button", name="Всё верно").click()
    r.page.get_by_text("Пара подтверждена").wait_for()
    assert r.page.locator(".doubt").count() == 0
    assert con.execute("select state from pair where de_from = 2").fetchone()[0] == "точная"


def test_s32_missing(open_reader):
    r = open_reader().open()
    r.tap(3)
    assert "В переводе этого предложения нет." in r.page.locator("#sheet").inner_text()


def test_s33_boundary(open_reader, con):
    r = open_reader().open()
    r.tap(3)
    r.page.get_by_role("link", name="Исправить").click()
    r.page.wait_for_url(re.compile("/pairs/"))
    choices = r.page.locator(".pick")
    assert choices.count() == 3
    choices.nth(1).click()
    r.page.get_by_role("button", name="Сохранить пару").click()
    r.page.wait_for_url(re.compile(r"/chapters/1#s3$"))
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
def test_s88_back_keeps_place_and_offers_return(open_reader, saved, kind):
    r = open_reader(kind).open()
    r.next(2)
    n = saved(r.first())
    r.prev()
    assert r.visible("#return") and r.page.locator("#to-place").inner_text() == "К месту чтения, глава 1"
    r.prev()
    assert saved() == n
    r.page.click("#to-place")
    assert r.first() == n and not r.visible("#return")


def test_s88_paging_forward_to_place_follows_again(open_reader, saved):
    r = open_reader().open()
    r.next(2)
    n = saved(r.first())
    r.prev()
    r.next()
    assert not r.visible("#return") and saved() == n
    r.next()
    assert saved(r.first()) > n


def test_s88_contents_jump_keeps_place(open_reader, saved):
    r = open_reader().open()
    r.page.click("[aria-label=Оглавление]")
    r.page.get_by_role("link", name="III").click()
    r.page.wait_for_function("() => window.Reader && Reader.ready")
    assert r.visible("#return")
    r.next()
    assert saved() == 1
    r.page.click("#to-place")
    r.page.wait_for_url(re.compile("/chapters/1"))


def test_s97_read_from_here_and_undo(open_reader, saved):
    r = open_reader().open("/books/1/chapters/2")
    r.page.click("#from-here")
    r.page.get_by_text("Теперь вы читаете отсюда").wait_for()
    assert saved(21) == 21 and not r.visible("#return")
    r.page.click("#undo")
    assert saved(1) == 1 and r.visible("#return")


def test_s97_reads_from_marked_sentence(open_reader, saved):
    r = open_reader().open("/books/1/chapters/2")
    r.tap(22)
    r.page.click("#from-here")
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
    assert r.visible("#return")
    r.page.context.set_offline(False)
    assert saved(n) == n
    r.page.click("#to-place")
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


def test_s92_opened_chapter_survives_links_offline(open_reader):
    r = open_reader().open()
    r.page.context.set_offline(True)
    r.page.click("[aria-label=Оглавление]")
    r.page.get_by_text("Нет связи с Mac mini. Открытая глава доступна.").wait_for()
    assert r.page.locator("#s1").count() == 1


def test_s98_moved_offline_is_sent_later(open_reader, saved):
    r = open_reader().open("/books/1/chapters/2")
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
    r.page.select_option("#v-fs", "24")
    r.page.click("#view-done")
    pages = r.page.evaluate("[Reader.pageOf(%d), Reader.page()]" % n)
    assert pages[0] == pages[1] and saved() == n and not r.visible("#return")


def test_settings_survive_reload_and_stay_on_device(open_reader):
    r, other = open_reader().open(), open_reader("computer").open()
    r.page.click("#look")
    r.page.select_option("#v-bg", "d")
    r.page.select_option("#v-ff", "golos")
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
    r.page.select_option("#v-tr", "hide")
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
    assert saved() == 37 and r.visible("#return")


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
    box = cross.bounding_box()
    assert box["x"] + box["width"] > r.page.locator("header.top").bounding_box()["x"] + r.page.locator("header.top").bounding_box()["width"] - 20
    cross.click()
    r.page.wait_for_url(lambda url: url.split("#")[0] == r.url + leads)


@ALL
def test_cross_closes_panels(open_reader, kind):
    r = open_reader(kind).open()
    r.tap(1)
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
