# Читалка, этап 1 «Чтение»: план разработки

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Читатель загружает немецкую книгу и её перевод на Mac mini и читает их параллельно на телефоне, Kindle и компьютере с общим местом чтения.

**Architecture:** Один процесс на Mac mini отдаёт страницы и готовит материалы в фоновом потоке. SQLite хранит книги, предложения, пары, места чтения и устройства. Страницы собирает сервер, а скрипт на странице только листает, отмечает предложения и отправляет место чтения. Поэтому Kindle получает готовый текст даже со слабым браузером.

**Tech Stack:** Python 3.12, uv, Starlette, uvicorn, Jinja2, python-multipart, sqlite3, beautifulsoup4 с lxml, pysbd, bertalign (модель LaBSE), pytest, httpx, Playwright для проверок в браузере.

**Spec:** `docs/system/explanation.md`, `glossary.md`, `links.md`, `states.md`. Вид: `docs/system/mockups.html`.

## Этапы

Каждый этап даёт работающую читалку. План следующего этапа пишется после проверки предыдущего.

| Этап | Что появляется | Строки `states.md` |
|---|---|---|
| 1. Чтение | Библиотека, загрузка, пары, чтение, место чтения, настройки вида, устройства | S1–S36, S42, S43, S80–S98 |
| 2. Словарик и разбор | Перевод слов, записи, фразы из фильмов, Anki, разбор, закладки | S60–S78, S100–S114, S130–S143 |
| 3. Звук | Аудиокнига, метки, проигрывание, повтор | S40, S41, S44–S59, S120–S129 |

На этапе 1 библиотека не принимает аудиокниги. Строки материалов S10–S27 выполняются для немецкого текста и перевода.

## Global Constraints

- Терминами служат слова из `glossary.md`. Запрещённые синонимы не попадают ни в интерфейс, ни в комментарии кода.
- Имена в коде: Книга `book`, Материал `material`, Предложение `sentence`, Пара `pair`, Место чтения `place`, Устройство `device`.
- Название каждого теста поведения содержит ID строки, например `test_s12_unreadable_file`.
- Форматы на входе: EPUB и TXT. Файл до 100 МБ.
- Порт 8780. Порты 8770 и 8771 занимает плеер фильмов.
- Данные: `~/Library/Application Support/deutsch-reader/`. Переменная `READER_DATA` меняет путь, тесты используют её всегда.
- Репозиторий не содержит книг. Тестовые тексты: Кафка и собственный перевод из макетов.
- Код плеера фильмов не меняется.
- Скрипты страниц пишутся на ES5, пока проверка Kindle не покажет больше возможностей.
- Цвет выделения `#def58f`, тонкие линии `#a3c13a`, текст `#16181d`, перевод `#33488f`. Шрифты Literata и Golos Text лежат в проекте, внешних запросов страница не делает.
- На Kindle: оттенки серого, без звука, без анимации.
- Цель для пальца не меньше 44 px.

## Review Focus

1. Перевод начинается с предисловия, которого нет в немецкой книге. Лишний русский текст остаётся без пары, остальные пары не сдвигаются. Тест: задача 4.
2. TXT в Windows-1251 или Latin-1. Буквы читаются верно. Тест: задача 2.
3. EPUB защищён от копирования. Читатель узнаёт причину, а файл не попадает в библиотеку. Тест: задача 2.
4. Kindle проснулся через неделю и отправил старое место. Новое место на сервере не затирается. Тест: задача 6.
5. Прямая речь и сокращения: `»Was ist mit mir geschehen?« dachte er.` и `z. B.` не рвут предложение. Тест: задача 2.

## Файлы

```
pyproject.toml            зависимости и команда `reader`
src/reader/db.py          схема и соединение
src/reader/importer.py    EPUB и TXT → главы, абзацы, предложения
src/reader/library.py     книги, материалы, пары
src/reader/align.py       сопоставление предложений
src/reader/worker.py      очередь подготовки
src/reader/devices.py     коды входа и устройства
src/reader/places.py      место чтения
src/reader/web.py         маршруты
src/reader/cli.py         `reader serve | code | autostart`
src/reader/templates/     страницы
src/reader/static/        reader.css, kindle.css, reader.js, шрифты
tests/                    по файлу на модуль, browser/ для Playwright
```

## Схема базы

