"""Библиотека: книги, их материалы и главы для чтения."""
import hashlib
import shutil
import sqlite3
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from reader import db, importer


class NotFound(Exception):
    pass


class Impossible(Exception):
    """Действие не подходит к текущему состоянию. Текст видит читатель."""


class Duplicate(Exception):
    def __init__(self, book_id: int, title: str):
        super().__init__(f"Этот файл уже загружен в книгу «{title}».")
        self.book_id, self.title = book_id, title


@dataclass
class Paragraph:
    sentences: list[sqlite3.Row] = field(default_factory=list)
    pairs: list[sqlite3.Row] = field(default_factory=list)


@dataclass
class ChapterView:
    book: sqlite3.Row
    n: int
    total: int
    title: str
    paragraphs: list[Paragraph]


# ---------------------------------------------------------------- загрузка

def add_book(con: sqlite3.Connection, src: Path, filename: str) -> int:
    digest = _refuse_duplicate(con, src)
    text = importer.read_book(Path(src), "de", filename)
    stored = _store(src, filename)
    try:
        with con:
            book_id = con.execute("insert into book(title, author, state) values (?, ?, 'недоступна')",
                                  (text.title, text.author)).lastrowid
            _enqueue(con, book_id, "de", digest, stored)
    except BaseException as error:
        stored.unlink(missing_ok=True)
        if isinstance(error, sqlite3.IntegrityError):  # второе нажатие на «Загрузить» успело раньше
            _refuse_duplicate(con, src)
        raise
    return book_id


def add_translation(con: sqlite3.Connection, book_id: int, src: Path, filename: str) -> int:
    get_book(con, book_id)
    if material(con, book_id, "ru"):
        raise Impossible("У книги уже есть перевод. Сначала удалите его.")
    digest = _refuse_duplicate(con, src)
    importer.read_book(Path(src), "ru", filename)
    stored = _store(src, filename)
    try:
        with con:
            return _enqueue(con, book_id, "ru", digest, stored)
    except BaseException as error:
        stored.unlink(missing_ok=True)
        if isinstance(error, sqlite3.IntegrityError):
            _refuse_duplicate(con, src)
            raise Impossible("У книги уже есть перевод. Сначала удалите его.") from error
        raise


