"""Словарик: слова, фразы и предложения из книг и фразы из фильмов."""
import csv
import hashlib
import html
import io
import re
import sqlite3
import threading
import time
from pathlib import Path

from reader import db, language, library

PAGE = 50
LONGEST = 2000


class BadEntry(Exception):
    """Запись нельзя сохранить. Текст видит читатель."""


def get(con: sqlite3.Connection, entry_id: int) -> sqlite3.Row:
    row = con.execute("""select e.*, b.title, c.n chapter from entry e left join book b on b.id = e.book_id
                         left join sentence s on s.book_id = e.book_id and s.n = e.sentence_n
                         left join chapter c on c.id = s.chapter_id where e.id = ?""", (entry_id,)).fetchone()
    if not row:
        raise library.NotFound
    return row


def find(con: sqlite3.Connection, book_id: int, n: int, met: str) -> sqlite3.Row | None:
    return con.execute("select * from entry where book_id = ? and sentence_n = ? and met = ?", (book_id, n, met)).fetchone()


def save(con: sqlite3.Connection, queue: "language.Language", book_id: int, n: int, text: str, whole: bool = False,
         ru: str = "", note: str = "", example: str = "", source: str = "") -> tuple[sqlite3.Row, bool]:
    """Сохраняет запись. False: такая запись из этого предложения уже есть.

    Устройство без сети присылает запись позже, когда книги может уже не быть. Тогда остаются его пример и источник."""
    text, ru, note = _clean(text), _clean(ru), _clean(note)
    if not text:
        raise BadEntry("Отметьте слово или фразу.")
    if max(map(len, (text, ru, note, example, source))) > LONGEST:
        raise BadEntry("Запись слишком длинная.")
    place = con.execute("""select s.text, c.n chapter, b.title from sentence s join chapter c on c.id = s.chapter_id
                           join book b on b.id = s.book_id where s.book_id = ? and s.n = ?""", (book_id, n)).fetchone()
    if place:
        source, example = f"{place['title']}, глава {place['chapter']}", "" if whole else place["text"]
    if whole and place:
        pair = library.pair_of(con, book_id, n)
        text = place["text"]
        if pair and pair["ru"]:  # перевод относится к паре целиком, поэтому и немецкий текст берётся целиком
            text, ru, n = pair["de"], pair["ru"], pair["de_from"]
        elif not ru:
            ready = con.execute("select literal from analysis where book_id = ? and sentence_n = ? and state = 'готов'", (book_id, n)).fetchone()
            ru = ready["literal"] if ready else ""
    kind = "предложение" if whole else "фраза" if " " in text else "слово"
    link = (book_id, n) if place else (None, None)
    with con:
        con.execute("begin immediate")
        old = con.execute("select * from entry where book_id is ? and sentence_n is ? and met = ? and (book_id is not null or example = ?)",
                          (*link, text, _clean(example))).fetchone()
        if old:
            if ru and old["state"] == "без перевода":
                con.execute("update entry set ru = ?, note = ?, state = 'сохранена' where id = ?", (ru, note, old["id"]))
            return get(con, old["id"]), False
        entry_id = con.execute("""insert into entry(kind, state, met, de, ru, note, example, source, origin, book_id, sentence_n, try_at)
                                  values (?, ?, ?, ?, ?, ?, ?, ?, 'book', ?, ?, ?)""",
                               (kind, "сохранена" if ru else "без перевода", text, text, ru, note, _clean(example), _clean(source), *link,
                                time.time() + language.HOUR)).lastrowid
    if not ru:
        if whole or not place:
            queue.submit(run_entry, entry_id)
        else:
            ready = language.look_up(con, queue, book_id, n, text)
            if ready["state"] == "готов":
                with con:
                    fill(con, language.Meaning(*(ready[k] for k in ("headword", "here", "meaning", "note"))), "id = ?", (entry_id,))
    return get(con, entry_id), True


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def fill(con: sqlite3.Connection, found: "language.Meaning", where: str, args: tuple) -> None:
    """Перевод получают только записи, которые его ждут: правку читателя он не заменяет."""
    ru = "; ".join(x for x in (found.here, found.meaning) if x)
    con.execute(f"""update entry set de = case when kind = 'предложение' or origin = 'film' then de else ? end, ru = ?, note = ?, state = 'сохранена'
                    where state = 'без перевода' and {where}""", (found.headword, ru, found.note, *args))


