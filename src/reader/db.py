"""База читалки: один файл SQLite в папке данных."""
import os
import sqlite3
from pathlib import Path

SCHEMA = """
create table if not exists book(
    id integer primary key autoincrement,
    title text not null,
    author text not null,
    state text not null check(state in ('недоступна', 'доступна')));
create table if not exists material(
    id integer primary key autoincrement,
    book_id integer not null references book(id) on delete cascade,
    kind text not null check(kind in ('de', 'ru')),
    state text not null check(state in ('ожидает', 'готовится', 'готов', 'ошибка')),
    progress integer not null default 0,
    error text,
    sha256 text not null unique,
    path text not null,
    queued_at integer not null,
    unique(book_id, kind));
create table if not exists chapter(
    id integer primary key autoincrement,
    book_id integer not null references book(id) on delete cascade,
    n integer not null,
    title text not null,
    unique(book_id, n));
create table if not exists sentence(
    book_id integer not null references book(id) on delete cascade,
    n integer not null,
    chapter_id integer not null references chapter(id) on delete cascade,
    paragraph integer not null,
    text text not null,
    primary key(book_id, n));
create table if not exists ru_sentence(
    book_id integer not null references book(id) on delete cascade,
    n integer not null,
    text text not null,
    primary key(book_id, n));
create table if not exists pair(
    id integer primary key autoincrement,
    book_id integer not null references book(id) on delete cascade,
    de_from integer not null,
    de_to integer not null,
    ru_from integer,
    ru_to integer,
    state text not null check(state in ('точная', 'сомнительная', 'исправленная')),
    score real not null);
create index if not exists pair_by_sentence on pair(book_id, de_from);
create table if not exists device(
    id integer primary key autoincrement,
    name text not null,
    kind text not null check(kind in ('phone', 'kindle', 'computer')),
    token_hash text not null unique,
    seen_at real not null);
create table if not exists login_code(
    code_hash text not null,
    expires_at real not null,
    attempts integer not null default 0);
create table if not exists place(
    book_id integer primary key references book(id) on delete cascade,
    sentence_n integer not null,
    version integer not null,
    device_id integer references device(id) on delete set null,
    updated_at real not null);
create table if not exists setting(
    key text primary key,
    value text not null);

create table if not exists lookup(
    id integer primary key autoincrement,
    book_id integer not null references book(id) on delete cascade,
    sentence_n integer not null,
    text text not null,
    state text not null check(state in ('готовится', 'готов', 'ошибка')),
    headword text not null default '',
    here text not null default '',
    meaning text not null default '',
    note text not null default '',
    unique(book_id, sentence_n, text));
create table if not exists analysis(
    book_id integer not null references book(id) on delete cascade,
    sentence_n integer not null,
    state text not null check(state in ('готовится', 'готов', 'ошибка')),
    attempt text not null,
    literal text not null default '',
    idioms text not null default '[]',
    word_order text not null default '',
    differences text not null default '',
    primary key(book_id, sentence_n));
create trigger if not exists analysis_pair_added after insert on pair begin
    delete from analysis where book_id = new.book_id and sentence_n between new.de_from and new.de_to;
end;
create trigger if not exists analysis_pair_deleted after delete on pair begin
    delete from analysis where book_id = old.book_id and sentence_n between old.de_from and old.de_to;
end;
create trigger if not exists analysis_pair_changed after update of de_from, de_to, ru_from, ru_to on pair begin
    delete from analysis where book_id = new.book_id
        and sentence_n between min(old.de_from, new.de_from) and max(old.de_to, new.de_to);
end;

-- met: как слово стоит в тексте, de: начальная форма с артиклем
create table if not exists entry(
    id integer primary key autoincrement,
    kind text not null check(kind in ('слово', 'фраза', 'предложение')),
    state text not null check(state in ('без перевода', 'сохранена')),
    met text not null,
    de text not null,
    ru text not null default '',
    note text not null default '',
    example text not null default '',
    source text not null default '',
    origin text not null check(origin in ('book', 'film')),
    book_id integer references book(id) on delete set null,
    sentence_n integer,
    try_at real not null default 0,
    unique(book_id, sentence_n, met));
create table if not exists film_line(digest text primary key);
create table if not exists bookmark(
    id integer primary key autoincrement,
    book_id integer not null references book(id) on delete cascade,
    de_from integer not null,
    de_to integer not null,
    state text not null check(state in ('к повторению', 'освоена')),
    unique(book_id, de_from, de_to));
"""


def data_dir() -> Path:
    default = Path.home() / "Library/Application Support/deutsch-reader"
    path = Path(os.environ.get("READER_DATA") or default)
    path.mkdir(parents=True, exist_ok=True)
    return path


def connect(path: Path | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(path or data_dir() / "reader.db", timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("pragma foreign_keys = on")
    con.execute("pragma journal_mode = wal")
    con.executescript(SCHEMA)
    return con


def setting(con: sqlite3.Connection, key: str) -> str | None:
    row = con.execute("select value from setting where key = ?", (key,)).fetchone()
    return row["value"] if row else None