```sql
book(id, title, author, state)                       -- state: недоступна | доступна
material(id, book_id, kind, state, progress, error, sha256 UNIQUE, path, queued_at)
                                                     -- kind: de | ru; state: ожидает | готовится | готов | ошибка
chapter(id, book_id, n, title)
sentence(book_id, n, chapter_id, paragraph, text, PRIMARY KEY(book_id, n))
ru_sentence(book_id, n, text, PRIMARY KEY(book_id, n))
pair(id, book_id, de_from, de_to, ru_from, ru_to, state, score)
                                                     -- ru_from NULL: в переводе нет предложения
                                                     -- state: точная | сомнительная | исправленная
device(id, name, kind, token_hash, seen_at)          -- kind: phone | kindle | computer
login_code(code_hash, expires_at, attempts)
place(book_id PRIMARY KEY, sentence_n, version, device_id, updated_at)
```

Настройки вида хранит само устройство в `localStorage`.

---

### Task 1: Проект и база

**Files:** Create: `pyproject.toml`, `src/reader/db.py`, `tests/conftest.py`, `tests/test_db.py`

**Interfaces:**
- Produces: `db.connect(path: Path | None = None) -> sqlite3.Connection` (строки как `sqlite3.Row`, внешние ключи включены, режим WAL); `db.data_dir() -> Path`. Фикстура `con` с пустой базой во временной папке.

- [ ] **Step 1:** Написать тест:

```python
def test_schema_is_created_once(tmp_path):
    db.connect(tmp_path / "r.db").close()
    con = db.connect(tmp_path / "r.db")
    names = {r["name"] for r in con.execute("select name from sqlite_master where type='table'")}
    assert {"book", "material", "chapter", "sentence", "ru_sentence", "pair", "device", "login_code", "place"} <= names

def test_book_delete_cascades(con):
    # книга с предложением, парой и местом чтения; после удаления книги в этих таблицах 0 строк
    ...
```

- [ ] **Step 2:** Запустить `uv run pytest tests/test_db.py -v`. Ожидание: FAIL, модуля нет.
- [ ] **Step 3:** Реализовать `db.py` по схеме выше. Все ссылки на `book` с `ON DELETE CASCADE`.
- [ ] **Step 4:** Запустить тест. Ожидание: PASS.
- [ ] **Step 5:** Коммит `add project skeleton and schema`.

### Task 2: Разбор файлов на предложения

**Files:** Create: `src/reader/importer.py`, `tests/test_importer.py`, `tests/books.py` (собирает маленькие EPUB через `zipfile`)

**Interfaces:**
- Produces:

```python
class Unreadable(Exception): ...            # текст исключения показывают читателю
@dataclass
class Chapter: title: str; paragraphs: list[list[str]]     # абзац = список предложений
@dataclass
class Text: title: str; author: str; chapters: list[Chapter]
def read_book(path: Path, lang: Literal["de", "ru"]) -> Text
def split_sentences(paragraph: str, lang: str) -> list[str]
```

- [ ] **Step 1:** Написать тесты с этими проверками:

```python
@pytest.mark.parametrize("text, expected", [
    ("»Was ist mit mir geschehen?« dachte er. Es war kein Traum.",
     ["»Was ist mit mir geschehen?« dachte er.", "Es war kein Traum."]),
    ("Er aß z. B. Brot. Dann ging er.", ["Er aß z. B. Brot.", "Dann ging er."]),
    ("Am 3. Oktober kam Dr. Braun.", ["Am 3. Oktober kam Dr. Braun."]),
])
def test_split_de(text, expected): assert split_sentences(text, "de") == expected

def test_split_ru(): assert split_sentences("«Что со мной случилось?» — подумал он. Это был не сон.", "ru") == \
    ["«Что со мной случилось?» — подумал он.", "Это был не сон."]

def test_epub_order_follows_spine(): ...    # файлы в архиве лежат в обратном порядке, главы идут по spine
def test_epub_skips_nav_and_empty_pages(): ...
def test_txt_encodings(enc): ...            # utf-8, utf-8-sig, cp1251 для ru, latin-1 для de
def test_s12_unreadable_file(): ...         # .azw3 → Unreadable("Файл roman.azw3 не открывается. Выберите EPUB или TXT.")
def test_s12_drm(): ...                     # есть META-INF/encryption.xml с шифрованием XHTML → Unreadable("Книга защищена от копирования. Выберите файл без защиты.")
def test_epub_with_obfuscated_fonts_is_fine(): ...   # encryption.xml только для шрифтов
```

