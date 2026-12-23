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
