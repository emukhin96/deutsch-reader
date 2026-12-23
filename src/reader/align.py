"""Пары: какие русские предложения передают немецкое предложение."""
import os
import sqlite3
from bisect import bisect_left
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from reader.library import Impossible, NotFound

SURE = 0.45  # с этой оценки сопоставление уверенное; проверено на 110 парах одного романа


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
        if model_downloaded():  # иначе загрузчик при каждой подготовке ищет новую версию модели в сети
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
        from bertalign import Bertalign

        text = Bertalign("\n".join(de), "\n".join(ru), is_split=True)
        first, last, ru_first, ru_last = common_part(_mutual_matches(text.src_vecs[0], text.tgt_vecs[0]), len(de), len(ru))
        text.src_vecs, text.src_lens = text.src_vecs[:, first:last], text.src_lens[:, first:last]
        text.tgt_vecs, text.tgt_lens = text.tgt_vecs[:, ru_first:ru_last], text.tgt_lens[:, ru_first:ru_last]
        text.src_num, text.tgt_num = last - first, ru_last - ru_first
        return [([i + first for i in left], [j + ru_first for j in right]) for left, right in text.align_sents()]

    def similarities(self, pairs):
        from bertalign.encoder import get_encoder

        model = get_encoder().model
        left, right = (model.encode([p[i] for p in pairs], normalize_embeddings=True) for i in (0, 1))
        return [float(a @ b) for a, b in zip(left, right)]


def model_downloaded() -> bool:
    home = Path(os.environ.get("HF_HOME") or Path.home() / ".cache/huggingface")
    model = home / "hub/models--sentence-transformers--LaBSE"
    return any(model.glob("snapshots/*/model.safetensors")) and not any(model.glob("blobs/*.incomplete"))


def _mutual_matches(de, ru) -> list[tuple[int, int]]:
    """Предложения, которые ближе всего друг к другу в обе стороны. Остаётся более похожая половина."""
    import numpy as np

    de, ru = (v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9) for v in (de, ru))
    best_ru, best_de = np.zeros(len(de), int), np.zeros(len(ru), int)
    score_de = np.full(len(ru), -np.inf)
    score_ru = np.zeros(len(de))
    for start in range(0, len(de), 1024):  # вся таблица сходства большого романа не поместится в память
        table = de[start:start + 1024] @ ru.T
        best_ru[start:start + 1024], score_ru[start:start + 1024] = table.argmax(1), table.max(1)
        better = table.max(0) > score_de
        best_de[better], score_de[better] = start + table.argmax(0)[better], table.max(0)[better]
    mutual = [i for i in range(len(de)) if best_de[best_ru[i]] == i]
    if not mutual:
        return []
    enough = np.median(score_ru[mutual])
    return [(i, int(best_ru[i])) for i in mutual if score_ru[i] >= enough]


SPARE = 10  # столько лишних предложений остаётся на краю, bertalign отбрасывает их сам


def common_part(matches: list[tuple[int, int]], de: int, ru: int) -> tuple[int, int, int, int]:
    """Границы общей части двух текстов: предисловие или послесловие есть только в одном из них.

    bertalign ищет пару недалеко от диагонали, поэтому длинное предисловие сбивает начало книги."""
    chain = _longest_rise(matches)
    start = next((p for k, p in enumerate(chain) if _supported(p, chain[k + 1:k + 7])), None)
    end = next((chain[k] for k in range(len(chain) - 1, -1, -1) if _supported(chain[k], chain[max(0, k - 6):k])), None)
    if not start or not end or start >= end:
        return 0, de, 0, ru
    (i, j), (after_i, after_j) = start, (de - 1 - end[0], ru - 1 - end[1])
    return (max(0, i - 2 * j - SPARE), min(de, end[0] + 1 + 2 * after_j + SPARE),
            max(0, j - 2 * i - SPARE), min(ru, end[1] + 1 + 2 * after_i + SPARE))


def _supported(point: tuple[int, int], near: list[tuple[int, int]]) -> bool:
    """Рядом идут другие совпадения примерно с тем же шагом: значит, это не случайное сходство."""
    steps = [(abs(i - point[0]), abs(j - point[1])) for i, j in near]
    return sum(abs(a - b) <= max(5, a / 2) for a, b in steps) >= 4


