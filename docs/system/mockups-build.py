#!/usr/bin/env python3
"""Собирает mockups.html. Запуск: python3 mockups-build.py"""
from pathlib import Path

# ---------- тексты образца ----------
DE = ["Als Gregor Samsa eines Morgens aus unruhigen Träumen erwachte, fand er sich in seinem Bett zu einem ungeheueren Ungeziefer verwandelt.",
      "Seine vielen, im Vergleich zu seinem sonstigen Umfang kläglich dünnen Beine flimmerten ihm hilflos vor den Augen.",
      "»Was ist mit mir geschehen?« dachte er.", "Es war kein Traum."]
RU = ["Однажды утром Грегор Замза очнулся от беспокойных снов и обнаружил, что превратился в своей постели в чудовищное насекомое.",
      "Его многочисленные ножки, жалко тонкие рядом с остальным телом, беспомощно мельтешили перед глазами.",
      "«Что со мной случилось?» подумал он.", "Это был не сон."]

I = {  # значки: контуры 24×24
 "play": "<path d='M7 4l13 8-13 8z' fill='currentColor' stroke='none'/>", "pause": "<path d='M8 5v14M16 5v14' stroke-width='3.5'/>",
 "prev": "<path d='M18 5l-9 7 9 7zM6 5v14'/>", "next": "<path d='M6 5l9 7-9 7zM18 5v14'/>",
 "loop": "<path d='M4 11V9a3 3 0 013-3h12l-3-3M20 13v2a3 3 0 01-3 3H5l3 3'/>", "mark": "<path d='M7 4h10v16l-5-4-5 4z'/>",
 "back": "<path d='M15 5l-7 7 7 7'/>", "type": "<path d='M4 19L9.5 5 15 19M6 14h7M16 19l2.5-7 2.5 7M17 17h3'/>",
 "list": "<path d='M4 6h16M4 12h16M4 18h10'/>", "off": "<path d='M4 4l16 16M5 12a10 10 0 014-2.4M19 12a10 10 0 00-6-2.8M9 16a4 4 0 016 0'/>",
}
def ic(n): return f"<svg class=i viewBox='0 0 24 24' aria-hidden=true>{I[n]}</svg>"
def ib(n, label, cls=""): return f"<button class='ib {cls}' aria-label='{label}'>{ic(n)}</button>"
def btn(t, cls=""): return f"<button class='b {cls}'>{t}</button>"
def top(title, right=""): return f"<header>{ib('back','Назад')}<b>{title}</b><span>{right}</span></header>"
RTOP = top("Die Verwandlung", ib("list", "Оглавление и закладки") + ib("type", "Вид"))
def p(i, d="", r="", ru=True, tail=""):
    out = f"<p class='de {d}' lang=de>{DE[i]}</p>"
    return out + (f"<p class='ru {r}'>{RU[i]}{tail}</p>" if ru else "")
def player(state="pause", loop=False, note="", t="0:41"):
    main = ib("pause", "Пауза", "main") if state == "play" else ib("play", "Слушать", "main")
    return (f"<footer class=pl>{f'<small>{note}</small>' if note else ''}<div class=bar><i style='width:14%'></i></div><div class=ctl>"
            f"<button class=sp aria-label='Скорость звука'>0,9×</button>{ib('prev','Предыдущее предложение')}{main}{ib('next','Следующее предложение')}"
            f"{ib('loop','Повтор отрывка','on' if loop else '')}</div></footer>")
def note(t, act=""): return f"<div class=note>{t}{act}</div>"
OFF = f"<div class='note off'>{ic('off')}<span>Нет связи с Mac mini. Открытая глава доступна.</span></div>"

FROM = {}  # исходное состояние каждой строки берётся из карты
for line in Path(__file__).with_name("states.md").read_text(encoding="utf-8").splitlines():
    c = [x.strip() for x in line.strip("|").split("|")]
    if len(c) == 7 and c[0][1:].isdigit():
        FROM[c[0]] = {"—": "", "остальные": "любое"}.get(c[2], c[2])
def fig(ref, state, event, body, kind="ph"):
    ids = " ".join(ref.split())
    src = FROM[ref.split()[0]]
    if src: event = f"<span>{event}<em>было: {src}</em></span>"
    return (f"<figure data-ref=\"{ids}\"><div class=ev>{event}</div><div class='{kind}'>{body}</div>"
            f"<figcaption><b>{state}</b> <small>{', '.join(ref.split())}</small></figcaption></figure>")
def sec(id, title, lead, figs, cls=""):
    return f"<section id={id} class='band {cls}'><h2>{title}</h2><p class=lead>{lead}</p><div class=flow>{''.join(figs)}</div></section>"

