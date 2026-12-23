import pytest

from reader import db


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("READER_DATA", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def con(data):
    c = db.connect()
    yield c
    c.close()
