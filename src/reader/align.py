"""Пары: какие русские предложения передают немецкое предложение."""
import sqlite3
from dataclasses import dataclass
from typing import Protocol

from reader.library import Impossible, NotFound

SURE = 0.55  # с этой оценки сопоставление уверенное; уточняется на настоящей книге


@dataclass
class Draft:
    de_from: int
    de_to: int
    ru_from: int | None
    ru_to: int | None
    score: float
    state: str


class Engine(Protocol):
    def beads(self, de: list[str], ru: list[str]) -> list[tuple[list[int], list[int]]]: ...

    def similarities(self, pairs: list[tuple[str, str]]) -> list[float]: ...


class BertalignEngine:
    """Программа bertalign с моделью LaBSE. Работает на этом компьютере, тексты никуда не уходят."""

    def beads(self, de, ru):
        from bertalign import Bertalign

        return Bertalign("\n".join(de), "\n".join(ru), is_split=True).align_sents()

    def similarities(self, pairs):
        from bertalign.encoder import get_encoder

        model = get_encoder().model
        left, right = (model.encode([p[i] for p in pairs], normalize_embeddings=True) for i in (0, 1))
        return [float(a @ b) for a, b in zip(left, right)]


def make_pairs(de: list[str], ru: list[str], engine: Engine) -> list[Draft]:
    """Каждое немецкое предложение попадает ровно в одну пару. Лишний русский текст остаётся без пары."""
    drafts, expected = [], 0
    for left, right in engine.beads(de, ru):
        if not left:
            continue
        drafts += [Draft(n + 1, n + 1, None, None, 0, "сомнительная") for n in range(expected, left[0])]
        ends = (int(right[0]) + 1, int(right[-1]) + 1) if right else (None, None)
        drafts.append(Draft(int(left[0]) + 1, int(left[-1]) + 1, *ends, 0, "сомнительная"))
        expected = left[-1] + 1
    drafts += [Draft(n + 1, n + 1, None, None, 0, "сомнительная") for n in range(expected, len(de))]

    found = [d for d in drafts if d.ru_from]
    texts = [(" ".join(de[d.de_from - 1:d.de_to]), " ".join(ru[d.ru_from - 1:d.ru_to])) for d in found]
    for draft, score in zip(found, engine.similarities(texts) if texts else []):
        draft.score = score
        draft.state = "точная" if score >= SURE else "сомнительная"
    return drafts


# ---------------------------------------------------------------- правка читателем

def get_pair(con: sqlite3.Connection, pair_id: int) -> sqlite3.Row:
    row = con.execute("select * from pair where id = ?", (pair_id,)).fetchone()
    if not row:
        raise NotFound
    return row


def confirm(con: sqlite3.Connection, pair_id: int) -> None:
    get_pair(con, pair_id)
    with con:
        if not con.execute("update pair set state = 'точная' where id = ? and state = 'сомнительная'", (pair_id,)).rowcount:
            raise Impossible("Подтвердить можно только сомнительную пару.")


def _neighbours(con, pair) -> tuple[sqlite3.Row | None, sqlite3.Row | None]:
    """Ближайшие пары слева и справа, у которых есть русские предложения."""
    find = "select * from pair where book_id = ? and ru_from is not null and de_from {} ? order by de_from {} limit 1"
    return tuple(con.execute(find.format(*how), (pair["book_id"], pair["de_from"])).fetchone() for how in (("<", "desc"), (">", "asc")))


def _limits(con, pair) -> tuple[int, int]:
    before, after = _neighbours(con, pair)
    last = con.execute("select max(n) from ru_sentence where book_id = ?", (pair["book_id"],)).fetchone()[0] or 0
    return (before["ru_from"] if before else 1), (after["ru_to"] if after else last)


def choices(con: sqlite3.Connection, pair_id: int) -> list[sqlite3.Row]:
    """Русские предложения, которые можно отнести к этой паре: свои и соседние."""
    pair = get_pair(con, pair_id)
    low, high = _limits(con, pair)
    if pair["ru_from"]:  # длинное предисловие без пары не заполняет весь экран
        low, high = max(low, pair["ru_from"] - 5), min(high, pair["ru_to"] + 5)
    return con.execute("select n, text from ru_sentence where book_id = ? and n between ? and ? order by n",
                       (pair["book_id"], low, high)).fetchall()


def move_boundary(con: sqlite3.Connection, pair_id: int, ru_from: int, ru_to: int) -> None:
    """Соседняя пара отдаёт выбранные предложения и получает те, от которых читатель отказался."""
    with con:
        con.execute("begin immediate")
        pair = get_pair(con, pair_id)
        before, after = _neighbours(con, pair)
        low, high = _limits(con, pair)
        if not low <= ru_from <= ru_to <= high:
            raise Impossible("Выберите соседние русские предложения.")
        new = {pair_id: (ru_from, ru_to)}
        if before:
            end = ru_from - 1 if ru_from <= before["ru_to"] or before["ru_to"] + 1 == pair["ru_from"] else before["ru_to"]
            new[before["id"]] = (before["ru_from"], end)
        if after:
            start = ru_to + 1 if ru_to >= after["ru_from"] or after["ru_from"] - 1 == pair["ru_to"] else after["ru_from"]
            new[after["id"]] = (start, after["ru_to"])
        for old in (before, pair, after):
            if old and new[old["id"]] != (old["ru_from"], old["ru_to"]):
                start, end = new[old["id"]]
                con.execute("update pair set ru_from = ?, ru_to = ?, state = 'исправленная' where id = ?",
                            (start, end, old["id"]) if start <= end else (None, None, old["id"]))
