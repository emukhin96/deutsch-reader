"""Чтение EPUB и TXT: файл превращается в главы, абзацы и предложения."""
import posixpath
import re
import warnings
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from bs4 import BeautifulSoup, NavigableString, Tag, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

Lang = Literal["de", "ru"]


class Unreadable(Exception):
    """Файл не читается. Текст исключения видит читатель."""


@dataclass
class Chapter:
    title: str
    paragraphs: list[list[str]] = field(default_factory=list)


@dataclass
class Text:
    title: str
    author: str
    chapters: list[Chapter]


# ---------------------------------------------------------------- предложения

# Точка после этих слов предложение не заканчивает. Концы вроде «usw.» решает следующая буква.
ABBREVIATIONS = {
    "de": set("z b d h u a dr prof hr fr frl nr st bzw ca vgl evtl ggf sog inkl jh jhd bd s str geb gest "
              "co mr mrs ing dipl med phil jur hl kgl v o i e abb kap anm aufl hrsg mio mrd tel".split()),
    "ru": set("г гг т д п е к н э ул д кв стр см ср им св проф акад др руб коп тыс млн млрд рис гл р "
              "оз пр пл пер ст с в вв".split()),
}
END = re.compile(r"[.!?…]+[»«“”\"’‘)\]]*(?=\s)")
OPENING = "»«„“”\"'‚‘’([—–- "


def split_sentences(paragraph: str, lang: Lang) -> list[str]:
    text = re.sub(r"\s+", " ", paragraph).strip()
    out, start = [], 0
    for m in END.finditer(text):
        if m.start() < start or not _ends_here(text, m, lang):
            continue
        out.append(text[start:m.end()].strip())
        start = m.end()
    out.append(text[start:].strip())
    return [s for s in out if s]


def _ends_here(text: str, m: re.Match, lang: Lang) -> bool:
    after = text[m.end():].lstrip(OPENING)
    if after and after[0].islower():  # «Was?« dachte er», «Куда? — спросил он»
        return False
    if not re.fullmatch(r"\.", m.group()):
        return True
    word = re.search(r"[\w]+$", text[:m.start()])
    if not word:
        return True
    w = word.group()
    if w.isdigit():  # «3. Oktober» порядковое числительное, «1912.» конец предложения
        return not (lang == "de" and len(w) <= 2)
    if len(w) == 1 and w.isupper():  # инициалы
        return False
    return w.lower() not in ABBREVIATIONS[lang]


# ---------------------------------------------------------------- файлы

def read_book(path: Path, lang: Lang, filename: str | None = None) -> Text:
    name = filename or path.name
    suffix = Path(name).suffix.lower()
    if suffix == ".epub":
        text = _read_epub(path, name, lang)
    elif suffix == ".txt":
        text = _read_txt(path, name, lang)
    else:
        raise Unreadable(f"Файл {name} не открывается. Выберите EPUB или TXT.")
    text.chapters = [c for c in text.chapters if c.paragraphs]
    if not text.chapters:
        raise Unreadable(f"В файле {name} нет текста. Выберите другой файл.")
    _refuse_other_language(text, name, lang)
    text.title = text.title or Path(name).stem
    return text


def _refuse_other_language(text: Text, name: str, lang: Lang) -> None:
    letters = [c for ch in text.chapters for p in ch.paragraphs for s in p for c in s if c.isalpha()]
    russian = sum("а" <= c.lower() <= "я" or c in "ёЁ" for c in letters) > len(letters) / 2
    if lang == "ru" and not russian:
        raise Unreadable(f"В файле {name} нет русского текста. Выберите перевод на русский.")
    if lang == "de" and russian:
        raise Unreadable(f"В файле {name} нет немецкого текста. Выберите немецкую книгу.")


def _add(chapters: list[Chapter], block: str, lang: Lang) -> None:
    sentences = split_sentences(block, lang)
    if sentences:
        if not chapters:
            chapters.append(Chapter(""))
        chapters[-1].paragraphs.append(sentences)


# ---------------------------------------------------------------- TXT

NUMBER = (r"(\d+|[ivxlc]+|eins|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf|"
          r"перв|втор|трет|четв[её]рт|пят|шест|седьм|восьм|девят|десят|\w+надцат|\w*двадцат)")
CHAPTER_LINE = re.compile(rf"(kapitel|глава|teil|часть)\s+{NUMBER}(?<=\d|\w)(ая|ый|ой|ье|ья)?\b.{{0,60}}|"
                          r"\w+tes\s+kapitel|[ivxlc]+\.?", re.I)
