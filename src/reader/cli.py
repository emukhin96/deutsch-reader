"""Команды читалки на Mac mini: reader serve | code | autostart [off] | status | films [файл] | pairs [файл]."""
import argparse
import importlib.util
import json
import logging
import os
import plistlib
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from reader import db, devices

PORT = 8780
LABEL = "com.deutsch-reader.server"
AGENT = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def _ip_towards(target: str) -> str | None:
    """Адрес этого компьютера в сети, через которую виден target. Пакеты не отправляются."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect((target, 80))
            return s.getsockname()[0]
        except OSError:
            return None


def addresses() -> list[tuple[str, str]]:
    home, tailscale = _ip_towards("192.0.2.1"), _ip_towards("100.100.100.100")
    found = [("Дома", home)] if home else []
    if tailscale and tailscale != home:  # без Tailscale система отвечает домашним адресом
        found.append(("Через Tailscale", tailscale))
    return [(name, f"http://{ip}:{PORT}") for name, ip in found or [("На этом компьютере", "127.0.0.1")]]


def _answers() -> bool:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(f"http://127.0.0.1:{PORT}/ping", timeout=3).status == 204
    except OSError:
        return False


def _print_addresses() -> None:
    for name, url in addresses():
        print(f"{name}: {url}")


def serve(_args) -> None:
    import uvicorn

    from reader.align import BertalignEngine
    from reader.language import ClaudeModel, Language
    from reader.web import create_app
    from reader.worker import Worker

    if _answers():
        sys.exit("Читалка уже работает. Адреса покажет команда «reader status».")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if not importlib.util.find_spec("bertalign"):
        print("Программа сопоставления не установлена, перевод не подготовится. Выполните: uv sync --extra align")
    worker = Worker(db.connect, BertalignEngine())
    worker.start()
    language = Language(db.connect, ClaudeModel())
    language.start()
    _print_addresses()
    print("Код для нового устройства выдаёт команда «reader code».", flush=True)
    uvicorn.run(create_app(db.connect, on_upload=worker.wake.set, language=language), host="0.0.0.0", port=PORT, log_level="warning")


def code(_args) -> None:
    con = db.connect()
    value = devices.new_code(con, time.time())
    con.close()
    print(f"Код: {value[:3]} {value[3:]}")
    print(f"Действует {devices.CODE_LIFE // 60} минут и подходит для одного устройства.")
    _print_addresses()


def _launchctl(*args: str) -> int:
    return subprocess.run(["launchctl", *args], capture_output=True).returncode


def autostart(args) -> None:
    if sys.platform != "darwin":
        sys.exit("Автозапуск настраивается только на Mac.")
    domain = f"gui/{os.getuid()}"
    _launchctl("bootout", f"{domain}/{LABEL}")
    if args.off:
        AGENT.unlink(missing_ok=True)
        print("Автозапуск выключен, читалка остановлена.")
        return
    data = db.data_dir()
    log = str(data / "server.log")
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    AGENT.write_bytes(plistlib.dumps({
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-m", "reader.cli", "serve"],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 30,
        # PATH нужен, чтобы сервер нашёл программу claude
        "EnvironmentVariables": {"READER_DATA": str(data), **{k: os.environ[k] for k in ("PATH", "CLAUDE_CONFIG_DIR") if k in os.environ}},
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }))
    for _ in range(10):  # после bootout система освобождает имя не сразу
        if _launchctl("bootstrap", domain, str(AGENT)) == 0:
            print("Читалка запущена и будет запускаться при входе в систему.")
            _print_addresses()
            return
        time.sleep(1)
    sys.exit(f"Не удалось включить автозапуск. Журнал: {log}")


def status(_args) -> None:
    if _answers():
        print("Читалка работает.")
        _print_addresses()
    else:
        print("Читалка не работает. Запустите «reader serve» или «reader autostart».")


def films(args) -> None:
    """Файл, в который плеер фильмов пишет фразы. Без пути показывает текущий файл и число фраз."""
    from reader import words

    con = db.connect()
    if args.file:
        with con:
            con.execute("insert or replace into setting values ('films', ?)", (str(args.file.expanduser().resolve()),))
    problem = words.read_films(con)
    print(f"Файл: {db.setting(con, 'films') or 'не указан'}")
    print(problem or f"Фраз из фильмов в словарике: {con.execute("select count(*) from entry where origin = 'film'").fetchone()[0]}")
    con.close()


def pairs(args) -> None:
    """Проверка пар: без файла показывает сомнительные пары, с файлом применяет решения."""
    from reader import align, library

    con = db.connect()
    if not args.file:
        print(json.dumps(align.doubtful(con), ensure_ascii=False, indent=1))
        return
    decisions = json.loads(args.file.read_text(encoding="utf-8"))
    trial = sqlite3.connect(":memory:")  # сначала все решения проходят на копии: ошибка не оставит половину правок
    trial.row_factory = sqlite3.Row
    con.backup(trial)
    try:
        align.apply_decisions(trial, decisions)
    except (library.Impossible, library.NotFound, KeyError) as e:
        sys.exit(f"Решения не применены: {e!r}")
    copy = db.data_dir() / f"reader-{time.strftime('%Y%m%d-%H%M%S')}.db"
    with sqlite3.connect(copy) as saved:
        con.backup(saved)
    align.apply_decisions(con, decisions)
    con.close()
    print(f"Применено решений: {len(decisions)}. Копия базы до правок: {copy}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="reader", description="Читалка немецких книг")
    commands = parser.add_subparsers(dest="command", required=True, metavar="команда")
    commands.add_parser("serve", help="запустить читалку").set_defaults(run=serve)
    commands.add_parser("code", help="выдать код для нового устройства").set_defaults(run=code)
    auto = commands.add_parser("autostart", help="запускать читалку при входе в систему")
    auto.add_argument("off", nargs="?", choices=["off"], help="выключить автозапуск")
    auto.set_defaults(run=autostart)
    commands.add_parser("status", help="показать, работает ли читалка, и её адреса").set_defaults(run=status)
    film = commands.add_parser("films", help="указать файл с фразами из фильмов")
    film.add_argument("file", nargs="?", type=Path, help="файл TSV, который пишет плеер фильмов")
    film.set_defaults(run=films)
    check = commands.add_parser("pairs", help="показать сомнительные пары или применить решения проверки")
    check.add_argument("file", nargs="?", type=Path, help="файл JSON с решениями")
    check.set_defaults(run=pairs)
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    main()
