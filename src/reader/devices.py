"""Вход устройств: код с Mac mini превращается в постоянный ключ устройства."""
import hashlib
import re
import secrets
import sqlite3

CODE_LIFE = 600  # секунд
ATTEMPTS = 5


class BadCode(Exception):
    """Код не подошёл. Текст видит читатель."""


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_code(con: sqlite3.Connection, now: float) -> str:
    """Новый код отменяет прежний."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    with con:
        con.execute("delete from login_code")
        con.execute("insert into login_code(code_hash, expires_at) values (?, ?)", (_hash(code), now + CODE_LIFE))
    return code


def login(con: sqlite3.Connection, code: str, user_agent: str, now: float, kindle: bool = False) -> str:
    with con:
        con.execute("begin immediate")
        row = con.execute("select * from login_code where expires_at >= ? and attempts < ?", (now, ATTEMPTS)).fetchone()
        right = row is not None and secrets.compare_digest(row["code_hash"], _hash(re.sub(r"\s", "", code)))
        if right:
            token = secrets.token_urlsafe(32)
            name, kind = ("Kindle", "kindle") if kindle else describe(user_agent)
            con.execute("delete from login_code")
            con.execute("insert into device(name, kind, token_hash, seen_at) values (?, ?, ?, ?)", (name, kind, _hash(token), now))
            return token
        con.execute("update login_code set attempts = attempts + 1")
    if row is None:
        raise BadCode("Код устарел. Получите новый на Mac mini и введите его.")
    raise BadCode("Код не подошёл. Проверьте его на Mac mini.")


def describe(user_agent: str) -> tuple[str, str]:
    if re.search(r"Kindle|Silk|X11; Linux (armv7l|aarch64)", user_agent):
        return "Kindle", "kindle"
    for mark, name, kind in (("iPhone", "iPhone", "phone"), ("iPad", "iPad", "computer"), ("Android", "Android", "phone"),
                             ("Macintosh", "Mac", "computer")):
        if mark in user_agent:
            return name, kind
    return "Компьютер", "computer"


def device_by_token(con: sqlite3.Connection, token: str) -> sqlite3.Row | None:
    return con.execute("select * from device where token_hash = ?", (_hash(token),)).fetchone()


def touch(con: sqlite3.Connection, device: sqlite3.Row, now: float) -> None:
    if now - device["seen_at"] > 3600:
        with con:
            con.execute("update device set seen_at = ? where id = ?", (now, device["id"]))


def remove(con: sqlite3.Connection, device_id: int) -> None:
    with con:
        con.execute("delete from device where id = ?", (device_id,))