def run_entry(con: sqlite3.Connection, model: "language.Model", entry_id: int) -> None:
    row = con.execute("select * from entry where id = ? and state = 'без перевода'", (entry_id,)).fetchone()
    if not row:
        return
    context = language.Context(row["example"] or row["met"])
    if row["book_id"]:
        context = language.context_of(con, row["book_id"], row["sentence_n"])
    try:
        found = model.translate(row["met"], context)
    except language.Silent as error:
        language.log.warning("запись ждёт перевода ещё час: %s", error)
        return
    with con:
        fill(con, found, "id = ?", (entry_id,))


def edit(con: sqlite3.Connection, entry_id: int, de: str, ru: str, example: str) -> None:
    row, de, ru = get(con, entry_id), _clean(de), _clean(ru)
    if not de:
        raise BadEntry("Напишите немецкий текст.")
    if not ru and row["state"] == "сохранена":
        raise BadEntry("Напишите перевод.")
    if max(map(len, (de, ru, example))) > LONGEST:
        raise BadEntry("Запись слишком длинная.")
    with con:
        con.execute("update entry set de = ?, ru = ?, example = ?, state = case when ? = '' then state else 'сохранена' end where id = ?",
                    (de, ru, _clean(example), ru, entry_id))


def delete(con: sqlite3.Connection, entry_id: int) -> None:
    """Прочитанные строки файла остаются в film_line, поэтому удалённая фраза из фильма не возвращается."""
    with con:
        con.execute("delete from entry where id = ?", (entry_id,))


def listing(con: sqlite3.Connection, origin: str | None, page: int) -> tuple[list[sqlite3.Row], bool]:
    rows = con.execute("select * from entry where ? is null or origin = ? order by id desc limit ? offset ?",
                       (origin, origin, PAGE + 1, PAGE * (page - 1))).fetchall()
    return rows[:PAGE], len(rows) > PAGE


# ---------------------------------------------------------------- фразы из фильмов

_reading: list[threading.Thread] = []
_one_reader = threading.Lock()


def _bytes(path: str, wait: float = 2) -> bytes:
    """Читает файл не дольше wait секунд. macOS может держать чтение, пока ждёт разрешения на папку: страница и часы словарика не ждут вместе с ней."""
    found: list = []

    def read():
        try:
            found.append(Path(path).read_bytes())
        except OSError as error:
            found.append(error)

    with _one_reader:
        if any(t.is_alive() for t in _reading):  # прошлое чтение ещё висит, второе повиснет так же
            raise TimeoutError
        _reading[:] = [threading.Thread(target=read, name="films", daemon=True)]
        _reading[0].start()
        _reading[0].join(wait)
    if not found:
        raise TimeoutError
    if isinstance(found[0], OSError):
        raise found[0]
    return found[0]


def read_films(con: sqlite3.Connection) -> str | None:
    """Забирает новые строки файла плеера: немецкий, русский, английский текст и источник. Файл не меняется.

    Возвращает причину, если файл не читается."""
    path = db.setting(con, "films")
    if not path:
        return None
    try:
        body = _bytes(path).decode("utf-8", "replace")
    except FileNotFoundError:
        return "Файла с фразами из фильмов нет на месте."
    except TimeoutError:
        return "Mac mini долго не открывает файл с фразами из фильмов. Проверьте, не ждёт ли он разрешения на папку."
    except OSError:
        return "Mac mini не разрешает читать файл с фразами из фильмов."
    lines = body.split("\n")[:-1]  # строка без конца ещё дописывается
    with con:
        con.execute("begin immediate")
        for line in lines:
            de, ru, _, source = ([_clean(x) for x in line.split("\t")] + [""] * 4)[:4]
            digest = hashlib.sha256(line.strip().encode()).hexdigest()
            if not de or not con.execute("insert or ignore into film_line values (?)", (digest,)).rowcount:
                continue
            con.execute("insert into entry(kind, state, met, de, ru, source, origin) values ('фраза', ?, ?, ?, ?, ?, 'film')",
                        ("сохранена" if ru else "без перевода", de, de, ru, source))
    return None


# ---------------------------------------------------------------- Anki

def anki(con: sqlite3.Connection) -> str:
    """Текстовый файл для Anki. По постоянному guid повторная загрузка обновляет записи, а не создаёт копии."""
    out = io.StringIO()
    out.write("#separator:tab\n#html:true\n#guid column:1\n#tags column:4\n")
    write = csv.writer(out, delimiter="\t", lineterminator="\n").writerow
    for r in con.execute("select * from entry where state = 'сохранена' order by id"):
        back = [f"<b>{html.escape(r['ru'])}</b>", *(html.escape(r[k]) for k in ("note", "example", "source") if r[k])]
        write([f"deutsch-reader-{r['id']}", html.escape(r["de"]), "<br>".join(back), "Книги" if r["origin"] == "book" else "Фильмы"])
    return out.getvalue()
