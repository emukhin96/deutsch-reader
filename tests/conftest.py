import pytest

from reader import db, library
from reader.language import Language
from reader.worker import Worker
from tests import books
from tests.fakes import FakeEngine, FakeModel


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("READER_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def con(data):
    c = db.connect()
    yield c
    c.close()


@pytest.fixture
def model():
    return FakeModel()


@pytest.fixture
def language(con, model):
    """Очередь без потоков: тест сам отвечает на запросы через answer()."""
    queue = Language(db.connect, model)

    def answer():
        while queue.run_once():
            pass

    queue.answer = answer
    return queue


@pytest.fixture
def small_book(con, tmp_path):
    """Предложения: 1 длинное, 2 »Was ist …«, 3 «Es war kein Traum.», 4 вторая глава. У предложения 2 нет перевода."""
    book_id = library.add_book(con, books.epub(tmp_path / "small.epub", books.DE), "small.epub")
    library.add_translation(con, book_id, books.epub(tmp_path / "small-ru.epub", books.RU, lang="ru"), "small-ru.epub")
    worker = Worker(db.connect, FakeEngine([([0], [0]), ([1], []), ([2], [2]), ([3], [3])], [0.9] * 3))
    while worker.run_once():
        pass
    return book_id
