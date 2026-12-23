"""Место чтения: одно на книгу, общее для всех устройств.

Версия растёт при каждой записи. Устройство присылает версию, от которой отталкивалось,
поэтому запоздавшая отправка не затирает новое место. Часы устройств не участвуют.
"""
import sqlite3
import time
from dataclasses import dataclass

from reader import library


@dataclass(frozen=True)
class Place:
    sentence: int
    chapter: int
    version: int
    device: str | None


@dataclass(frozen=True)
class SaveResult:
    saved: bool
    place: Place


def _read(con: sqlite3.Connection, book_id: int) -> Place | None:
    row = con.execute("""select p.sentence_n, p.version, c.n chapter, d.name from place p
                         join sentence s on s.book_id = p.book_id and s.n = p.sentence_n
                         join chapter c on c.id = s.chapter_id left join device d on d.id = p.device_id
                         where p.book_id = ?""", (book_id,)).fetchone()
    return Place(row["sentence_n"], row["chapter"], row["version"], row["name"]) if row else None


def open_place(con: sqlite3.Connection, book_id: int) -> Place:
    """Первое открытие книги ставит место чтения на первое предложение."""
    place = _read(con, book_id)
    if place is None:
        library.chapter_of(con, book_id, 1)
        with con:
            con.execute("insert or ignore into place(book_id, sentence_n, version, updated_at) values (?, 1, 1, ?)",
                        (book_id, time.time()))
        place = _read(con, book_id)
    return place


def save_place(con: sqlite3.Connection, book_id: int, sentence_n: int, base_version: int, device_id: int) -> SaveResult:
    library.chapter_of(con, book_id, sentence_n)
    with con:
        saved = con.execute("update place set sentence_n = ?, version = version + 1, device_id = ?, updated_at = ?"
                            " where book_id = ? and version = ?",
                            (sentence_n, device_id, time.time(), book_id, base_version)).rowcount
    return SaveResult(bool(saved), open_place(con, book_id))