def scr(*x, cls=""): return f"<div class='scr {cls}'>{''.join(x)}</div>"
def read(*x): return "<div class=read>" + "".join(x) + "</div>"
def sheet(*x): return "<div class=sheet>" + "".join(x) + "</div>"
def cover(t, c): return f"<span class='cov {c}' aria-hidden=true>{t}</span>"
def book(t, a, sub, c, extra=""): return f"<div class=bk>{cover(t[:1] if len(t)<3 else t.split()[-1][:1], c)}<div><b>{t}</b><small>{a}</small><small class=st>{sub}</small>{extra}</div></div>"
def prog(n): return f"<div class=bar><i style='width:{n}%'></i></div>"
def mat(name, st, act="", cls="", extra=""): return f"<div class='mat {cls}'><div><b>{name}</b><small>{st}</small>{extra}</div>{act}</div>"

WORD = "<h3 lang=de>das Ungeziefer</h3>"
def word(status, foot): return sheet(WORD, status, "<p class=ex lang=de>… zu einem ungeheueren <mark>Ungeziefer</mark> verwandelt.</p>", foot)
P0 = p(0, ru=False).replace("Ungeziefer", "<mark>Ungeziefer</mark>")
MEAN = "<p>паразиты, вредные насекомые<br><small>здесь: насекомое. Начальная форма: Ungeziefer, без множественного числа</small></p>"

# ---------- разделы ----------
S = []
S.append(sec("access", "Вход и связь", "Код вводится один раз на каждом устройстве.", [
 fig("S91", "Код не подошёл", "ввод неверного или просроченного кода", scr("<div class=code><h3>Код с Mac mini</h3><div class=digits><i>4</i><i>8</i><i>1</i><i>7</i><i>0</i><i>2</i></div><p class=err>Код устарел. Получите новый на Mac mini и введите его.</p>", btn("Войти", "pri"), "</div>")),
 fig("S90 S1 S2", "Устройство подключено", "ввод верного кода", scr("<header><b class=big>Библиотека</b><span>", btn("Добавить", "sm"), "</span></header>",
   book("Die Verwandlung", "Franz Kafka", "Глава 1, 14 %. Есть перевод и звук", "y"), book("Effi Briest", "Theodor Fontane", "Можно читать. Перевод готовится", "b"),
   book("Der Schimmelreiter", "Theodor Storm", "Готовится, 60 %", "g", prog(60)))),
 fig("S92", "Нет связи", "сервер не отвечает", scr(RTOP, OFF, read(p(2), p(3)))),
 fig("S96", "Отключение устройства", "отключение читателем", scr(top("Устройства"), mat("iPhone", "Это устройство"), mat("Kindle Paperwhite", "Читали сегодня", btn("Отключить", "sm")), sheet("<h3>Отключить Kindle?</h3><p>Для нового входа понадобится код с Mac mini.</p>", btn("Отключить Kindle", "bad"), btn("Оставить")))),
]))
S.append(sec("book", "Книга и её материалы", "Читать можно сразу после подготовки немецкого текста. Перевод и аудиокнига догоняют.", [
 fig("S4", "Книга ещё недоступна", "открытие до конца подготовки", scr(top("Der Schimmelreiter"), "<div class=pad><h3>Готовим немецкий текст</h3>", prog(60), "<p>Делим текст на предложения, готово 60 %. Книга откроется, когда этот шаг закончится.</p></div>")),
 fig("S10 S15 S17 S19", "Четыре состояния материала", "загрузка, начало, конец или сбой подготовки", scr(top("Материалы"), mat("Немецкий текст", "Готов"), mat("Перевод", "Готовится, 35 %", extra=prog(35)), mat("Аудиокнига", "Ожидает немецкий текст"), "<div class=sep>Если подготовка не удалась</div>", mat("Аудиокнига", "Звук не совпал с текстом. Проверьте, что это та же книга.", btn("Повторить", "sm"), "er"))),
 fig("S21", "Снова в очереди", "повтор подготовки", scr(top("Материалы"), mat("Немецкий текст", "Готов"), mat("Аудиокнига", "Ожидает, вторая в очереди")), "ph cut"),
 fig("S12", "Файл не принят", "сервер не может прочитать файл", scr(top("Новая книга"), "<div class=pad><p class=err>Файл roman.azw3 не открывается. Выберите EPUB или TXT.</p>", btn("Выбрать другой файл", "pri"), "</div>"), "ph cut"),
 fig("S13", "Файл уже есть", "повторная загрузка того же файла", scr(top("Новая книга"), "<div class=pad><p>Этот файл уже загружен в книгу «Effi Briest».</p>", btn("Открыть «Effi Briest»", "pri"), btn("Выбрать другой файл"), "</div>"), "ph cut"),
 fig("S27", "Удаление материала", "удаление перевода или аудиокниги", scr(sheet("<h3>Удалить перевод?</h3><p>Параллельный текст исчезнет. Немецкий текст, закладки и словарик останутся.</p>", btn("Удалить перевод", "bad"), btn("Оставить"))), "ph cut"),
 fig("S6", "Удаление книги", "удаление читателем", scr(sheet("<h3>Удалить «Effi Briest»?</h3><p>Исчезнут тексты, аудиокнига и 12 закладок. Слова останутся в словарике.</p>", btn("Удалить книгу", "bad"), btn("Оставить"))), "ph cut"),
]))
S.append(sec("read", "Чтение с переводом", "Русский текст стоит под немецким абзацем. Нажатие на предложение отмечает его в обоих текстах.", [
 fig("S5 S30", "Книга открыта, пара точная", "открытие книги, нажатие на предложение", scr(RTOP, read(p(0, "sel", "sel"), p(2), p(3)), player())),
 fig("S42", "Аудиокниги нет", "открытие книги без звука", scr(RTOP, read(p(0), p(2), p(3)))),
 fig("S31", "Пара сомнительная", "неуверенное сопоставление", scr(RTOP, read(p(2, "sel", "sel", tail=" <span class=q aria-label='Перевод может не совпадать'>?</span>"), p(3)), sheet("<p>Перевод может не совпадать с этим предложением.</p>", "<div class=two>", btn("Всё верно", "pri"), btn("Исправить"), "</div>"))),
 fig("S34", "Пара подтверждена", "подтверждение читателем", scr(read(p(2, "sel", "sel"), note("Пара подтверждена"))), "ph cut"),
 fig("S33", "Исправление границ", "правка границ читателем", scr(top("Исправить пару"), read(p(2, "sel", ru=False), "<div class=pick><button aria-pressed=true>«Что со мной случилось?» подумал он.</button><button aria-pressed=false>Это был не сон.</button></div>", "<p class=hint>Отметьте русские предложения, которые относятся к немецкому.</p>"), "<div class=pad>", btn("Сохранить пару", "pri"), "</div>")),
 fig("S32", "Переводчик пропустил предложение", "в переводе нет предложения", scr(read(p(3, "sel", ru=False), "<p class='ru none'>В переводе этого предложения нет.</p>", btn("Показать разбор"))), "ph cut"),
]))
S.append(sec("word", "Слово и словарик", "Нажатие на слово ставит звук на паузу и открывает перевод. Фразу читатель отмечает от первого слова до последнего.", [
 fig("S48", "Перевод слова, звук на паузе", "запрос перевода слова", scr(read(P0), word(MEAN, btn("Сохранить", "pri")))),
 fig("S60", "Сохранено, перевод ищется", "сохранение слова", scr(read(P0), word("<p class=wait>Ищем перевод…</p>", note("Сохранено в словарик")))),
 fig("S67", "Перевод получен", "ответ переводчика", scr(word(MEAN, note("Перевод добавлен в словарик"))), "ph cut"),
 fig("S69", "Переводчик не ответил", "сбой переводчика", scr(word("<p class=err>Переводчик не ответил. Слово сохранено, перевод появится позже.</p>", "")), "ph cut"),
 fig("S63", "Уже в словарике", "повторное сохранение", scr(word(MEAN, btn("Уже в словарике, открыть"))), "ph cut"),
 fig("S62", "Ждёт отправки", "сохранение без сети", scr(word("<p class=wait>Слово сохранено на телефоне. Перевод появится, когда вернётся связь.</p>", "")), "ph cut"),
 fig("S61", "Предложение сохранено", "сохранение предложения", scr(read(p(3, "sel", "sel"), note("Предложение и перевод в словарике"))), "ph cut"),
]))
AN = lambda *x: sheet(f"<p class='de sm' lang=de>{DE[1]}</p>", *x)
FULL = ("<dl><dt>Буквально</dt><dd>Его многие, в сравнении с его прочим объёмом жалко тонкие ноги мерцали ему беспомощно перед глазами.</dd>"
        "<dt>Устойчивое выражение</dt><dd><b lang=de>jemandem vor den Augen flimmern</b><br>рябить у кого-то в глазах")
