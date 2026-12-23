import pytest

from reader import db, library, places
from reader.library import NotFound
from reader.worker import Worker
from tests.fakes import FakeEngine


@pytest.fixture
def book(con, tmp_path):
    (tmp_path / "a.txt").write_text("I\n\nEins. Zwei. Drei.\n\nII\n\nVier. Fünf.", encoding="utf-8")
    book_id = library.add_book(con, tmp_path / "a.txt", "a.txt")
    Worker(db.connect, FakeEngine()).run_once()
    for name in ("iPhone", "Kindle"):
        con.execute("insert into device(name, kind, token_hash, seen_at) values (?, 'phone', ?, 0)", (name, name))
    con.commit()
    return book_id


def test_s80_first_open(con, book):
    place = places.open_place(con, book)
    assert (place.sentence, place.chapter, place.version) == (1, 1, 1)
    assert places.open_place(con, book) == place


def test_s81_s83_save(con, book):
    base = places.open_place(con, book).version
    result = places.save_place(con, book, 4, base, 1)
    assert result.saved and (result.place.sentence, result.place.chapter, result.place.version) == (4, 2, 2)
    assert result.place.device == "iPhone"
    assert places.open_place(con, book).sentence == 4


def test_s85_old_kindle_does_not_overwrite(con, book):
    base = places.open_place(con, book).version
    places.save_place(con, book, 5, base, 1)
    late = places.save_place(con, book, 2, base, 2)
    assert not late.saved
    assert (late.place.sentence, late.place.device) == (5, "iPhone")
    assert places.open_place(con, book).sentence == 5


def test_s97_moving_back_is_allowed(con, book):
    v = places.save_place(con, book, 5, places.open_place(con, book).version, 1).place.version
    assert places.save_place(con, book, 2, v, 1).place.sentence == 2


def test_s87_delete_book(con, book):
    places.open_place(con, book)
    library.delete_book(con, book)
    with pytest.raises(NotFound):
        places.open_place(con, book)


@pytest.mark.parametrize("sentence", [0, 6, -1])
def test_sentence_outside_book(con, book, sentence):
    base = places.open_place(con, book).version
    with pytest.raises(NotFound):
        places.save_place(con, book, sentence, base, 1)


def test_removed_device_keeps_place(con, book):
    places.save_place(con, book, 4, places.open_place(con, book).version, 1)
    con.execute("delete from device")
    con.commit()
    place = places.open_place(con, book)
    assert (place.sentence, place.device) == (4, None)
