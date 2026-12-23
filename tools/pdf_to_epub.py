# /// script
# requires-python = ">=3.12"
# dependencies = ["pymupdf"]
# ///
"""Переводит PDF с текстом в EPUB для читалки.

uv run tools/pdf_to_epub.py книга.pdf книга.epub --title "Название" --author "Автор"

Программа рассчитана на книжную вёрстку: названия глав набраны крупно, абзац начинается с отступа.
Страницы до первой главы не переносятся. PDF из одних картинок не подходит."""
import argparse
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import NamedTuple
from xml.sax.saxutils import escape


class Line(NamedTuple):
    x: float
    y: float
    size: float
    text: str


def chapters(pages: list[list[Line]]) -> list[tuple[str, list[str]]]:
    everything = [line for page in pages for line in page]
    size = Counter(line.size for line in everything).most_common(1)[0][0]
    margin = Counter(round(line.x) for line in everything if line.size == size).most_common(1)[0][0]
    found: list[tuple[str, list[str]]] = []
    in_heading = False
    for page in pages:
        for line in _rows(page):
            text = re.sub(r"\s+", " ", line.text).strip()
            if not text or re.fullmatch(r"\d{1,4}", text):  # номер страницы
                continue
            if line.size >= size * 1.4:
                if in_heading:
                    found[-1] = (f"{found[-1][0]} {text}", [])
                else:
                    found.append((text, []))
                in_heading = True
                continue
            in_heading = False
            if not found:
                continue
            paragraphs = found[-1][1]
            broken = paragraphs and text[0].islower() and paragraphs[-1][-1] not in ".!?:…«»\""
            if not paragraphs or (line.x > margin + 8 and not broken):
                paragraphs.append(text)
            else:
                paragraphs[-1] = _join(paragraphs[-1], text)
    return found


def _rows(page: list[Line]) -> list[Line]:
    """Части одной строки, которые PDF хранит отдельно, соединяются."""
    rows: list[Line] = []
    for line in sorted(page, key=lambda n: (round(n.y), n.x)):
        if rows and abs(rows[-1].y - line.y) < 3:
            rows[-1] = rows[-1]._replace(text=f"{rows[-1].text} {line.text}")
        else:
            rows.append(line)
    return rows


def _join(left: str, right: str) -> str:
    if re.search(r"\w-$", left):
        return left[:-1] + right if right[0].islower() or left.endswith("Mc-") else left + right
    return f"{left} {right}"


def fix_scan(text: str) -> str:
    """Частые ошибки распознавания: «Jetzt» внутри предложения и точка, пропавшая после «f»."""
    text = re.sub(r"\.(?: ?\.){2,}", "...", text)
    text = re.sub(r" +(?=[,;!?]|\.(?!\.)|«)", "", text)
    text = re.sub(r"(?<=[a-zäöüß,] )J(?=(etzt|ede[rsnm]?|edoch|emand(en|em)?|ene[rsnm]?|emals)\b)", "j", text)
    text = re.sub(r"(?<=[Nn]un )Ja\b|(?<=, )Ja\b", "ja", text)
    return re.sub(r"(?<=\wf) (?=(Er|Es|Der|Die|Das|Dann|Und|Doch|Aber) [a-zäöü])", ". ", text)


def write_epub(path: Path, title: str, author: str, book: list[tuple[str, list[str]]]) -> None:
    names = [f"c{n}.xhtml" for n in range(1, len(book) + 1)]
    items = "".join(f'<item id="i{n}" href="{name}" media-type="application/xhtml+xml"/>' for n, name in enumerate(names))
    spine = "".join(f'<itemref idref="i{n}"/>' for n in range(len(names)))
    links = "".join(f'<li><a href="{name}">{escape(t)}</a></li>' for name, (t, _) in zip(names, book))
    xhtml = '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>{}</title></head><body>{}</body></html>'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
                   '<rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("book.opf", '<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
                   f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">{escape(path.stem)}</dc:identifier>'
                   f"<dc:title>{escape(title)}</dc:title><dc:creator>{escape(author)}</dc:creator><dc:language>de</dc:language></metadata>"
                   f'<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>{items}</manifest><spine>{spine}</spine></package>')
        z.writestr("nav.xhtml", xhtml.format("Inhalt", f'<nav epub:type="toc"><ol>{links}</ol></nav>'))
        for name, (heading, paragraphs) in zip(names, book):
            z.writestr(name, xhtml.format(escape(heading), f"<h2>{escape(heading)}</h2>" + "".join(f"<p>{escape(p)}</p>" for p in paragraphs)))


def read_pdf(path: Path) -> list[list[Line]]:
    import pymupdf

    pages = []
    for page in pymupdf.open(path):
        lines = [line for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])]
        pages.append([Line(n["bbox"][0], n["bbox"][1], round(n["spans"][0]["size"], 1), "".join(s["text"] for s in n["spans"])) for n in lines])
    return pages


def main() -> None:
    parser = argparse.ArgumentParser(description="PDF с текстом → EPUB для читалки")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("epub", type=Path)
    parser.add_argument("--title")
    parser.add_argument("--author", default="")
    args = parser.parse_args()
    pages = read_pdf(args.pdf)
    book = [(title, [fix_scan(p) for p in paragraphs]) for title, paragraphs in chapters(pages)] if any(pages) else []
    if not book:
        sys.exit("В PDF не нашлось текста с названиями глав.")
    write_epub(args.epub, args.title or args.pdf.stem, args.author, book)
    print(f"Глав: {len(book)}, абзацев: {sum(len(p) for _, p in book)}. Файл: {args.epub}")


if __name__ == "__main__":
    main()
