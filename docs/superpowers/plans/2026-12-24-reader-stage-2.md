# Читалка, этап 2 «Словарик, разбор, закладки»: план разработки

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Читатель нажимает на слово и видит его значение, сохраняет слова, фразы и предложения в общий с фильмами словарик, получает разбор предложения и ставит закладки.

**Architecture:** Языковую модель вызывает сервер через программу `claude`, уже установленную на Mac mini. Запрос идёт в фоновом потоке, страница раз в секунду спрашивает о готовности. Записи и закладки, сделанные без сети, ждут в `localStorage` и уходят с любой страницы.

**Tech Stack:** как на этапе 1, новых зависимостей нет.

**Spec:** `docs/system/`, вид: `docs/look.md` и `mockups.html`.

## Global Constraints

- Строки карты: S60–S78, S100–S114, S130–S143, S167–S182. У каждой есть тест с её ID в названии.
- Скрипты страниц на ES5. Действия с предложением стоят в нижней строке. Крестик у каждой панели.
- Существующие правила `reader.css` не меняются, новые классы стоят в конце файла.
- Установленную базу обновляет `create table if not exists`: книга, пары, место чтения и устройства не затрагиваются.
- Репозиторий публичный: нет книг, личных путей и названия плеера фильмов. Путь к файлу фраз задаёт команда `reader films ПУТЬ`.
- Модель вызывается без инструментов, из пустой папки. Текст книги передаётся как данные.

## Review Focus

1. Ответ модели не JSON или без нужных полей: состояние «ошибка», а не пустая панель.
2. Ответ сервера о сохранении потерялся: повторная отправка не создаёт вторую запись.
3. Плеер ещё дописывает строку файла: сервер ждёт её конца.
4. Пара исправлена, пока готовился разбор: старый ответ не сохраняется.
5. Фраза содержит разметку, табуляцию или кавычку: страница и файл Anki не ломаются.

## Схема базы

```sql
lookup(id, book_id, sentence_n, text, state, headword, here, meaning, note, unique(book_id, sentence_n, text))
analysis(book_id, sentence_n, state, attempt, error, literal, idioms, word_order, differences, primary key(book_id, sentence_n))
entry(id, kind, state, met, de, ru, note, example, source, origin, book_id → set null, sentence_n, created_at, try_at, unique(book_id, sentence_n, met))
film_line(digest primary key)          -- прочитанные строки, в том числе удалённые записи
bookmark(id, book_id, de_from, de_to, state, created_at, unique(book_id, de_from, de_to))
setting(key primary key, value)
```

Разбор удаляют триггеры таблицы `pair`, поэтому любая правка пары, соединение пар и удаление перевода ведут себя одинаково (S113).

### Task 1: Языковая модель и переводы слов
**Files:** `src/reader/language.py`, `db.py`, `tests/test_language.py`
**Interfaces:** `class Silent(Exception)`; `ClaudeModel.translate(text, sentence, before, after, russian) -> Meaning(headword, here, meaning, note)`; `ClaudeModel.analyse(sentence, before, after, russian) -> Analysis(literal, idioms, word_order, differences)`; `Language(con_factory, model)` с `start()`, `submit(job, *args)`, `tick(now)`; `look_up(con, book, n, text) -> Row`.
- [ ] Тесты S171–S182, разбор ответа, вызов программы без инструментов → FAIL → код → PASS → коммит

### Task 2: Словарик
**Files:** `src/reader/words.py`, `tests/test_words.py`
**Interfaces:** `save(con, ...) -> (Row, created)`, `fill`, `edit`, `delete`, `read_films(con)`, `anki(con) -> str`, `page(con, origin, n)`
- [ ] Тесты S60–S78, S167–S170 → FAIL → код → PASS → коммит

### Task 3: Разбор
**Files:** `src/reader/analysis.py`, `tests/test_analysis.py`
- [ ] Тесты S100–S114 → FAIL → код → PASS → коммит

### Task 4: Закладки
**Files:** `src/reader/bookmarks.py`, `tests/test_bookmarks.py`
- [ ] Тесты S130–S143 → FAIL → код → PASS → коммит

### Task 5: Маршруты и страницы
**Files:** `web.py`, `cli.py`, `templates/words.html`, `word.html`, `bookmarks.html`, `contents.html`, `library.html`, `tests/test_word_pages.py`
- [ ] Тесты страниц, входа и команды `reader films` → код → PASS → коммит

### Task 6: Страница чтения
**Files:** `static/outbox.js`, `static/words.js`, `static/reader.js`, `reader.css`, `read.html`, `tests/browser/test_words.py`

Первое нажатие отмечает пару, как раньше. Нажатие на слово внутри отмеченного предложения открывает перевод слова. Кнопка «Выбрать фразу» ждёт второго слова. В нижней строке: «Разбор», «Сохранить», «Ещё». Под «Ещё»: закладка, отрывок, «Читать отсюда», «Исправить пару».
- [ ] Проверки на трёх экранах, без сети и после её возвращения → код → PASS → снимки → коммит
