"""Страницы и маршруты читалки."""
import hashlib
import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from jinja2 import Environment, FileSystemLoader
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from reader import align, devices, library, places
from reader.importer import Unreadable

HERE = Path(__file__).parent
COOKIE = "reader_device"
COOKIE_LIFE = 400 * 86400
MAX_FILE = 100_000_000

templates = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=True, trim_blocks=True, lstrip_blocks=True)


def static(name: str) -> str:
    """Адрес меняется вместе с файлом, поэтому браузер не берёт старую копию."""
    return f"/static/{name}?v={hashlib.sha256((HERE / 'static' / name).read_bytes()).hexdigest()[:8]}"


templates.globals["static"] = static


class Context:
    """Всё, что нужно странице: база, устройство, поля формы."""

    def __init__(self, request: Request, con: sqlite3.Connection, device: sqlite3.Row | None, form):
        self.request, self.con, self.device, self.form = request, con, device, form
        self.args = request.path_params

    def page(self, template: str, status: int = 200, **values) -> Response:
        html = templates.get_template(template).render(device=self.device, **values)
        return HTMLResponse(html, status)


def go(path: str) -> Response:
    return RedirectResponse(path, 303)


def _same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


async def _read_form(request: Request):
    if request.method != "POST":
        return {}
    if request.headers.get("content-type", "").startswith("application/json"):
        try:
            return await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
    if int(request.headers.get("content-length") or 0) > MAX_FILE + 10_000:
        return {"file": None, "too_big": True}
    return await request.form()


def route(path: str, handler: Callable[[Context], Response], method: str = "GET", public: bool = False) -> Route:
    async def endpoint(request: Request) -> Response:
        if request.method == "POST" and not _same_origin(request):
            return PlainTextResponse("Запрос пришёл с другого сайта.", 403)
        form = await _read_form(request) if public or _token(request) else {}
        try:
            return await run_in_threadpool(work, request, form)
        finally:
            if isinstance(form, FormData):
                await form.close()

    def work(request: Request, form) -> Response:
        con = request.app.state.con_factory()
        try:
            device = devices.device_by_token(con, _token(request)) if _token(request) else None
            if not public:
                if device is None:
                    return go("/login")
                devices.touch(con, device, time.time())
            context = Context(request, con, device, form)
            try:
                return handler(context)
            except library.NotFound:
                return context.page("message.html", 404, title="Такой страницы нет", text="Возможно, книгу удалили.")
            except library.Impossible as error:
                return context.page("message.html", 409, title="Не получилось", text=str(error))
        finally:
            con.close()

    return Route(path, endpoint, methods=[method])


def _token(request: Request) -> str | None:
    return request.cookies.get(COOKIE)


# ---------------------------------------------------------------- вход и устройства

def login_page(c: Context) -> Response:
    kind = devices.describe(c.request.headers.get("user-agent", ""))[1]
    return c.page("login.html", kindle=kind == "kindle")


def login(c: Context) -> Response:
    agent, kindle = c.request.headers.get("user-agent", ""), bool(c.form.get("kindle"))
    try:
        token = devices.login(c.con, str(c.form.get("code", "")), agent, time.time(), kindle)
    except devices.BadCode as error:
        return c.page("login.html", 400, error=str(error), kindle=kindle)
    response = go("/")
    response.set_cookie(COOKIE, token, max_age=COOKIE_LIFE, httponly=True, samesite="lax")
    return response