def _longest_rise(matches: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Самая длинная цепочка совпадений, в которой оба текста идут вперёд."""
    ends: list[int] = []
    last: list[int] = []
    before: list[int] = []
    for n, (_, j) in enumerate(matches):
        at = bisect_left(ends, j)
        before.append(last[at - 1] if at else -1)
        ends[at:at + 1], last[at:at + 1] = [j], [n]
    chain, n = [], last[-1] if last else -1
    while n >= 0:
        chain.append(matches[n])
        n = before[n]
    return chain[::-1]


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
    if found:
        _cut_edge(found[0], de, ru, engine, first=True)
        _cut_edge(found[-1], de, ru, engine, first=False)
    texts = [(" ".join(de[d.de_from - 1:d.de_to]), " ".join(ru[d.ru_from - 1:d.ru_to])) for d in found]
    for draft, score in zip(found, engine.similarities(texts) if texts else []):
        draft.score = score
        draft.state = "точная" if score >= SURE else "сомнительная"
    return drafts


def _cut_edge(draft: Draft, de: list[str], ru: list[str], engine: Engine, first: bool) -> None:
    """К первой паре прилипает конец предисловия, к последней начало послесловия. Без них сходство заметно выше."""
    german = " ".join(de[draft.de_from - 1:draft.de_to])
    spans = [(draft.ru_from, draft.ru_to)]
    spans += [(n, draft.ru_to) if first else (draft.ru_from, n) for n in range(draft.ru_from, draft.ru_to + 1)][1 if first else 0:None if first else -1]
    if len(spans) == 1:
        return
    scores = engine.similarities([(german, " ".join(ru[a - 1:b])) for a, b in spans])
    best = max(range(len(scores)), key=scores.__getitem__)
    if scores[best] > scores[0] + 0.1:
        draft.ru_from, draft.ru_to = spans[best]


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


def merge(con: sqlite3.Connection, first_id: int, last_id: int) -> None:
    """Соединяет соседние пары от первой до последней: границы между ними переводчик не сохранил."""
    first, last = get_pair(con, first_id), get_pair(con, last_id)
    if first["book_id"] != last["book_id"] or first["de_from"] >= last["de_from"]:
        raise Impossible("Соединить можно только соседние пары одной книги.")
    inside = (first["book_id"], first["de_from"], last["de_from"])
    with con:
        ru = con.execute("select min(ru_from), max(ru_to) from pair where book_id = ? and de_from between ? and ?", inside).fetchone()
        con.execute("delete from pair where book_id = ? and de_from between ? and ? and id != ?", (*inside, first_id))
        con.execute("update pair set de_to = ?, ru_from = ?, ru_to = ?, state = 'исправленная' where id = ?", (last["de_to"], *ru, first_id))


def doubtful(con: sqlite3.Connection) -> list[dict]:
    """Пары, которые ждут проверки, вместе с соседними."""
    german = "(select group_concat(text, ' ') from (select text from sentence s where s.book_id = p.book_id and s.n between p.de_from and p.de_to order by s.n)) de"
    russian = "(select group_concat(text, ' ') from (select text from ru_sentence r where r.book_id = p.book_id and r.n between p.ru_from and p.ru_to order by r.n)) ru"
    rows = [dict(r) for r in con.execute(f"select p.*, {german}, {russian} from pair p order by p.book_id, p.de_from")]

    def side(row, other):
        return {k: other[k] for k in ("de", "ru")} if other and other["book_id"] == row["book_id"] else None

    around = zip([None, *rows], rows, [*rows[1:], None])
    return [{**row, "before": side(row, a), "after": side(row, b)} for a, row, b in around if row["state"] == "сомнительная"]


def apply_decisions(con: sqlite3.Connection, decisions: list[dict]) -> None:
    """Решения проверки пар: ok и missing подтверждают, fix меняет границы, merge соединяет пару с соседними до пары to."""
    for d in decisions:
        if d["verdict"] in ("ok", "missing"):
            if get_pair(con, d["id"])["state"] == "сомнительная":  # соседняя правка могла уже исправить пару
                confirm(con, d["id"])
        elif d["verdict"] == "fix":
            move_boundary(con, d["id"], d["ru_from"], d["ru_to"])
        elif d["verdict"] == "merge":
            merge(con, d["id"], d["to"])
        else:
            raise Impossible(f"Неизвестное решение «{d['verdict']}».")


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
        # Остаток соседней пары, которую разрезал выбор, переходит паре с другой стороны.
        rest_after, rest_before = before and ru_to < before["ru_to"], after and ru_from > after["ru_from"]
        if (rest_after and not after) or (rest_before and not before):
            raise Impossible("Отметьте русские предложения до конца, иначе часть перевода пропадёт.")
        new = {pair_id: (ru_from, ru_to)}
        if before:
            end = ru_from - 1 if ru_from <= before["ru_to"] or before["ru_to"] + 1 == pair["ru_from"] or rest_before else before["ru_to"]
            new[before["id"]] = (before["ru_from"], end)
        if after:
            start = ru_to + 1 if ru_to >= after["ru_from"] or after["ru_from"] - 1 == pair["ru_to"] or rest_after else after["ru_from"]
            new[after["id"]] = (start, after["ru_to"])
        for old in (before, pair, after):
            if old and new[old["id"]] != (old["ru_from"], old["ru_to"]):
                start, end = new[old["id"]]
                con.execute("update pair set ru_from = ?, ru_to = ?, state = 'исправленная' where id = ?",
                            (start, end, old["id"]) if start <= end else (None, None, old["id"]))
