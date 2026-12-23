"""Маленькие книги для проверок. Немецкий текст: Кафка, перевод написан для макетов."""
import zipfile
from pathlib import Path

DE = [
    ("I", ["Als Gregor Samsa eines Morgens aus unruhigen Träumen erwachte, fand er sich in seinem Bett zu einem ungeheueren Ungeziefer verwandelt.",
           "»Was ist mit mir geschehen?« dachte er. Es war kein Traum."]),
    ("II", ["Seine vielen, im Vergleich zu seinem sonstigen Umfang kläglich dünnen Beine flimmerten ihm hilflos vor den Augen."]),
]
RU = [
    ("I", ["Однажды утром Грегор Замза очнулся от беспокойных снов и обнаружил, что превратился в своей постели в чудовищное насекомое.",
           "«Что со мной случилось?» — подумал он. Это был не сон."]),
    ("II", ["Его многочисленные ножки, жалко тонкие рядом с остальным телом, беспомощно мельтешили перед глазами."]),
]

CONTAINER = """<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
<rootfiles><rootfile full-path="OEBPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>"""


def page(title, paragraphs, tag="h2"):
    head = f"<{tag}>{title}</{tag}>" if title else ""
    return (f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>x</title></head>'
            f"<body>{head}{''.join(f'<p>{p}</p>' for p in paragraphs)}</body></html>")


def epub(path: Path, chapters, title="Die Verwandlung", author="Franz Kafka", extra=None, lang="de", nav=True):
    """Файлы глав лежат в архиве в обратном порядке: порядок чтения задаёт только spine."""
    names = [f"c{i}.xhtml" for i in range(len(chapters))]
    items = "".join(f'<item id="c{i}" href="text/{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(names))
    spine = "".join(f'<itemref idref="c{i}"/>' for i in range(len(names)))
    if nav:
        items += '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        spine = '<itemref idref="nav"/>' + spine
    opf = (f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title>'
           f"<dc:creator>{author}</dc:creator><dc:language>{lang}</dc:language></metadata>"
           f"<manifest>{items}</manifest><spine>{spine}</spine></package>")
    with zipfile.ZipFile(path, "w") as z:
        write = z.writestr
        z.writestr = lambda name, body: write(zipfile.ZipInfo(name), body)  # без времени: одинаковые книги дают одинаковый файл
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("OEBPS/book.opf", opf)
        if nav:
            z.writestr("OEBPS/nav.xhtml", page("Inhalt", [nav if isinstance(nav, str) else "I, II"]))
        for n, (t, ps) in reversed(list(zip(names, chapters))):
            z.writestr(f"OEBPS/text/{n}", page(t, ps))
        for name, body in (extra or {}).items():
            z.writestr(name, body)
    return path


def encryption(uri, algorithm):
    return (f'<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" xmlns:enc="http://www.w3.org/2001/04/xmlenc#">'
            f'<enc:EncryptedData><enc:EncryptionMethod Algorithm="{algorithm}"/><enc:CipherData>'
            f'<enc:CipherReference URI="{uri}"/></enc:CipherData></enc:EncryptedData></encryption>')