def _digest(src: Path) -> str:
    with open(src, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _refuse_duplicate(con, src: Path) -> str:
    digest = _digest(src)
    row = con.execute("select b.id, b.title from material m join book b on b.id = m.book_id where m.sha256 = ?",
                      (digest,)).fetchone()
    if row:
        raise Duplicate(row["id"], row["title"])
    return digest


def _store(src: Path, filename: str) -> Path:
    folder = db.data_dir() / "books"
    folder.mkdir(exist_ok=True)
    return Path(shutil.copyfile(src, folder / (uuid.uuid4().hex + Path(filename).suffix.lower())))


NEXT_IN_QUEUE = "(select coalesce(max(queued_at), 0) + 1 from material)"


def _enqueue(con, book_id: int, kind: str, digest: str, path: Path) -> int:
    return con.execute(f"insert into material(book_id, kind, state, sha256, path, queued_at)"
                       f" values (?, ?, 'ожидает', ?, ?, {NEXT_IN_QUEUE})", (book_id, kind, digest, str(path))).lastrowid


def retry(con: sqlite3.Connection, material_id: int) -> None:
    with con:
        done = con.execute(f"update material set state = 'ожидает', error = null, progress = 0, queued_at = {NEXT_IN_QUEUE}"
                           " where id = ? and state = 'ошибка'", (material_id,)).rowcount
    if not done:
        raise Impossible("Повторить подготовку можно только после ошибки.")


# ---------------------------------------------------------------- удаление

def delete_translation(con: sqlite3.Connection, book_id: int) -> None:
    row = material(con, book_id, "ru")
    if not row:
        raise NotFound
    with con:
        for table in ("pair", "ru_sentence"):
            con.execute(f"delete from {table} where book_id = ?", (book_id,))
        con.execute("delete from material where id = ?", (row["id"],))
    Path(row["path"]).unlink(missing_ok=True)


def delete_book(con: sqlite3.Connection, book_id: int) -> None:
    paths = [r["path"] for r in materials(con, book_id)]
    with con:
        con.execute("delete from book where id = ?", (book_id,))
    for path in paths:
        Path(path).unlink(missing_ok=True)


# ---------------------------------------------------------------- чтение

def get_book(con: sqlite3.Connection, book_id: int) -> sqlite3.Row:
    row = con.execute("select * from book where id = ?", (book_id,)).fetchone()
    if not row:
        raise NotFound
    return row


def material(con: sqlite3.Connection, book_id: int, kind: str) -> sqlite3.Row | None:
    return con.execute("select * from material where book_id = ? and kind = ?", (book_id, kind)).fetchone()


def materials(con: sqlite3.Connection, book_id: int) -> list[sqlite3.Row]:
    return con.execute("select * from material where book_id = ? order by kind", (book_id,)).fetchall()


def shelf(con: sqlite3.Connection) -> list[sqlite3.Row]:
    """Книги, начатые последними сверху. chapter и percent относятся к месту чтения."""
    return con.execute("""
        select b.*, d.state de_state, d.progress de_progress, d.error de_error,
               r.state ru_state, r.progress ru_progress, c.n chapter, c.title chapter_title,
               100 * p.sentence_n / (select max(n) from sentence where book_id = b.id) percent
        from book b join material d on d.book_id = b.id and d.kind = 'de'
        left join material r on r.book_id = b.id and r.kind = 'ru'
        left join place p on p.book_id = b.id
        left join sentence s on s.book_id = b.id and s.n = p.sentence_n
        left join chapter c on c.id = s.chapter_id
        order by p.updated_at desc nulls last, b.id desc""").fetchall()


def chapters(con: sqlite3.Connection, book_id: int) -> list[sqlite3.Row]:
    return con.execute("""select c.n, c.title, min(s.n) first, max(s.n) last from chapter c
                          join sentence s on s.chapter_id = c.id
                          where c.book_id = ? group by c.id order by c.n""", (book_id,)).fetchall()


def chapter_of(con: sqlite3.Connection, book_id: int, sentence_n: int) -> int:
    row = con.execute("select c.n from sentence s join chapter c on c.id = s.chapter_id where s.book_id = ? and s.n = ?",
                      (book_id, sentence_n)).fetchone()
    if not row:
        raise NotFound
    return row["n"]


def pair_of(con: sqlite3.Connection, book_id: int, n: int) -> sqlite3.Row | None:
    """Пара предложения вместе с обоими текстами. ru пуст, если переводчик пропустил предложение."""
    return con.execute("""
        select p.*, (select group_concat(text, ' ') from (select text from sentence s where s.book_id = p.book_id
                     and s.n between p.de_from and p.de_to order by s.n)) de,
               (select group_concat(text, ' ') from (select text from ru_sentence r where r.book_id = p.book_id
                     and r.n between p.ru_from and p.ru_to order by r.n)) ru
        from pair p where p.book_id = ? and ? between p.de_from and p.de_to""", (book_id, n)).fetchone()


def chapter_view(con: sqlite3.Connection, book_id: int, chapter_n: int) -> ChapterView:
    book = get_book(con, book_id)
    chapter = con.execute("select * from chapter where book_id = ? and n = ?", (book_id, chapter_n)).fetchone()
    if not chapter:
        raise NotFound
    total = con.execute("select count(*) from chapter where book_id = ?", (book_id,)).fetchone()[0]
    found: dict[int, Paragraph] = {}
    home: dict[int, Paragraph] = {}
    for s in con.execute("select n, paragraph, text from sentence where chapter_id = ? order by n", (chapter["id"],)):
        paragraph = found.setdefault(s["paragraph"], Paragraph())
        paragraph.sentences.append(s)
        home[s["n"]] = paragraph
    for pair in con.execute("""
            select p.*, (select group_concat(text, ' ') from (select text from ru_sentence r where r.book_id = p.book_id
                         and r.n between p.ru_from and p.ru_to order by r.n)) text
            from pair p where p.book_id = ? and p.de_to >= ? and p.de_from <= ? order by p.de_from""",
            (book_id, min(home), max(home))):
        home[max(pair["de_from"], min(home))].pairs.append(pair)
    return ChapterView(book, chapter_n, total, chapter["title"], list(found.values()))
