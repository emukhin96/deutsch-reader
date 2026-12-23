import re

import pytest

from reader import align, db, library
from reader.align import make_pairs
from reader.worker import Worker
from tests.fakes import FakeEngine

DE = ["Eins.", "Zwei.", "Drei."]
RU = ["Один.", "Два.", "Три."]


def short(drafts):
    return [(d.de_from, d.de_to, d.ru_from, d.ru_to, d.state) for d in drafts]


def test_s30_sure():
    assert short(make_pairs(DE, RU, FakeEngine())) == [(n, n, n, n, "точная") for n in (1, 2, 3)]


def test_s31_unsure():
    drafts = make_pairs(DE, RU, FakeEngine(scores=[0.9, align.SURE - 0.01, 0.9]))
    assert [d.state for d in drafts] == ["точная", "сомнительная", "точная"]


def test_s32_missing_sentence():
    drafts = make_pairs(DE, RU[:2], FakeEngine(beads=[([0], [0]), ([1], []), ([2], [1])]))
    assert short(drafts)[1] == (2, 2, None, None, "сомнительная")


def test_foreword_leaves_other_pairs_in_place():
    ru = ["Предисловие.", "О переводе.", *RU]
    beads = [([], [0]), ([], [1]), ([0], [2]), ([1], [3]), ([2], [4])]
    assert short(make_pairs(DE, ru, FakeEngine(beads=beads))) == [
        (1, 1, 3, 3, "точная"), (2, 2, 4, 4, "точная"), (3, 3, 5, 5, "точная")]


def test_two_german_one_russian():
    drafts = make_pairs(DE, RU[:2], FakeEngine(beads=[([0, 1], [0]), ([2], [1])]))
    assert short(drafts) == [(1, 2, 1, 1, "точная"), (3, 3, 2, 2, "точная")]


def test_every_german_sentence_has_one_pair():
    drafts = make_pairs(DE, RU, FakeEngine(beads=[([1], [1])]))
    covered = [n for d in drafts for n in range(d.de_from, d.de_to + 1)]
    assert covered == [1, 2, 3]


@pytest.fixture
def pairs(con, tmp_path):
    """Книга из четырёх предложений, у третьего нет перевода."""
    (tmp_path / "a.txt").write_text("Eins. Zwei. Drei. Vier.", encoding="utf-8")
    (tmp_path / "r.txt").write_text("Один. Один ещё. Два. Четыре.", encoding="utf-8")
    book_id = library.add_book(con, tmp_path / "a.txt", "a.txt")
    library.add_translation(con, book_id, tmp_path / "r.txt", "r.txt")
    worker = Worker(db.connect, FakeEngine(beads=[([0], [0, 1]), ([1], [2]), ([2], []), ([3], [3])], scores=[0.9, 0.1, 0.9]))
    worker.run_once()
    worker.run_once()

    def read():
        return [(r["ru_from"], r["ru_to"], r["state"]) for r in con.execute("select * from pair order by de_from")]

    read.ids = [r["id"] for r in con.execute("select id from pair order by de_from")]
    assert read() == [(1, 2, "точная"), (3, 3, "сомнительная"), (None, None, "сомнительная"), (4, 4, "точная")]
    return read


def test_s33_neighbour_gives_sentence(con, pairs):
    align.move_boundary(con, pairs.ids[1], 2, 3)
    assert pairs()[:2] == [(1, 1, "исправленная"), (2, 3, "исправленная")]


def test_s33_neighbour_receives_sentence(con, pairs):
    align.move_boundary(con, pairs.ids[0], 1, 1)
    assert pairs()[:2] == [(1, 1, "исправленная"), (2, 3, "исправленная")]


def test_s33_missing_translation_takes_from_neighbour(con, pairs):
    align.move_boundary(con, pairs.ids[2], 4, 4)
    assert pairs()[2:] == [(4, 4, "исправленная"), (None, None, "исправленная")]


