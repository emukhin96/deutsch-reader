"""Подготовка материалов: один поток берёт их из очереди по порядку."""
import logging
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path

from reader import importer
from reader.align import Engine, make_pairs

log = logging.getLogger(__name__)

NEXT = """select m.*, b.title from material m join book b on b.id = m.book_id
          where m.state = 'ожидает' and (m.kind = 'de' or b.state = 'доступна') order by m.queued_at limit 1"""


class Worker:
    def __init__(self, con_factory: Callable[[], sqlite3.Connection], engine: Engine):
        self.con_factory, self.engine = con_factory, engine
        self.wake = threading.Event()

    def start(self) -> None:
        self.recover()
        threading.Thread(target=self._loop, name="preparation", daemon=True).start()

    def _loop(self) -> None:
        while True:
            self.wake.clear()
            try:
                while self.run_once():
                    pass
            except Exception:  # поток живёт, пока работает сервер
                log.exception("очередь подготовки остановилась, следующая попытка через минуту")
            self.wake.wait(60)

    def recover(self) -> None:
        """Подготовка, прерванная выключением сервера, начинается заново."""
        con = self.con_factory()
        with con:
            con.execute("update material set state = 'ожидает', progress = 0 where state = 'готовится'")
        con.close()

    def run_once(self) -> bool:
        con = self.con_factory()
        try:
            row = con.execute(NEXT).fetchone()
            if not row:
                return False
            self._progress(con, row, 10)
            try:
                (self._german if row["kind"] == "de" else self._russian)(con, row)
            except Exception as error:
                log.exception("не удалось подготовить материал %s", row["id"])
                with con:
                    con.execute("update material set state = 'ошибка', error = ? where id = ?", (_reason(error), row["id"]))
            return True
        finally:
            con.close()

    def _progress(self, con, row, percent: int) -> None:
        with con:
            con.execute("update material set state = 'готовится', progress = ? where id = ?", (percent, row["id"]))

    def _german(self, con, row) -> None:
        text = importer.read_book(Path(row["path"]), "de")
        with con:
            if not _finish(con, row):
                return
            n = paragraph = 0
            for number, chapter in enumerate(text.chapters, 1):
                chapter_id = con.execute("insert into chapter(book_id, n, title) values (?, ?, ?)",
                                         (row["book_id"], number, chapter.title)).lastrowid
                for sentences in chapter.paragraphs:
                    paragraph += 1
                    con.executemany("insert into sentence values (?, ?, ?, ?, ?)",
                                    [(row["book_id"], n + i, chapter_id, paragraph, s) for i, s in enumerate(sentences, 1)])
                    n += len(sentences)
            con.execute("update book set state = 'доступна' where id = ?", (row["book_id"],))

    def _russian(self, con, row) -> None:
        text = importer.read_book(Path(row["path"]), "ru")
        ru = [s for chapter in text.chapters for paragraph in chapter.paragraphs for s in paragraph]
        de = [r["text"] for r in con.execute("select text from sentence where book_id = ? order by n", (row["book_id"],))]
        self._progress(con, row, 30)
        pairs = make_pairs(de, ru, self.engine)
        with con:
            if not _finish(con, row):
                return
            con.executemany("insert into ru_sentence values (?, ?, ?)", [(row["book_id"], n, s) for n, s in enumerate(ru, 1)])
            con.executemany("insert into pair(book_id, de_from, de_to, ru_from, ru_to, state, score) values (?, ?, ?, ?, ?, ?, ?)",
                            [(row["book_id"], p.de_from, p.de_to, p.ru_from, p.ru_to, p.state, p.score) for p in pairs])


def _finish(con, row) -> bool:
    """False: читатель удалил материал, пока шла подготовка."""
    return bool(con.execute("update material set state = 'готов', progress = 100 where id = ?", (row["id"],)).rowcount)


def _reason(error: Exception) -> str:
    if isinstance(error, importer.Unreadable):
        return str(error)
    if isinstance(error, ModuleNotFoundError):
        return "На Mac mini нет программы сопоставления. Выполните там: uv sync --extra align"
    return "Подготовка остановилась. Повторите её, а при новой ошибке посмотрите журнал на Mac mini."