- [ ] **Step 2:** Запустить. Ожидание: FAIL.
- [ ] **Step 3:** Реализовать. EPUB: `zipfile`, `container.xml`, OPF, порядок `spine`, название главы из оглавления, затем из первого заголовка. TXT: абзацы разделяет пустая строка, глава начинается со строки `Kapitel N`, `Глава N` или римского числа. Предложения делит `pysbd`, а отдельная функция склеивает кусок после закрывающей кавычки, если он начинается со строчной буквы или тире.
- [ ] **Step 4:** Запустить. Ожидание: PASS.
- [ ] **Step 5:** Коммит `import epub and txt`.

### Task 3: Библиотека и очередь подготовки

**Files:** Create: `src/reader/library.py`, `src/reader/worker.py`, `tests/test_library.py`, `tests/test_worker.py`

**Interfaces:**
- Consumes: `importer.read_book`, `Unreadable`
- Produces:

```python
class Duplicate(Exception): book_id: int; title: str
def add_book(con, src: Path, filename: str) -> int                    # немецкий текст
def add_translation(con, book_id: int, src: Path, filename: str) -> int
def retry(con, material_id: int) -> None
def delete_translation(con, book_id: int) -> None
def delete_book(con, book_id: int) -> None
def shelf(con) -> list[sqlite3.Row]                                   # библиотека с ходом подготовки
def chapter_view(con, book_id: int, chapter_n: int) -> ChapterView     # абзацы: предложения и пары
class Worker:  def __init__(self, con_factory, engine); def run_once(self) -> bool; def start(self) -> None
```

- [ ] **Step 1:** Написать тесты: `test_s1_book_appears_before_ready`, `test_s2_book_opens_when_german_ready`, `test_s4_open_before_ready_tells_progress`, `test_s10_queue_order`, `test_s12_bad_file_not_stored` (в папке данных нет файла, в базе нет строки), `test_s13_duplicate_names_book`, `test_s15_translation_waits_for_german`, `test_s17_ready`, `test_s19_failure_keeps_reason`, `test_s21_retry_goes_to_end`, `test_s23_s26_restart` (параметры: готовится → ожидает, остальные без изменений), `test_s27_german_cannot_be_deleted_alone`, `test_s6_delete_book_removes_files`, `test_s36_delete_translation_keeps_place`.
- [ ] **Step 2:** Запустить. Ожидание: FAIL.
- [ ] **Step 3:** Реализовать. Файл сначала читается во временной папке, затем переносится в данные. Номера предложений сквозные по книге и начинаются с 1. Рабочий поток один.
- [ ] **Step 4:** Запустить. Ожидание: PASS.
- [ ] **Step 5:** Коммит `add library and preparation queue`.

### Task 4: Пары

**Files:** Create: `src/reader/align.py`, `tests/test_align.py`; Modify: `library.py`, `worker.py`

**Interfaces:**
- Produces:

```python
@dataclass
class Draft: de_from: int; de_to: int; ru_from: int | None; ru_to: int | None; score: float; state: str
class Engine(Protocol):
    def beads(self, de: list[str], ru: list[str]) -> list[tuple[list[int], list[int]]]
    def similarity(self, de: str, ru: str) -> float
class BertalignEngine(Engine): ...          # импортирует bertalign внутри методов
def make_pairs(de: list[str], ru: list[str], engine: Engine) -> list[Draft]
SURE = 0.55                                 # порог уверенного сопоставления, уточняется в задаче 9
def confirm(con, pair_id: int) -> None
def move_boundary(con, pair_id: int, ru_from: int, ru_to: int) -> None
```

- [ ] **Step 1:** Написать тесты с подставным `Engine`: `test_s30_sure`, `test_s31_unsure` (score ниже `SURE`), `test_s32_missing_sentence` (`ru_from is None`, состояние «сомнительная»), `test_foreword_leaves_other_pairs_in_place`, `test_two_german_one_russian`, `test_every_german_sentence_has_one_pair`, `test_s33_neighbour_gives_sentence` (соседняя пара теряет русское предложение, обе «исправленная»), `test_s33_cannot_cross_chapter_order` (границы не пересекают другие пары, кроме соседних), `test_s34_confirm`, `test_s35_confirm_sure_pair_is_error`.
- [ ] **Step 2:** Запустить. Ожидание: FAIL.
- [ ] **Step 3:** Реализовать `make_pairs`, правку границ и подключить к `Worker`. Тест настоящей модели пометить `@pytest.mark.model`: первые 30 предложений «Die Verwandlung» с переводом из `tests/`.
- [ ] **Step 4:** Запустить `uv run pytest -m "not model"`. Ожидание: PASS. Модель проверяется на Mac mini в задаче 9.
- [ ] **Step 5:** Коммит `align translation sentences`.

