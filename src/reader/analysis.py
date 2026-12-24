"""Разбор предложения: буквальный перевод, устойчивые выражения, порядок слов и отличия от перевода."""
import json
import sqlite3
import uuid

from reader import language, library


def get(con: sqlite3.Connection, book_id: int, n: int) -> sqlite3.Row | None:
    return con.execute("select * from analysis where book_id = ? and sentence_n = ?", (book_id, n)).fetchone()


def request(con: sqlite3.Connection, queue: "language.Language", book_id: int, n: int, again: bool = False) -> sqlite3.Row:
    """Открывает разбор. Запрос уходит, если разбора ещё нет или читатель просит новый."""
    library.chapter_of(con, book_id, n)
    attempt = uuid.uuid4().hex
    with con:
        started = con.execute("""insert into analysis(book_id, sentence_n, state, attempt) values (?, ?, 'готовится', ?)
                                 on conflict do update set state = 'готовится', attempt = excluded.attempt
                                 where ? and state != 'готовится'""", (book_id, n, attempt, again)).rowcount
    if started:
        queue.submit(run, book_id, n, attempt)
    return get(con, book_id, n)


def run(con: sqlite3.Connection, model: "language.Model", book_id: int, n: int, attempt: str) -> None:
    """attempt отличает этот запрос от следующего: правка пары могла удалить разбор, пока модель отвечала."""
    mine = "where book_id = ? and sentence_n = ? and attempt = ? and state = 'готовится'"
    try:
        found = model.analyse(language.context_of(con, book_id, n))
    except (language.Silent, library.NotFound) as error:
        language.log.warning("разбор не получен: %s", error)
        with con:
            con.execute(f"update analysis set state = 'ошибка' {mine}", (book_id, n, attempt))
        return
    with con:
        con.execute(f"update analysis set state = 'готов', literal = ?, idioms = ?, word_order = ?, differences = ? {mine}",
                    (found.literal, json.dumps(found.idioms, ensure_ascii=False), found.word_order, found.differences, book_id, n, attempt))