def _seen(device: sqlite3.Row) -> str:
    days = int(time.time() // 86400 - device["seen_at"] // 86400)
    return {0: "Читали сегодня", 1: "Читали вчера"}.get(days) or time.strftime("Читали %d.%m.%Y", time.localtime(device["seen_at"]))


def devices_page(c: Context) -> Response:
    rows = c.con.execute("select * from device order by seen_at desc").fetchall()
    return c.page("devices.html", devices=[(d, "Это устройство" if d["id"] == c.device["id"] else _seen(d)) for d in rows])


def delete_device_page(c: Context) -> Response:
    row = c.con.execute("select * from device where id = ?", (c.args["id"],)).fetchone()
    if not row:
        raise library.NotFound
    return c.page("confirm.html", title=f"Отключить {row['name']}?", text="Для нового входа понадобится код с Mac mini.",
                  action=f"Отключить {row['name']}", back="/devices")


def delete_device(c: Context) -> Response:
    devices.remove(c.con, c.args["id"])
    return go("/devices")


# ---------------------------------------------------------------- библиотека

BUSY = ("ожидает", "готовится")


def _refresh(c: Context, *states: str | None) -> int | None:
    if any(s in BUSY for s in states):
        return 30 if c.device["kind"] == "kindle" else 5
    return None


def shelf_page(c: Context) -> Response:
    books = library.shelf(c.con)
    return c.page("library.html", books=books, refresh=_refresh(c, *(s for b in books for s in (b["de_state"], b["ru_state"]))))


def _upload(c: Context, save: Callable[[Path, str], int], title: str, back: str) -> Response:
    """Принимает файл во временную папку. save переносит его в библиотеку или называет причину отказа."""
    refuse = lambda text, **kw: c.page("upload.html", 400, title=title, back=back, error=text, **kw)
    file = c.form.get("file")
    if c.form.get("too_big") or (isinstance(file, UploadFile) and (file.size or 0) > MAX_FILE):
        return refuse("Файл больше 100 МБ. Выберите другой файл.")
    if not isinstance(file, UploadFile) or not file.filename:
        return refuse("Выберите файл EPUB или TXT.")
    name = Path(file.filename.replace("\\", "/")).name
    with TemporaryDirectory() as folder:
        path = Path(folder) / "upload"
        with open(path, "wb") as out:
            while chunk := file.file.read(1 << 20):
                out.write(chunk)
        try:
            book_id = save(path, name)
        except Unreadable as error:
            return refuse(str(error))
        except library.Duplicate as error:
            return c.page("upload.html", 409, title=title, back=back, duplicate=error)
    c.request.app.state.on_upload()
    return go(f"/books/{book_id}/materials")


def new_book_page(c: Context) -> Response:
    return c.page("upload.html", title="Новая книга", back="/")


def new_book(c: Context) -> Response:
    return _upload(c, lambda path, name: library.add_book(c.con, path, name), "Новая книга", "/")


def new_translation_page(c: Context) -> Response:
    library.get_book(c.con, c.args["book"])
    return c.page("upload.html", title="Перевод на русский", back=f"/books/{c.args['book']}/materials")


def new_translation(c: Context) -> Response:
    book_id = c.args["book"]

    def save(path, name):
        library.add_translation(c.con, book_id, path, name)
        return book_id

    return _upload(c, save, "Перевод на русский", f"/books/{book_id}/materials")


def materials_page(c: Context) -> Response:
    book = library.get_book(c.con, c.args["book"])
    rows = {m["kind"]: m for m in library.materials(c.con, book["id"])}
    return c.page("materials.html", book=book, de=rows["de"], ru=rows.get("ru"), refresh=_refresh(c, *(m["state"] for m in rows.values())))


def retry(c: Context) -> Response:
    row = c.con.execute("select book_id from material where id = ?", (c.args["id"],)).fetchone()
    if not row:
        raise library.NotFound
    library.retry(c.con, c.args["id"])
    c.request.app.state.on_upload()
    return go(f"/books/{row['book_id']}/materials")


def delete_book_page(c: Context) -> Response:
    book = library.get_book(c.con, c.args["book"])
    return c.page("confirm.html", title=f"Удалить «{book['title']}»?", text="Исчезнут немецкий текст, перевод и место чтения.",
                  action="Удалить книгу", back=f"/books/{book['id']}/materials")


def delete_book(c: Context) -> Response:
    library.delete_book(c.con, c.args["book"])
    return go("/")


def delete_translation_page(c: Context) -> Response:
    if not library.material(c.con, c.args["book"], "ru"):
        raise library.NotFound
    return c.page("confirm.html", title="Удалить перевод?", text="Параллельный текст исчезнет. Немецкий текст останется.",
                  action="Удалить перевод", back=f"/books/{c.args['book']}/materials")


def delete_translation(c: Context) -> Response:
    library.delete_translation(c.con, c.args["book"])
    return go(f"/books/{c.args['book']}/materials")


# ---------------------------------------------------------------- чтение

def open_book(c: Context) -> Response:
    book = library.get_book(c.con, c.args["book"])
    if book["state"] == "недоступна":
        de = library.material(c.con, book["id"], "de")
        return c.page("waiting.html", book=book, de=de, refresh=_refresh(c, de["state"]))
    return go(f"/books/{book['id']}/chapters/{places.open_place(c.con, book['id']).chapter}")


def chapter_page(c: Context) -> Response:
    view = library.chapter_view(c.con, c.args["book"], c.args["n"])
    last = c.con.execute("select max(n) from sentence where book_id = ?", (view.book["id"],)).fetchone()[0]
    return c.page("read.html", view=view, place=places.open_place(c.con, view.book["id"]), last=last,
                  translation=library.material(c.con, view.book["id"], "ru"))


def contents_page(c: Context) -> Response:
    book = library.get_book(c.con, c.args["book"])
    if book["state"] == "недоступна":
        return go(f"/books/{book['id']}")
    at = [c.request.query_params.get(k, "") for k in ("chapter", "sentence")]
    back = f"/books/{book['id']}" + ("/chapters/{}#s{}".format(*at) if all(v.isdecimal() for v in at) else "")
    return c.page("contents.html", back=back, book=book, chapters=library.chapters(c.con, book["id"]), place=places.open_place(c.con, book["id"]))


def translation_state(c: Context) -> Response:
    library.get_book(c.con, c.args["book"])
    row = library.material(c.con, c.args["book"], "ru")
    return JSONResponse({"state": row["state"] if row else None})


def save_place(c: Context) -> Response:
    data = c.form if isinstance(c.form, dict) else {}
    if not all(type(data.get(k)) is int for k in ("sentence", "base")):
        return JSONResponse({"error": "Нужны номер предложения и версия."}, 400)
    library.get_book(c.con, c.args["book"])
    try:
        result = places.save_place(c.con, c.args["book"], data["sentence"], data["base"], c.device["id"])
    except library.NotFound:
        return JSONResponse({"error": "В книге нет такого предложения."}, 400)
    return JSONResponse(asdict(result.place), 200 if result.saved else 409)


def _back_to_text(c: Context, pair: sqlite3.Row) -> str:
    return f"/books/{pair['book_id']}/chapters/{library.chapter_of(c.con, pair['book_id'], pair['de_from'])}#s{pair['de_from']}"


def confirm_pair(c: Context) -> Response:
    align.confirm(c.con, c.args["id"])
    return Response(status_code=204)


def pair_page(c: Context, status: int = 200, error: str | None = None) -> Response:
    pair = align.get_pair(c.con, c.args["id"])
    german = c.con.execute("select text from sentence where book_id = ? and n between ? and ? order by n",
                           (pair["book_id"], pair["de_from"], pair["de_to"])).fetchall()
    return c.page("pair.html", status, pair=pair, german=german, choices=align.choices(c.con, pair["id"]),
                  back=_back_to_text(c, pair), error=error)


def move_boundary(c: Context) -> Response:
    chosen = sorted(int(n) for n in c.form.getlist("ru") if str(n).isdigit())
    if not chosen:
        return pair_page(c, 400, "Отметьте хотя бы одно русское предложение.")
    if chosen != list(range(chosen[0], chosen[-1] + 1)):
        return pair_page(c, 400, "Выберите соседние русские предложения.")
    align.move_boundary(c.con, c.args["id"], chosen[0], chosen[-1])
    return go(_back_to_text(c, align.get_pair(c.con, c.args["id"])))


# ---------------------------------------------------------------- приложение

async def ping(request: Request) -> Response:
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


class Headers:
    """Страница ничего не загружает с других сайтов и не хранится в кэше после выхода."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def add(message):
            if message["type"] == "http.response.start":
                message["headers"] += [(b"content-security-policy", b"default-src 'self'; frame-ancestors 'none'"),
                                       (b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"same-origin")]
                static_file = scope["path"].startswith("/static/")
                message["headers"].append((b"cache-control", b"no-cache" if static_file else b"no-store"))
            await send(message)

        await self.app(scope, receive, add if scope["type"] == "http" else send)


def create_app(con_factory: Callable[[], sqlite3.Connection], on_upload: Callable[[], None] = lambda: None) -> Starlette:
    app = Starlette(routes=[
        route("/login", login_page, public=True),
        route("/login", login, "POST", public=True),
        Route("/ping", ping),
        route("/", shelf_page),
        route("/devices", devices_page),
        route("/devices/{id:int}/delete", delete_device_page),
        route("/devices/{id:int}/delete", delete_device, "POST"),
        route("/books/new", new_book_page),
        route("/books", new_book, "POST"),
        route("/books/{book:int}", open_book),
        route("/books/{book:int}/chapters/{n:int}", chapter_page),
        route("/books/{book:int}/contents", contents_page),
        route("/books/{book:int}/place", save_place, "POST"),
        route("/books/{book:int}/materials", materials_page),
        route("/books/{book:int}/translation", new_translation_page),
        route("/books/{book:int}/translation", new_translation, "POST"),
        route("/books/{book:int}/translation/state", translation_state),
        route("/books/{book:int}/translation/delete", delete_translation_page),
        route("/books/{book:int}/translation/delete", delete_translation, "POST"),
        route("/books/{book:int}/delete", delete_book_page),
        route("/books/{book:int}/delete", delete_book, "POST"),
        route("/materials/{id:int}/retry", retry, "POST"),
        route("/pairs/{id:int}", pair_page),
        route("/pairs/{id:int}/confirm", confirm_pair, "POST"),
        route("/pairs/{id:int}/boundary", move_boundary, "POST"),
        Mount("/static", StaticFiles(directory=HERE / "static"), name="static"),
    ])
    app.add_middleware(Headers)
    app.state.con_factory, app.state.on_upload = con_factory, on_upload
    return app
