"""Чтение EPUB и TXT: файл превращается в главы, абзацы и предложения."""
import posixpath
import re
import warnings
import zipfile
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

CHAPTER_LINE = re.compile(r"(kapitel|глава|teil|часть)\s+[\w.]+.{0,60}|(erstes|zweites|drittes|\w+tes)\s+kapitel|[ivxlc]+\.?", re.I)


def _decode(raw: bytes, lang: Lang) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1251" if lang == "ru" else "cp1252", "replace")


def _read_txt(path: Path, name: str, lang: Lang) -> Text:
    body = _decode(path.read_bytes(), lang).replace("\r\n", "\n").replace("\r", "\n").strip()
    blocks = re.split(r"\n\s*\n", body) if re.search(r"\n\s*\n", body) else body.split("\n")
    chapters: list[Chapter] = []
    for block in blocks:
        line = re.sub(r"\s+", " ", block).strip()
        if len(line) <= 80 and CHAPTER_LINE.fullmatch(line):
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
    except (zipfile.BadZipFile, KeyError, AttributeError, OSError, RuntimeError, ValueError, TypeError) as error:
        raise Unreadable(f"Файл {name} повреждён. Выберите другой файл.") from error


def _parse_epub(z: zipfile.ZipFile, lang: Lang) -> Text:
    names = set(z.namelist())
    _refuse_protected(z, names)
    opf_path = BeautifulSoup(z.read("META-INF/container.xml"), "xml").find("rootfile")["full-path"]
    opf = BeautifulSoup(z.read(opf_path), "xml")
    base = posixpath.dirname(opf_path)
    manifest = {i["id"]: i for i in opf.find_all("item")}
    contents = _contents(z, names)
    for item in manifest.values():
        if "nav" in (item.get("properties") or "").split():
            file = _resolve(base, item["href"])
            for link in BeautifulSoup(z.read(file), "lxml").find_all("a", href=True):
                contents.setdefault(_resolve(posixpath.dirname(file), link["href"]), link.get_text(" ", strip=True))
    chapters: list[Chapter] = []
    for ref in opf.find("spine").find_all("itemref"):
        item = manifest.get(ref.get("idref"))
        if item is None or "nav" in (item.get("properties") or "").split():
            continue
        file = _resolve(base, item["href"])
        if file in names and "html" in item.get("media-type", ""):
            _read_page(z.read(file), contents.get(file, ""), chapters, lang)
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


def _contents(z: zipfile.ZipFile, names: set[str]) -> dict[str, str]:
    """Названия глав из оглавления: файл → первое название, которое на него ссылается."""
    found: dict[str, str] = {}
    for file in sorted(names):
        if file.endswith(".ncx"):
            for point in BeautifulSoup(z.read(file), "xml").find_all("navPoint"):
                target, label = point.find("content"), point.find("text")
                if target and label:
                    found.setdefault(_resolve(posixpath.dirname(file), target["src"]), label.get_text(" ", strip=True))
    return found


def _read_page(raw: bytes, title: str, chapters: list[Chapter], lang: Lang) -> None:
    body = BeautifulSoup(raw, "lxml").body
    if body is None:
        return
    blocks = _blocks(body)
    if title and not any(kind == "heading" for kind, _ in blocks):
        if blocks and blocks[0][1].casefold() == title.casefold():
            blocks = blocks[1:]
        blocks.insert(0, ("heading", title))
    for kind, text in blocks:
        if kind == "text":
            _add(chapters, text, lang)
        elif chapters and not chapters[-1].paragraphs:  # «Erster Teil», затем «I»
            chapters[-1].title = f"{chapters[-1].title}. {text}".lstrip(". ")
        else:
            chapters.append(Chapter(text))


def _blocks(body: Tag) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    line: list[str] = []

    def flush(kind="text"):
        text = re.sub(r"\s+", " ", "".join(line)).strip()
        line.clear()
        if text:
            out.append((kind, text))

    def walk(node: Tag):
        for child in node.children:
            if isinstance(child, NavigableString):
                if type(child) is NavigableString:  # без комментариев и инструкций XML
                    line.append(str(child))
            elif child.name in SKIP or (child.name == "sup" and child.find("a")):  # ссылка на сноску
                continue
            elif child.name == "br":
                line.append(" ")
            elif child.name in HEADINGS:
                flush()
                walk(child)
                flush("heading")
            elif child.name in BLOCKS or child.name in {"h4", "h5", "h6"}:
                flush()
                walk(child)
                flush()
            else:
                walk(child)

    walk(body)
    flush()
    return out