@pytest.mark.parametrize("ru_from, ru_to", [(1, 4), (3, 5), (0, 1), (3, 2), (3, 4)])
def test_s33_cannot_cross_neighbours(con, pairs, ru_from, ru_to):
    before = pairs()
    with pytest.raises(library.Impossible):
        align.move_boundary(con, pairs.ids[0], ru_from, ru_to)
    assert pairs() == before


def test_choices_are_own_and_neighbour_sentences(con, pairs):
    assert [r["n"] for r in align.choices(con, pairs.ids[0])] == [1, 2, 3]
    assert [r["n"] for r in align.choices(con, pairs.ids[2])] == [3, 4]


def test_s37_neighbours_become_one_pair(con, pairs):
    align.merge(con, pairs.ids[1], pairs.ids[2])
    rows = [tuple(r) for r in con.execute("select de_from, de_to, ru_from, ru_to, state from pair order by de_from")]
    assert rows == [(1, 1, 1, 2, "точная"), (2, 3, 3, 3, "исправленная"), (4, 4, 4, 4, "точная")]


def test_s37_only_neighbours_can_be_joined(con, pairs):
    before = pairs()
    with pytest.raises(library.Impossible):
        align.merge(con, pairs.ids[2], pairs.ids[1])
    assert pairs() == before


def test_s34_confirm(con, pairs):
    align.confirm(con, pairs.ids[1])
    assert pairs()[1] == (3, 3, "точная")


def test_s35_confirm_sure_pair_is_error(con, pairs):
    with pytest.raises(library.Impossible):
        align.confirm(con, pairs.ids[0])


@pytest.mark.model
def test_real_model_on_kafka():
    from reader.importer import split_sentences
    from tests import books
    de = [s for _, ps in books.DE for p in ps for s in split_sentences(p, "de")]
    ru = [s for _, ps in books.RU for p in ps for s in split_sentences(p, "ru")]
    assert [(d.de_from, d.ru_from) for d in make_pairs(de, ru, align.BertalignEngine())] == [(1, 1), (2, 2), (3, 3), (4, 4)]


def test_s33_rest_of_neighbour_is_not_lost(con, tmp_path):
    """Третье предложение без перевода берёт середину соседней пары. Конец соседней пары переходит дальше."""
    (tmp_path / "a.txt").write_text("Eins. Zwei. Drei.", encoding="utf-8")
    (tmp_path / "r.txt").write_text("Один. Один ещё. Один снова. Три.", encoding="utf-8")
    book_id = library.add_book(con, tmp_path / "a.txt", "a.txt")
    library.add_translation(con, book_id, tmp_path / "r.txt", "r.txt")
    worker = Worker(db.connect, FakeEngine(beads=[([0], [0, 1, 2]), ([1], []), ([2], [3])]))
    worker.run_once(), worker.run_once()
    ids = [r["id"] for r in con.execute("select id from pair order by de_from")]
    read = lambda: [(r["ru_from"], r["ru_to"]) for r in con.execute("select * from pair order by de_from")]
    align.move_boundary(con, ids[1], 2, 2)
    assert read() == [(1, 1), (2, 2), (3, 4)]


def test_s33_refuses_to_lose_sentence_at_the_end(con, tmp_path):
    (tmp_path / "a.txt").write_text("Eins. Zwei.", encoding="utf-8")
    (tmp_path / "r.txt").write_text("Один. Один ещё. Один снова.", encoding="utf-8")
    book_id = library.add_book(con, tmp_path / "a.txt", "a.txt")
    library.add_translation(con, book_id, tmp_path / "r.txt", "r.txt")
    worker = Worker(db.connect, FakeEngine(beads=[([0], [0, 1, 2]), ([1], [])]))
    worker.run_once(), worker.run_once()
    last = con.execute("select id from pair where de_from = 2").fetchone()[0]
    with pytest.raises(library.Impossible, match="до конца"):
        align.move_boundary(con, last, 2, 2)


def diagonal(count, shift, step=3):
    return [(i, i + shift) for i in range(0, count, step)]