ENDS = tuple(".!?…:;»«“”\"")


def _decode(raw: bytes, lang: Lang) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1251" if lang == "ru" else "cp1252", "replace")


def _is_heading(line: str) -> bool:
    return len(line) <= 80 and bool(CHAPTER_LINE.fullmatch(line))


def _lines_are_paragraphs(blocks: list[list[str]]) -> bool:
    """Абзац занимает одну строку, если строки внутри блоков обычно заканчиваются концом предложения."""
    inner = [line for block in blocks for line in block[:-1] if not _is_heading(line)]
    return sum(line.endswith(ENDS) for line in inner) > len(inner) / 2


def _read_txt(path: Path, name: str, lang: Lang) -> Text:
    body = _decode(path.read_bytes(), lang).replace("\r\n", "\n").replace("\r", "\n").strip()
    blocks = [[re.sub(r"\s+", " ", line).strip() for line in b.split("\n")] for b in re.split(r"\n\s*\n", body)]
    chapters: list[Chapter] = []
    whole_lines = len(blocks) == 1 or _lines_are_paragraphs(blocks)
    for block in blocks:
        if _is_heading(block[0]):
            chapters.append(Chapter(block.pop(0)))
        for line in block if whole_lines else [" ".join(block)]:
            if _is_heading(line):
                chapters.append(Chapter(line))
            else:
                _add(chapters, line, lang)
    return Text(Path(name).stem, "", chapters)


# ---------------------------------------------------------------- EPUB

BLOCKS = {"address", "article", "aside", "blockquote", "body", "dd", "div", "dl", "dt", "figcaption", "figure", "footer",
          "header", "hr", "li", "main", "ol", "p", "pre", "section", "table", "td", "th", "tr", "ul"}
HEADINGS = {"h1", "h2", "h3"}
SKIP = {"script", "style", "nav", "svg", "math", "head"}
FONT_ONLY = {"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"}


def _read_epub(path: Path, name: str, lang: Lang) -> Text:
    try:
        with zipfile.ZipFile(path) as z:
            return _parse_epub(z, lang)
    except (zipfile.BadZipFile, zlib.error, EOFError, KeyError, AttributeError, OSError, RuntimeError, ValueError, TypeError) as error:
        raise Unreadable(f"Файл {name} повреждён. Выберите другой файл.") from error


def _parse_epub(z: zipfile.ZipFile, lang: Lang) -> Text:
    names = set(z.namelist())
    _refuse_protected(z, names)
    opf_path = BeautifulSoup(z.read("META-INF/container.xml"), "xml").find("rootfile")["full-path"]
    opf = BeautifulSoup(z.read(opf_path), "xml")
    base = posixpath.dirname(opf_path)
    manifest = {i["id"]: i for i in opf.find_all("item")}
    contents = _contents(z, names, base, manifest)
    chapters: list[Chapter] = []
    for ref in opf.find("spine").find_all("itemref"):
        item = manifest.get(ref.get("idref"))
        if item is None or "nav" in (item.get("properties") or "").split():
            continue
        file = _resolve(base, item["href"])
        if file in names and "html" in item.get("media-type", ""):
            _read_page(z.read(file), contents.get(file, []), chapters, lang)
    meta = lambda tag: (opf.find(tag).get_text(strip=True) if opf.find(tag) else "")
    return Text(meta("title"), meta("creator"), chapters)


def _refuse_protected(z: zipfile.ZipFile, names: set[str]) -> None:
    if "META-INF/encryption.xml" not in names:
        return
    for method in BeautifulSoup(z.read("META-INF/encryption.xml"), "xml").find_all("EncryptionMethod"):
        if method.get("Algorithm") not in FONT_ONLY:
            raise Unreadable("Книга защищена от копирования. Выберите файл без защиты.")


def _resolve(base: str, href: str) -> str:
    return posixpath.normpath(posixpath.join(base, unquote(href.split("#")[0])))


Entries = list[tuple[str, str]]  # место в файле (пусто для начала) и название главы