FULL2 = ("</dd><dt>Порядок слов</dt><dd>Длинное определение стоит между <i lang=de>seine</i> и <i lang=de>Beine</i>. По-русски оно уходит после существительного.</dd>"
         "<dt>Отличие перевода</dt><dd>«Мельтешили» вместо «рябили». Слово <i lang=de>ihm</i>, «ему», пропало.</dd></dl>")
S.append(sec("analysis", "Разбор предложения", "Разбор открывается рядом с литературным переводом и не заменяет его.", [
 fig("S100 S107", "Разбор готовится", "запрос или повтор запроса", scr(read(p(1, "sel", "sel")), sheet("<p class=wait>Готовим разбор. Можно читать дальше.</p>"))),
 fig("S102", "Разбор готов", "ответ получен", scr(AN(FULL, btn("Сохранить выражение", "sm"), FULL2, btn("Сделать разбор заново"))), "ph tall"),
 fig("S78", "Выражение сохранено", "сохранение выражения из разбора", scr(sheet(FULL, "</dd></dl>", note("Выражение в словарике"))), "ph cut"),
 fig("S104", "Разбор не получился", "сбой запроса", scr(AN("<p class=err>Языковая модель не ответила.</p>", btn("Повторить разбор", "pri"))), "ph cut"),
 fig("S101 S50", "Разбору нужна связь", "запрос без сети", scr(AN(OFF.replace("Открытая глава доступна.", "Разбор и перевод слов появятся, когда она вернётся."))), "ph cut"),
]))
S.append(sec("sound", "Звук", "Светлым жёлто-зелёным отмечено предложение, которое звучит. Кнопки по бокам ведут к соседним предложениям.", [
 fig("S40 S120", "Идёт", "пуск или переход к предложению", scr(RTOP, read(p(0), p(2, "now"), p(3)), player("play"))),
 fig("S44", "Пауза", "пауза", scr(RTOP, read(p(0), p(2, "held"), p(3)), player("pause"))),
 fig("S125 S123", "Повтор включён", "отметка отрывка и включение повтора", scr(RTOP, read("<div class=span>", p(2, "now"), p(3), "</div>"), player("play", True, "По кругу: 2 предложения"))),
 fig("S128", "Повтор выключен", "выключение повтора", scr(read(p(3, "now")), player("play", False, "Дальше по тексту")), "ph cut"),
 fig("S51", "Прервано", "потеря сети", scr(read(p(3, "held")), OFF.replace("Открытая глава доступна.", "Звук продолжится с этого предложения."), player("pause")), "ph cut"),
 fig("S56", "Экран заблокирован", "блокировка экрана телефона", "<div class=lock><time>21:17</time><div class=lc><b>Die Verwandlung</b><small>Глава 1</small><div class=bar><i style='width:14%'></i></div><div class=ctl>" + ib("prev", "Предыдущее предложение") + ib("pause", "Пауза", "main") + ib("next", "Следующее предложение") + "</div></div></div>"),
]))
S.append(sec("return", "Возврат к прочитанному", "Место чтения стоит на месте, пока читатель перечитывает.", [
 fig("S88", "Читатель вернулся назад", "возврат или прыжок по оглавлению", scr(RTOP, read(p(0), p(1)), f"<div class=pill>{btn('К месту чтения, глава 3', 'pri')}{btn('Читать отсюда')}</div>")),
 fig("S97", "Место чтения перенесено", "перенос читателем", scr(read(p(0)), note("Теперь вы читаете отсюда", btn("Отменить", "ln"))), "ph cut"),
 fig("S82", "Место ждёт отправки", "чтение подряд без сети", scr(OFF.replace("Открытая глава доступна.", "Место чтения сохранено на телефоне."), read(p(3))), "ph cut"),
 fig("S85", "На сервере место новее", "отправка после чтения на другом устройстве", scr(sheet("<h3>На Kindle вы ушли дальше</h3><p>Там глава 3, здесь глава 2.</p>", btn("Перейти к главе 3", "pri"), btn("Остаться здесь"))), "ph cut"),
 fig("S130", "Закладка сохранена", "сохранение отрывка", scr(read("<div class=span>", p(2), p(3), "</div>"), note("Отрывок в закладках")), "ph cut"),
 fig("S131", "Закладка ждёт отправки", "сохранение отрывка без сети", scr(read("<div class=span>", p(3), "</div>"), note("Закладка сохранена на телефоне и отправится, когда вернётся связь")), "ph cut"),
 fig("S138 S140", "Список закладок", "отметка «Освоено» или «Повторить снова»", scr(top("Закладки"), "<div class=sep>Повторить: 2</div>", mat("<span lang=de>»Was ist mit mir geschehen?«</span>", "Глава 1, 2 предложения", btn("Освоено", "sm")), mat("<span lang=de>Seine vielen … Beine</span>", "Глава 1, 1 предложение", btn("Освоено", "sm")), "<div class=sep>Освоены: 1</div>", mat("<span lang=de>Es war kein Traum.</span>", "Глава 1, 1 предложение", btn("Повторить снова", "sm"), "dim"))),
 fig("S135", "Закладка открыта", "открытие закладки", scr(RTOP, read("<div class=span>", p(2), p(3), "</div>"), f"<div class=pill>{btn('К месту чтения, глава 3', 'pri')}{btn('Освоено')}</div>")),
]))
def en(w, r, src, cls=""): return f"<div class='en {cls}'><b lang=de>{w}</b><span>{r}</span><small>{src}</small></div>"
S.append(sec("words", "Словарик", "Слова из книг и фразы из фильмов стоят в одном списке.", [
 fig("S64 S76", "Записи из разных источников", "новая фраза в плеере фильмов, удаление книги", scr("<header><b class=big>Словарик</b><span>", btn("В Anki", "sm"), "</span></header><div class=tabs><button aria-pressed=true>Все</button><button aria-pressed=false>Книги</button><button aria-pressed=false>Фильмы</button></div>",
   en("das Ungeziefer", "вредные насекомые", "Die Verwandlung, глава 1"), en("Wir verlieren an Höhe.", "Мы теряем высоту.", "Фильм: Mayday, 12:31"), en("die Sehnsucht", "тоска, томление", "Книга удалена, пример сохранён"), en("kläglich", "перевод появится позже", "Die Verwandlung, глава 1", "dim"))),
 fig("S73", "Исправление записи", "правка читателем", scr(top("Правка"), "<div class=pad><label>По-немецки<input id=e1 value='das Ungeziefer' lang=de></label><label>Перевод<input id=e2 value='насекомое, паразит'></label><label>Пример<textarea id=e3 rows=3 lang=de>… zu einem ungeheueren Ungeziefer verwandelt.</textarea></label>", btn("Сохранить", "pri"), "</div>")),
 fig("S77", "Удаление записи", "удаление записи", scr(sheet("<h3>Удалить <span lang=de>«Wir verlieren an Höhe.»</span>?</h3><p>Фраза исчезнет из словарика и не вернётся из плеера фильмов.</p>", btn("Удалить запись", "bad"), btn("Оставить"))), "ph cut"),
]))
KT = "<div class=kt><span>Назад</span><b>Die Verwandlung</b><span>Меню</span></div>"
K1 = KT + f"<div class=kr>{p(0)}{p(2)}{p(3)}</div><div class=kf><span>Глава 1</span><span>14 %</span></div>"
S.append(sec("kindle", "Kindle", "Оттенки серого, рамки и подчёркивание вместо цвета. Кнопок звука нет. Край страницы листает, середина выбирает слово.", [
 fig("S43", "Чтение без звука", "открытие книги на Kindle", K1, "kd"),
 fig("S67 S48", "Перевод слова", "нажатие на слово", KT + f"<div class=kr><p class=de lang=de>{DE[0].replace('Ungeziefer', '<u>Ungeziefer</u>')}</p></div><div class=ks><b lang=de>das Ungeziefer</b><p>паразиты, вредные насекомые<br>здесь: насекомое</p><div class=two>{btn('Сохранить')}{btn('Закрыть')}</div></div>", "kd"),
 fig("S102", "Разбор", "запрос разбора", KT + f"<div class=kr><p class='de sm' lang=de>{DE[1]}</p>{FULL}{FULL2}</div>", "kd"),
 fig("S135 S88", "Закладка открыта", "открытие закладки", KT + f"<div class=kr><div class=span>{p(2)}{p(3)}</div></div><div class=ks><div class=two>{btn('К месту чтения')}{btn('Освоено')}</div></div>", "kd"),
]))

