from reader import db

TABLES = {"book", "material", "chapter", "sentence", "ru_sentence", "pair", "device", "login_code", "place"}


def test_schema_is_created_once(tmp_path):
    first = db.connect(tmp_path / "r.db")
    first.execute("insert into book(title, author, state) values ('Die Verwandlung', '', 'недоступна')")
    first.commit()
    first.close()
    con = db.connect(tmp_path / "r.db")
    names = {r["name"] for r in con.execute("select name from sqlite_master where type = 'table'")}
    assert TABLES <= names
    assert con.execute("select count(*) from book").fetchone()[0] == 1
    con.close()


def test_book_delete_cascades(con):
    con.execute("insert into book(id, title, author, state) values (1, 'B', '', 'доступна')")
    con.execute("insert into chapter(id, book_id, n, title) values (1, 1, 1, 'I')")
    con.execute("insert into sentence values (1, 1, 1, 1, 'Es war kein Traum.')")
    con.execute("insert into ru_sentence values (1, 1, 'Это был не сон.')")
    con.execute("insert into pair(book_id, de_from, de_to, ru_from, ru_to, state, score) values (1, 1, 1, 1, 1, 'точная', 1)")
    con.execute("insert into place(book_id, sentence_n, version, updated_at) values (1, 1, 1, 0)")
    con.execute("insert into material(book_id, kind, state, sha256, path, queued_at) values (1, 'de', 'готов', 'x', 'p', 1)")
    con.execute("delete from book where id = 1")
    for table in ("chapter", "sentence", "ru_sentence", "pair", "place", "material"):
        assert con.execute(f"select count(*) from {table}").fetchone()[0] == 0, table