@pytest.mark.parametrize("matches, de, ru, expected", [
    (diagonal(3000, 400), 3000, 3400, (0, 3000, 390, 3400)),                              # предисловие переводчика
    ([(2, 40), *diagonal(3000, 400)[2:]], 3000, 3400, (0, 3000, 384, 3400)),              # случайное сходство с предисловием
    (diagonal(3000, 0), 3000, 3500, (0, 3000, 0, 3012)),                                   # послесловие в переводе
    ([(i + 300, i) for i in range(0, 900, 3)], 1200, 900, (290, 1200, 0, 900)),            # предисловие в немецкой книге
    ([(1, 5), (7, 2)], 10, 12, (0, 10, 0, 12)),                                            # опоры нет, текст целиком
])
def test_common_part(matches, de, ru, expected):
    assert align.common_part(matches, de, ru) == expected


@pytest.mark.model
def test_long_foreword_with_real_alignment(monkeypatch):
    """Настоящее сопоставление, но векторы предложений случайные: у перевода они близки к оригиналу."""
    import bertalign
    import numpy as np

    rng = np.random.default_rng(1)
    unit = lambda v: v / np.linalg.norm(v, axis=-1, keepdims=True)
    size, foreword = 1500, 400
    de = unit(rng.normal(size=(size, 64)))
    ru = unit(np.vstack([rng.normal(size=(foreword, 64)), de + 0.05 * rng.normal(size=(size, 64))]))

    class Encoder(bertalign.aligner.Encoder):
        model_name = "stub"

        def __init__(self): ...

        def transform(self, sents, num_overlaps):
            base = de if len(sents) == size else ru
            layers = [unit(sum(np.vstack([np.zeros((k, 64)), base[:len(base) - k]]) for k in range(n + 1))) for n in range(num_overlaps)]
            return np.array(layers, dtype=np.float32), np.array([np.full(len(base), 20 * (n + 1)) for n in range(num_overlaps)])

    monkeypatch.setattr(bertalign.aligner, "get_encoder", lambda *a, **k: Encoder())
    monkeypatch.setattr(bertalign.aligner, "detect_lang", lambda text: "de")
    beads = align.BertalignEngine().beads([f"s{i}" for i in range(size)], [f"r{i}" for i in range(foreword + size)])
    wrong = [b for b in beads if b[0] and [j - foreword for j in b[1]] != b[0]]
    assert len(wrong) <= 1  # первая пара может взять последнее предложение предисловия


def test_downloaded_model_needs_no_network(monkeypatch, tmp_path):
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    model = tmp_path / "hub/models--sentence-transformers--LaBSE"
    assert not align.model_downloaded()
    (model / "snapshots/abc").mkdir(parents=True)
    (model / "snapshots/abc/model.safetensors").touch()
    assert align.model_downloaded()
    (model / "blobs").mkdir()
    (model / "blobs/x.incomplete").touch()
    assert not align.model_downloaded()


class Overlap(FakeEngine):
    """Сходство: доля общих номеров в текстах."""

    def similarities(self, pairs):
        words = [[set(re.findall(r"\d+", t)) for t in p] for p in pairs]
        return [len(a & b) / max(len(a | b), 1) for a, b in words]


def test_end_of_foreword_is_cut_from_first_pair():
    de, ru = ["1.", "2.", "3."], ["70.", "71.", "72.", "1.", "2.", "3.", "80."]
    drafts = make_pairs(de, ru, Overlap(beads=[([], [0]), ([0], [1, 2, 3]), ([1], [4]), ([2], [5, 6])]))
    assert [(d.ru_from, d.ru_to, d.state) for d in drafts] == [(4, 4, "точная"), (5, 5, "точная"), (6, 6, "точная")]


def test_first_pair_keeps_second_sentence():
    drafts = make_pairs(["1 2.", "3."], ["1.", "2.", "3."], Overlap(beads=[([0], [0, 1]), ([1], [2])]))
    assert (drafts[0].ru_from, drafts[0].ru_to) == (1, 2)