nav = [("look","Вид"),("access","Вход"),("book","Книга"),("read","Чтение"),("word","Слово"),("analysis","Разбор"),("sound","Звук"),("return","Возврат"),("words","Словарик"),("kindle","Kindle")]
CSS = r"""
:root{color-scheme:light dark;--bg:light-dark(#fff,#17191f);--ink:light-dark(#16181d,#f1f1ee);--mut:light-dark(#565b66,#a9afbb);--line:light-dark(#d9dbe0,#343843);--y:#def58f;--yl:#a3c13a;--alt:light-dark(#f0f2f7,#1f222a)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}html{scroll-padding-top:60px}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Golos Text",system-ui,sans-serif;overflow-x:clip}
.band{padding:clamp(32px,4vw,60px) max(4vw,16px)}.band>*{max-width:1240px;margin-inline:auto}
section:nth-of-type(even){background:var(--alt)}
h1{font:600 clamp(32px,4.4vw,50px)/1.05 Literata,Georgia,serif;margin:0 0 12px}h2{font:600 clamp(26px,3vw,34px)/1.15 Literata,Georgia,serif;margin:0 auto 6px}
.lead{margin:0 auto 28px;color:var(--mut)}.lead,h1+p{max-width:1240px}
nav{display:flex;gap:4px;overflow-x:auto;background:var(--bg);border-bottom:1px solid var(--line);padding:0 max(4vw,16px);position:sticky;top:0;z-index:5}
nav a{flex:none;color:var(--ink);text-decoration:none;padding:12px 10px;font-size:15px}nav a:hover{text-decoration:underline}
.hero{background:var(--y);color:#16181d}.hero p{max-width:62ch;margin:0 0 24px}
.stage{display:grid;grid-template-columns:minmax(0,1fr) 288px 312px;gap:24px;align-items:end}
@media(max-width:1080px){.stage{grid-template-columns:repeat(auto-fit,minmax(280px,1fr));justify-items:center}.stage .pc{grid-column:1/-1}}
.flow{display:flex;flex-wrap:wrap;gap:36px 24px;align-items:flex-start}
figure{margin:0;width:276px}figcaption{padding-top:10px;line-height:1.35}figcaption small{color:var(--mut);font-size:13px;white-space:nowrap}
.ev{background:var(--ink);color:var(--bg);font-size:14px;line-height:1.3;padding:7px 24px 7px 12px;margin-bottom:12px;min-height:50px;display:flex;align-items:center;clip-path:polygon(0 0,calc(100% - 14px) 0,100% 50%,calc(100% - 14px) 100%,0 100%)}
.ev em{display:block;font-style:normal;font-size:13px;opacity:.75}.now+.ru.sel{margin-top:9px!important}
.note .ln{flex:none;padding:0}
/* устройства: собственная светлая палитра */
.ph,.kd,.pc{color-scheme:light;color:#16181d;--mut:#5b606b;--line:#dcdee3;--rb:#fff;--rt:#16181d;--rr:#33488f;--sel:#e6ebfa}
.ph{border:7px solid #24262d;border-radius:34px;background:#fff;overflow:hidden;height:560px;font-size:15px;line-height:1.42}
.ph.cut{height:auto;min-height:150px;border-radius:22px}.ph.tall{height:auto}
.scr{height:100%;display:flex;flex-direction:column;background:var(--rb);position:relative}
.ph header,.pc header{display:flex;align-items:center;gap:4px;padding:8px 8px 6px;min-height:58px}.ph header b,.pc header b{flex:1;font-size:15px;line-height:1.2}.ph header span,.pc header span{display:flex}.ph header .big{font:600 22px Literata,serif;padding-left:8px}
.ph.cut header{border-bottom:1px solid var(--line)}
button{font:inherit;color:inherit;cursor:pointer}button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #2f55d4;outline-offset:2px}
.ib{width:44px;height:44px;border:0;background:none;border-radius:50%;display:grid;place-items:center;padding:0}.ib:hover{background:#0001}
.i{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;flex:none}
.ib.main{background:#16181d;color:#fff;width:52px;height:52px}.ib.on{background:var(--y)}
.b{min-height:44px;padding:8px 14px;border:1.5px solid #16181d;background:#fff;border-radius:10px;font-weight:500;font-size:15px;line-height:1.2;width:100%}
.b.pri{background:#16181d;color:#fff}.b.bad{background:#b3261e;border-color:#b3261e;color:#fff}.b.sm{width:auto;font-size:14px;padding:6px 10px;flex:none}.b.ln{width:auto;border:0;background:none;color:inherit;text-decoration:underline;padding:0 0 0 10px}
.read{padding:10px 16px;flex:1;overflow:hidden}.read p{margin:0}
.de{font:17px/1.5 Literata,Georgia,serif;color:var(--rt)}.de.sm{font-size:15px}.ru{font:15px/1.5 Literata,Georgia,serif;color:var(--rr);margin:4px 0 16px!important}
.sel{background:var(--sel);box-shadow:0 0 0 4px var(--sel);border-radius:2px}.now{background:var(--y);box-shadow:0 0 0 4px var(--y);border-radius:2px;color:#16181d}.held{box-shadow:0 0 0 4px var(--rb),0 0 0 6px var(--yl);border-radius:2px}
.ru.none{font-family:"Golos Text",sans-serif;color:var(--mut)}.q{display:inline-grid;place-items:center;width:20px;height:20px;border-radius:50%;background:#16181d;color:#fff;font:600 13px "Golos Text",sans-serif}
.span{border-left:4px solid var(--yl);padding-left:12px;margin-bottom:8px}
.pl{border-top:1px solid var(--line);padding:8px 12px 12px}.pl small{display:block;text-align:center;margin-bottom:6px}.ctl{display:flex;justify-content:space-between;align-items:center;margin-top:6px}.sp{border:0;background:none;min-width:44px;height:44px}
.bar{height:5px;background:var(--line);border-radius:3px;overflow:hidden;margin:4px 0}.bar i{display:block;height:100%;background:#16181d}
.sheet{margin-top:auto;padding:16px;border-top:2px solid #16181d;background:#fff;display:grid;gap:10px;position:relative}.ph.cut .sheet,.ph.tall .sheet{border:0}.sheet p,.sheet h3,.pad p,.pad h3{margin:0}
h3{font:600 19px/1.25 Literata,Georgia,serif}.sheet small,.mat small,.bk small,.en small{color:var(--mut);font-size:13px;line-height:1.35}
.ex{font:15px/1.45 Literata,serif}mark{background:var(--y);color:inherit}.err{color:#a3211a}.wait{color:var(--mut)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:8px}.pad{padding:12px 16px 16px;display:grid;gap:12px}
.note{background:#16181d;color:#fff;padding:10px 14px;border-radius:10px;font-size:14px;line-height:1.35;margin:10px 12px 12px;display:flex;align-items:center;gap:8px;justify-content:space-between}.sheet .note,.read .note{margin:0}.read .note{margin-top:4px;margin-bottom:12px}.note.off{background:#eceef3;color:#16181d;justify-content:flex-start}
.pill{padding:12px;display:grid;gap:8px;border-top:1px solid var(--line)}
.code{padding:64px 20px 20px;display:grid;gap:18px}.code h3{margin:0;font-size:24px}.code p{margin:0}.digits{display:grid;grid-template-columns:repeat(6,1fr);gap:6px}.digits i{font:500 24px "Golos Text",sans-serif;border:1.5px solid #a3211a;border-radius:8px;text-align:center;padding:9px 0}
.bk{display:grid;grid-template-columns:58px 1fr;gap:12px;padding:10px 16px}.bk small,.bk b{display:block}.bk .st{margin-top:4px;color:#16181d}.cov{height:82px;border-radius:3px;display:grid;place-items:center;font:600 30px Literata,serif;color:#16181d;background:var(--y)}.cov.b{background:#33488f;color:#fff}.cov.g{background:#d5d9e4}
.mat{display:flex;gap:10px;align-items:center;justify-content:space-between;padding:12px 16px;border-bottom:1px solid var(--line)}.mat>div{flex:1}.mat b,.mat small{display:block}.mat.er small{color:#a3211a}.dim{color:var(--mut)}
.sep{padding:14px 16px 6px;font-weight:600;font-size:14px}
.pick{display:grid;gap:8px;margin:16px 0 12px}.pick button{text-align:left;font:15px/1.4 Literata,serif;padding:10px 12px;min-height:44px;border:1.5px solid var(--line);border-radius:10px;background:#fff;color:var(--rr)}.pick [aria-pressed=true]{background:var(--sel);border-color:var(--rr)}.hint{font-size:14px;color:var(--mut)}
dl{margin:0}dt{font-weight:600;font-size:14px;margin-top:10px}dd{margin:2px 0 6px}dd .b{margin-top:8px}
.lock{height:100%;background:linear-gradient(#2c3a70,#6d7fc0);color:#fff;padding:48px 14px 18px;display:flex;flex-direction:column;justify-content:space-between}.lock time{font-size:62px;font-weight:300;text-align:center;line-height:1}.lc{background:#ffffffe8;color:#16181d;border-radius:18px;padding:14px}.lc small,.lc b{display:block}.lc .ctl{justify-content:space-evenly}
.tabs{display:flex;gap:6px;padding:4px 16px 8px}.tabs button{min-height:44px;padding:0 14px;border:1.5px solid var(--line);background:#fff;border-radius:22px}.tabs [aria-pressed=true]{background:#16181d;color:#fff;border-color:#16181d}
.en{padding:10px 16px;border-top:1px solid var(--line);display:grid}.en b{font:600 17px Literata,serif}
label{display:grid;gap:4px;font-size:14px;font-weight:500}input,textarea,select{font:16px "Golos Text",sans-serif;padding:10px;border:1.5px solid #8b909c;border-radius:8px;background:#fff;color:#16181d;width:100%;resize:none}
.kd{border:12px solid #2b2c2f;border-bottom-width:30px;border-radius:14px;background:#eeeeec;height:480px;display:flex;flex-direction:column;--rt:#000;--rr:#444;color:#000;overflow:hidden;font-size:15px;line-height:1.4}
.kt,.kf{display:flex;justify-content:space-between;padding:8px 12px;font-size:13px;border-bottom:1px solid #777}.kf{border:0;margin-top:auto}.kr{padding:12px;overflow:hidden}.kr p{margin:0}.kd .de{font-size:16px}.kd .de.sm{font-size:14px}.kd .ru{font-size:14px;margin-bottom:12px!important}.kd dd{font-size:14px;line-height:1.35;margin-bottom:4px}.kd dt{font-size:13px;margin-top:6px}
.ks{margin-top:auto;border-top:2px solid #000;padding:12px}.ks p{margin:4px 0 10px}.ks b{font:600 18px Literata,serif}.kd .b{background:#eeeeec;border-color:#000;border-radius:4px}.kd .span{border-color:#000}.kd u{text-decoration-thickness:3px;text-underline-offset:4px}
.pc{border:1.5px solid #16181d;border-radius:12px;background:var(--rb);overflow:hidden;width:100%}.pc header{border-bottom:1px solid var(--line);padding:4px 12px}.cols{display:grid;grid-template-columns:1fr 1fr;gap:12px 26px;padding:20px 24px 8px}.cols p{margin:0!important}
.stage .de{font-size:var(--fs,17px);line-height:var(--lh,1.5);font-family:var(--ff,Literata),Georgia,serif}.stage .ru{font-size:calc(var(--fs,17px) - 2px);line-height:var(--lh,1.5);font-family:var(--ff,Literata),Georgia,serif}.stage .read,.stage .cols{padding-inline:var(--pd,16px)}.stage .hide .ru{display:none}
.stage .ph header,.stage .ph .pl,.stage .pc header,.stage .pc .pl{color:var(--rt)}.stage .main{background:var(--rt);color:var(--rb)}.stage .bar i{background:var(--rt)}.stage .now{color:#16181d}
.panel{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:16px;margin-top:24px}.panel label{font-size:15px}.hero small{font-size:14px}
.stage [data-s]{cursor:pointer}
"""
def live(i): return f"<p class=de lang=de data-s={i}>{DE[i]}</p><p class=ru data-s={i}>{RU[i]}</p>"
sel = lambda id, name, opts: f"<label>{name}<select id={id}>" + "".join(f"<option value='{v}'>{t}</option>" for v, t in opts) + "</select></label>"
hero = f"""<div id=look class='band hero'><h1>Макеты читалки</h1><p>Все видимые состояния на одном листе. Настройки под экранами меняют вид на телефоне и компьютере. Нажмите на предложение, чтобы увидеть его пару.</p>
<div class=stage><div class=pc><header><b>Die Verwandlung</b><span>{ib('list','Оглавление и закладки')}{ib('type','Вид')}</span></header><div class=cols>{live(0)}{live(1)}{live(2)}{live(3)}</div>{player('play')}</div>
<div class=ph><div class=scr>{RTOP}<div class=read>{live(0)}{live(2)}{live(3)}</div>{player('play')}</div></div><div class=kd>{K1}</div></div>
<div class=panel>{sel('bg','Фон',[('w','Белый'),('s','Сепия'),('g','Серый'),('d','Тёмный')])}{sel('ff','Шрифт',[('Literata','Literata'),('"PT Serif"','PT Serif'),('"Golos Text"','Golos Text')])}{sel('fs','Размер букв',[('15px','Мелкий'),('17px','Средний'),('20px','Крупный'),('24px','Очень крупный')])}{sel('lh','Интервал',[('1.35','Плотный'),('1.5','Обычный'),('1.75','Свободный')])}{sel('pd','Поля',[('10px','Узкие'),('16px','Обычные'),('28px','Широкие')])}{sel('tr','Перевод',[('show','Показывать'),('hide','Скрыть')])}</div>
<p style='margin:20px 0 0'><small>Русский текст, проценты и записи словарика придуманы для макета. Немецкий текст: Франц Кафка, «Die Verwandlung».</small></p></div>"""
JS = r"""{const st=document.querySelector('.stage'),$=i=>document.getElementById(i),D={bg:'w',ff:'Literata',fs:'17px',lh:'1.5',pd:'16px',tr:'show'};
const B={w:['#fff','#16181d','#33488f','#e6ebfa','#dcdee3'],s:['#f3e6cb','#2c2214','#6a4312','#e5d2ab','#d8c49c'],g:['#d9dbdf','#16181d','#2b3f80','#c3cadf','#bfc2c9'],d:['#1b1d23','#e6e6e2','#a9bbf5','#33406e','#3a3e49']};
const draw=()=>{const c=B[$('bg').value];for(const e of st.querySelectorAll('.pc,.ph')){['--rb','--rt','--rr','--sel','--line'].forEach((k,i)=>e.style.setProperty(k,c[i]));for(const k of['ff','fs','lh','pd'])e.style.setProperty('--'+k,$(k).value);e.classList.toggle('hide',$('tr').value=='hide')}
for(const e of st.querySelectorAll('.cols'))e.style.gridTemplateColumns=$('tr').value=='hide'?'1fr':'';try{localStorage.setItem('mock-look',JSON.stringify(Object.fromEntries(Object.keys(D).map(k=>[k,$(k).value]))))}catch{}};
let s={};try{s=JSON.parse(localStorage.getItem('mock-look'))||{}}catch{}
for(const k in D){$(k).value=s[k]||D[k];if($(k).selectedIndex<0)$(k).value=D[k];$(k).addEventListener('change',draw)}
const pick=n=>st.querySelectorAll('[data-s]').forEach(e=>{const on=e.dataset.s==n;e.classList.toggle('now',on&&e.classList.contains('de'));e.classList.toggle('sel',on&&e.classList.contains('ru'))});
st.addEventListener('click',e=>{const t=e.target.closest('[data-s]');if(t)pick(t.dataset.s)});pick(2);draw()}"""
html = f"""<!DOCTYPE html>
<html lang=ru><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Макеты читалки</title>
<meta name="claude:search" content="Лист макетов читалки немецких книг с параллельным русским текстом и аудиокнигой. Показывает экраны телефона, Kindle и компьютера во всех видимых состояниях с событиями переходов. Настройки меняют фон, шрифт, размер и показ перевода. Mockup sheet, wireframes, bilingual book reader.">
<link rel=stylesheet href="https://fonts.googleapis.com/css2?family=Golos+Text:wght@400;500;600&family=Literata:opsz,wght@7..72,400;7..72,600&family=PT+Serif&display=swap">
<style>{CSS}</style></head><body>
{hero}<nav aria-label="Разделы">{''.join(f'<a href="#{a}">{b}</a>' for a, b in nav)}</nav>
<main>{''.join(S)}</main>
<script>{JS}</script></body></html>
"""
Path(__file__).with_name("mockups.html").write_text(html, encoding="utf-8")