def _contents(z: zipfile.ZipFile, names: set[str], base: str, manifest: dict[str, Tag]) -> dict[str, Entries]:
    """Оглавление книги: файл → главы, которые в нём начинаются. EPUB 3 хранит его в nav, EPUB 2 в ncx."""
    links: list[tuple[str, str, str]] = []
    for item in manifest.values():
        if "nav" in (item.get("properties") or "").split():
            file = _resolve(base, item["href"])
            page = BeautifulSoup(z.read(file), "lxml")
            toc = page.find(lambda t: t.name == "nav" and "toc" in (t.get("epub:type") or "").split())
            links += [(file, a["href"], a.get_text(" ", strip=True)) for a in (toc or page).find_all("a", href=True)]
    for file in sorted(names) if not links else []:
        if file.endswith(".ncx"):
            for point in BeautifulSoup(z.read(file), "xml").find_all("navPoint"):
                target, label = point.find("content"), point.find("text")
                if target and label:
                    links.append((file, target["src"], label.get_text(" ", strip=True)))
    found: dict[str, Entries] = {}
    for file, href, title in links:
        if title:
            found.setdefault(_resolve(posixpath.dirname(file), href), []).append((unquote(href.partition("#")[2]), title))
    return found


def _read_page(raw: bytes, entries: Entries, chapters: list[Chapter], lang: Lang) -> None:
    body = BeautifulSoup(raw, "lxml").body
    if body is None:
        return
    marks: dict[int, list[str]] = {}
    top = []
    for anchor, title in entries:
        place = anchor and body.find(lambda t: t.get("id") == anchor or t.get("name") == anchor)
        if place:
            marks.setdefault(id(place), []).append(title)
        else:
            top.append(title)
    blocks = _blocks(body, marks)
    if top and not any(kind == "heading" for kind, _ in blocks):
        blocks.insert(0, ("mark", top[0]))
    blocks = _without_repeated_titles(blocks)
    for n, (kind, text) in enumerate(blocks):
        before, after = (blocks[n - 1] if n else ("", "")), (blocks[n + 1] if n + 1 < len(blocks) else ("", ""))
        if kind == "text":
            _add(chapters, text, lang)
        elif kind == "mark" and (after[0] == "heading" or (before[0] == "heading" and before[1].casefold() in text.casefold())):
            continue  # у главы есть свой заголовок в тексте
        elif chapters and not chapters[-1].paragraphs:  # «Erster Teil», затем «I»
            chapters[-1].title = f"{chapters[-1].title}. {text}".lstrip(". ")
        else:
            chapters.append(Chapter(text))


def _without_repeated_titles(blocks: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Название из оглавления бывает повторено в тексте одним абзацем или по частям: «Глава 1», «Большой дом»."""
    plain = lambda text: "".join(c for c in text.casefold() if c.isalnum())
    out = []
    n = 0
    while n < len(blocks):
        out.append(blocks[n])
        kind, title = blocks[n]
        n += 1
        if kind == "mark":
            end, joined = n, ""
            while end < len(blocks) and blocks[end][0] == "text" and len(joined) < len(plain(title)):
                joined += plain(blocks[end][1])
                end += 1
            if joined and joined == plain(title):
                n = end
    return out


FOOTNOTE = re.compile(r"[\[(]?(\d{1,4}|\*+|†)[\])]?")


def _is_footnote_mark(tag: Tag) -> bool:
    if tag.name == "sup":
        return tag.find("a") is not None
    if tag.name != "a" or not tag.get("href"):
        return False
    return ("noteref" in (tag.get("epub:type") or "") or "noteref" in (tag.get("role") or "")
            or ("#" in tag["href"] and bool(FOOTNOTE.fullmatch(tag.get_text(strip=True)))))


def _blocks(body: Tag, marks: dict[int, list[str]]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    line: list[str] = []

    def flush(kind="text"):
        text = re.sub(r"\s+", " ", "".join(line)).strip()
        line.clear()
        if text:
            out.append((kind, text))

    def mark(node: Tag):
        if id(node) in marks:
            flush()
            out.extend(("mark", title) for title in marks[id(node)])

    def walk(node: Tag, heading=False):
        if not heading:
            mark(node)
        for child in node.children:
            if isinstance(child, NavigableString):
                if type(child) is NavigableString:  # без комментариев и инструкций XML
                    line.append(str(child))
            elif child.name in SKIP or _is_footnote_mark(child):
                continue
            elif child.name == "br":
                line.append(" ")
            elif child.name in HEADINGS:
                flush()
                walk(child, heading=True)
                flush("heading")
            elif child.name in BLOCKS or child.name in {"h4", "h5", "h6"}:
                flush()
                walk(child)
                flush()
            else:
                walk(child, heading)

    walk(body)
    flush()
    return out
