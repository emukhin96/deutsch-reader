import pytest

from reader import bookmarks, library, places
from reader.bookmarks import LEARNED, REPEAT


@pytest.fixture
def mark(con, small_book):
    return bookmarks.save(con, small_book, 2, 3)[0]


def test_s130_s133_save(con, small_book, mark):
    row, = bookmarks.listing(con, small_book)
    assert (row["state"], row["chapter"], row["size"], row["text"][:4]) == (REPEAT, 1, 2, "»Was")


def test_s132_s134_same_passage(con, small_book, mark):
    row, created = bookmarks.save(con, small_book, 2, 3)
    assert not created and row["id"] == mark["id"]
    assert bookmarks.save(con, small_book, 2, 2)[1]


def test_s138_s139_s140_s141_learned_and_back(con, mark):
    with pytest.raises(library.Impossible):
        bookmarks.move(con, mark["id"], REPEAT)
    bookmarks.move(con, mark["id"], LEARNED)
    with pytest.raises(library.Impossible):
        bookmarks.move(con, mark["id"], LEARNED)
    bookmarks.move(con, mark["id"], REPEAT)
    assert bookmarks.get(con, mark["id"])["state"] == REPEAT


def test_s142_delete(con, small_book, mark):
    bookmarks.delete(con, mark["id"])
    assert bookmarks.listing(con, small_book) == []
    assert places.open_place(con, small_book).sentence == 1


def test_s143_book_deleted(con, small_book, mark):
    library.delete_book(con, small_book)
    assert con.execute("select count(*) from bookmark").fetchone()[0] == 0


@pytest.mark.parametrize("a, b", [(3, 2), (0, 1), (3, 99)])
def test_bad_passage(con, small_book, a, b):
    with pytest.raises(library.NotFound):
        bookmarks.save(con, small_book, a, b)