### Task 5: Вход устройств

**Files:** Create: `src/reader/devices.py`, `src/reader/web.py`, `src/reader/cli.py`, `templates/login.html`, `templates/devices.html`, `tests/test_devices.py`

**Interfaces:**
- Produces: `new_code(con, now) -> str` (6 цифр, 10 минут, 5 попыток); `login(con, code, user_agent, now) -> str` (токен) или `BadCode(reason)`; `device_by_token(con, token) -> Row | None`; `remove(con, device_id)`; `web.create_app(con_factory) -> Starlette`; команда `reader code`.

- [ ] **Step 1:** Написать тесты: `test_s90_login_sets_cookie` (HttpOnly, SameSite=Lax, 400 дней), `test_s91_wrong_code`, `test_s91_expired_code` («Код устарел. Получите новый на Mac mini и введите его.»), `test_code_dies_after_five_attempts`, `test_code_works_once`, `test_s96_removed_device_must_login`, `test_every_route_needs_login` (перебор маршрутов приложения, кроме `/login` и `/static`), `test_post_from_other_origin_is_refused`.
- [ ] **Step 2:** Запустить. Ожидание: FAIL.
- [ ] **Step 3:** Реализовать. В базе лежат только хеши кода и токена. Kindle определяется по `Kindle` или `Silk` в User-Agent, точную строку даст проверка Kindle.
- [ ] **Step 4:** Запустить. Ожидание: PASS.
- [ ] **Step 5:** Коммит `add device login`.

### Task 6: Место чтения

**Files:** Create: `src/reader/places.py`, `tests/test_places.py`; Modify: `web.py`

**Interfaces:**
- Produces: `open_place(con, book_id) -> Place` (создаёт место на предложении 1); `save_place(con, book_id, sentence_n, base_version, device_id) -> SaveResult(saved: bool, place: Place)`; маршрут `POST /books/{id}/place` с телом `{"sentence": int, "base": int}`. Ответ 200 при записи, 409 с местом сервера при расхождении.

Версия растёт на 1 при каждой записи. Устройство присылает версию, от которой отталкивалось. Часы устройств в решении не участвуют.

- [ ] **Step 1:** Написать тесты: `test_s80_first_open`, `test_s81_s83_save`, `test_s85_newer_on_server_returns_409`, `test_old_kindle_does_not_overwrite`, `test_s97_moving_back_is_allowed` (меньший номер при верной версии записывается), `test_s87_delete_book`, `test_sentence_outside_book_is_400`.
- [ ] **Step 2:** Запустить. Ожидание: FAIL.
- [ ] **Step 3:** Реализовать одним `UPDATE ... WHERE version = ?`.
- [ ] **Step 4:** Запустить. Ожидание: PASS.
- [ ] **Step 5:** Коммит `add reading place`.

### Task 7: Страницы библиотеки

**Files:** Create: `templates/base.html`, `library.html`, `materials.html`, `static/reader.css`, шрифты; Modify: `web.py`; Test: `tests/test_pages.py`

**Interfaces:**
- Consumes: функции `library.py`, `devices.py`
- Produces: `GET /`, `POST /books`, `GET /books/{id}/materials`, `POST /books/{id}/translation`, `POST /materials/{id}/retry`, `POST /books/{id}/delete`, `POST /books/{id}/translation/delete`, `GET /devices`

- [ ] **Step 1:** Написать тесты на ответы страниц по макетам S1, S2, S4, S6, S10, S12, S13, S15, S17, S19, S21, S27, S96. Проверять точные тексты из `mockups.html`, например «Этот файл уже загружен в книгу «Effi Briest».». Добавить `test_title_with_markup_is_escaped`.
- [ ] **Step 2:** Запустить. Ожидание: FAIL.
- [ ] **Step 3:** Сверстать по `mockups.html`. Удаление подтверждается отдельной страницей, работающей без скриптов. Ход подготовки обновляется раз в 5 секунд, на Kindle раз в 30 секунд.
- [ ] **Step 4:** Запустить. Ожидание: PASS.
- [ ] **Step 5:** Коммит `add library pages`.

