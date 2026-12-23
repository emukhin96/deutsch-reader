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
