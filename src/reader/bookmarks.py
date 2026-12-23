"""Закладки: отрывки, к которым читатель хочет вернуться. Место чтения они не меняют."""
import sqlite3

from reader import library

REPEAT, LEARNED = "к повторению", "освоена"


def get(con: sqlite3.Connection, bookmark_id: int) -> sqlite3.Row:
    row = con.execute("select * from bookmark where id = ?", (bookmark_id,)).fetchone()
    if not row:
        raise library.NotFound
    return row


def save(con: sqlite3.Connection, book_id: int, de_from: int, de_to: int) -> tuple[sqlite3.Row, bool]:
    """False: такая закладка уже есть."""
    for n in (de_from, de_to):
        library.chapter_of(con, book_id, n)
    if de_from > de_to:
        raise library.NotFound
    with con:
        created = con.execute("insert or ignore into bookmark(book_id, de_from, de_to, state) values (?, ?, ?, ?)",
                              (book_id, de_from, de_to, REPEAT)).rowcount
    row = con.execute("select * from bookmark where book_id = ? and de_from = ? and de_to = ?", (book_id, de_from, de_to)).fetchone()
    return row, bool(created)


def move(con: sqlite3.Connection, bookmark_id: int, state: str) -> None:
    get(con, bookmark_id)
    with con:
        if not con.execute("update bookmark set state = ? where id = ? and state != ?", (state, bookmark_id, state)).rowcount:
            raise library.Impossible("Закладка уже освоена." if state == LEARNED else "Закладка уже ждёт повторения.")


def delete(con: sqlite3.Connection, bookmark_id: int) -> None:
    with con:
        con.execute("delete from bookmark where id = ?", (bookmark_id,))


def listing(con: sqlite3.Connection, book_id: int) -> list[sqlite3.Row]:
    return con.execute("""select k.*, s.text, c.n chapter, k.de_to - k.de_from + 1 size from bookmark k
                          join sentence s on s.book_id = k.book_id and s.n = k.de_from join chapter c on c.id = s.chapter_id
                          where k.book_id = ? order by k.de_from, k.de_to""", (book_id,)).fetchall()