### Task 8: Чтение

**Начинать после ответов проверки Kindle** (`kindle-check/kindle-result.json`). Они решают три вопроса:

| Ответ | Если да | Если нет |
|---|---|---|
| `paging.scrolled` | Листание колонками, как на телефоне | Страницы режет сервер по числу знаков |
| `storageAfterReload` | Настройки вида и место без сети лежат в `localStorage` | Настройки хранит сервер в `device`, место без сети живёт до закрытия страницы |
| `can.letConst`, `can.fetch` | Один `reader.js` на современном JavaScript | Один `reader.js` на ES5 с `XMLHttpRequest` |

Если страница проверки на Kindle не открылась, задача сокращается до телефона и компьютера. Для Kindle появляется выгрузка EPUB с двумя языками, и эту замену одобряет читатель.

**Files:** Create: `templates/read.html`, `static/reader.js`, `static/kindle.css`, `tests/browser/test_reading.py`; Modify: `web.py`

**Interfaces:**
- Consumes: `library.chapter_view`, `places`, `align.confirm`, `align.move_boundary`
- Produces: `GET /books/{id}`, `GET /books/{id}/chapters/{n}`, `POST /pairs/{id}/confirm`, `POST /pairs/{id}/boundary`. Разметка: `<p class="de"><span data-s="12">…</span></p><p class="ru" data-pair="7">…</p>`. На неё опираются этапы 2 и 3.

Правило места чтения в `reader.js`: переменная `following` истинна, пока на странице есть место чтения. Переход вперёд при `following` делает местом первое предложение новой страницы. Переход назад, оглавление и закладки место не меняют. Когда читатель сам долистал до места чтения, `following` снова истинна.

- [ ] **Step 1:** Написать проверки Playwright для размеров 390×844, 620×820 и 1280×900: `test_s5_opens_at_place`, `test_s30_tap_marks_both_texts`, `test_s31_s34_confirm`, `test_s32_missing`, `test_s33_boundary`, `test_s42_no_player_without_audio`, `test_s43_kindle_has_no_audio`, `test_s81_next_moves_place`, `test_s88_back_keeps_place_and_offers_return`, `test_s97_read_from_here_and_undo`, `test_s82_s98_offline_paging`, `test_s94_sends_after_reconnect`, `test_s85_offers_server_place`, `test_s92_message`, `test_font_size_keeps_sentence`, `test_settings_survive_reload`, `test_translation_can_be_hidden`, `test_long_sentence_is_never_cut`.
- [ ] **Step 2:** Запустить `uv run pytest tests/browser -v`. Ожидание: FAIL.
- [ ] **Step 3:** Реализовать. Глава загружается целиком. На телефоне и Kindle перевод стоит под немецким абзацем, на экране шире 900 px рядом. Настройки: фон, шрифт, размер, интервал, поля, перевод. Значения взять из `mockups.html`.
- [ ] **Step 4:** Запустить. Ожидание: PASS. Снять снимки трёх размеров и сравнить с макетами.
- [ ] **Step 5:** Коммит `add reading page`.

### Task 9: Запуск на Mac mini

**Files:** Modify: `cli.py`; Create: `README.md`, `tests/test_states_coverage.py`

**Interfaces:**
- Produces: `reader serve`, `reader autostart [off]`, `reader status`. Агент launchd `com.deutsch-reader.server` по образцу службы плеера фильмов.

- [ ] **Step 1:** Написать `test_every_stage_1_state_has_a_test`: тест читает `states.md`, берёт строки этапа 1 и ищет их ID в названиях тестов. Строки «невозможно» для пар «остальные» можно закрыть параметрами одного теста, ID пишется в `pytest.param(..., id="s16")`.
- [ ] **Step 2:** Запустить. Дописать недостающие тесты, пока он не пройдёт.
- [ ] **Step 3:** Реализовать команды. `serve` печатает адрес домашней сети и адрес Tailscale.
- [ ] **Step 4:** На Mac mini запустить `uv run pytest -m model`, загрузить одну настоящую книгу с переводом, просмотреть 50 случайных пар и поправить `SURE`. Записать в README число верных пар.
- [ ] **Step 5:** Пройти на телефоне и Kindle: вход, загрузка, чтение, возврат, чтение без сети, продолжение на другом устройстве.
- [ ] **Step 6:** Коммит `run as a service`.
