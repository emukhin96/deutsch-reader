import zipfile
import pytest

from reader.importer import Unreadable, read_book, split_sentences
from tests import books


@pytest.mark.parametrize("text, expected", [
    ("»Was ist mit mir geschehen?« dachte er. Es war kein Traum.",
     ["»Was ist mit mir geschehen?« dachte er.", "Es war kein Traum."]),
    ("Er aß z. B. Brot. Dann ging er.", ["Er aß z. B. Brot.", "Dann ging er."]),
    ("Am 3. Oktober kam Dr. Braun.", ["Am 3. Oktober kam Dr. Braun."]),
    ("Das war 1912. Dann kam der Krieg.", ["Das war 1912.", "Dann kam der Krieg."]),
    ("„Komm!“, rief sie. „Wohin?“ Er schwieg … Dann ging er.",
     ["„Komm!“, rief sie.", "„Wohin?“", "Er schwieg …", "Dann ging er."]),
    ("»Geh.« »Nein.« J. K. Rowling lachte.", ["»Geh.«", "»Nein.«", "J. K. Rowling lachte."]),
    ("Er hielt inne ... und ging.", ["Er hielt inne ... und ging."]),
    ("Kein Punkt am Ende", ["Kein Punkt am Ende"]),
])
def test_split_de(text, expected):
    assert split_sentences(text, "de") == expected


@pytest.mark.parametrize("text, expected", [
    ("«Что со мной случилось?» — подумал он. Это был не сон.",
     ["«Что со мной случилось?» — подумал он.", "Это был не сон."]),
    ("— Куда? — спросил он. — Домой.", ["— Куда? — спросил он.", "— Домой."]),
    ("Он жил в г. Москве и т. д. и ушёл.", ["Он жил в г. Москве и т. д. и ушёл."]),
])
def test_split_ru(text, expected):
    assert split_sentences(text, "ru") == expected


def test_epub_order_follows_spine(tmp_path):
    text = read_book(books.epub(tmp_path / "b.epub", books.DE), "de")
    assert (text.title, text.author) == ("Die Verwandlung", "Franz Kafka")
    assert [c.title for c in text.chapters] == ["I", "II"]
    assert text.chapters[0].paragraphs[1] == ["»Was ist mit mir geschehen?« dachte er.", "Es war kein Traum."]


def test_epub_skips_nav_and_empty_pages(tmp_path):
    text = read_book(books.epub(tmp_path / "b.epub", [("", []), *books.DE]), "de")
    assert [c.title for c in text.chapters] == ["I", "II"]


def test_epub_heading_is_not_repeated_in_text(tmp_path):
    text = read_book(books.epub(tmp_path / "b.epub", books.DE), "de")
    assert text.chapters[0].paragraphs[0][0].startswith("Als Gregor")


def test_epub_nested_blocks_and_breaks(tmp_path):
    chapter = ("I", ["Erste<br/>Zeile <i>kursiv</i>es<sup><a href='#f'>1</a></sup>.</p><div><blockquote><p>Zitat.</p></blockquote>Lose Zeile.</div><p>Ende."])
    text = read_book(books.epub(tmp_path / "b.epub", [chapter]), "de")
    assert text.chapters[0].paragraphs == [["Erste Zeile kursives."], ["Zitat."], ["Lose Zeile."], ["Ende."]]


@pytest.mark.parametrize("encoding, lang, body, expected", [
    ("utf-8", "de", "Er aß Brötchen.", "Er aß Brötchen."),
    ("utf-8-sig", "de", "Er aß Brötchen.", "Er aß Brötchen."),
    ("latin-1", "de", "Er aß Brötchen.", "Er aß Brötchen."),
    ("cp1252", "de", "Er sagte: „Nein“.", "Er sagte: „Nein“."),
    ("cp1251", "ru", "Это был не сон.", "Это был не сон."),
    ("utf-16", "ru", "Это был не сон.", "Это был не сон."),
])
def test_txt_encodings(tmp_path, encoding, lang, body, expected):
    p = tmp_path / "roman.txt"
    p.write_bytes(body.encode(encoding))
    text = read_book(p, lang)
    assert text.title == "roman"
    assert text.chapters[0].paragraphs == [[expected]]


def test_txt_chapters_and_wrapped_lines(tmp_path):
    p = tmp_path / "b.txt"
    p.write_text("Kapitel 1\n\nEs war\nkein Traum.\n\nII\n\nEnde.\n", encoding="utf-8")
    text = read_book(p, "de")
    assert [(c.title, c.paragraphs) for c in text.chapters] == [("Kapitel 1", [["Es war kein Traum."]]), ("II", [["Ende."]])]


def test_txt_without_blank_lines_keeps_every_line_as_paragraph(tmp_path):
    p = tmp_path / "b.txt"
    p.write_text("Es war kein Traum.\nEr ging.\nEnde.\n", encoding="utf-8")
    assert read_book(p, "de").chapters[0].paragraphs == [["Es war kein Traum."], ["Er ging."], ["Ende."]]


def test_s12_unreadable_file(tmp_path):
    p = tmp_path / "roman.azw3"
    p.write_bytes(b"\x00")
    with pytest.raises(Unreadable, match="^Файл roman.azw3 не открывается. Выберите EPUB или TXT.$"):
        read_book(p, "de")


def test_s12_broken_epub(tmp_path):
    p = tmp_path / "roman.epub"
    p.write_bytes(b"PK broken")
    with pytest.raises(Unreadable, match="Файл roman.epub повреждён"):
        read_book(p, "de")


def test_s12_empty_book(tmp_path):
    p = tmp_path / "roman.txt"
    p.write_text(" \n\n")
    with pytest.raises(Unreadable, match="нет текста"):
        read_book(p, "de")


def test_s12_drm(tmp_path):
    extra = {"META-INF/encryption.xml": books.encryption("OEBPS/text/c0.xhtml", "http://www.w3.org/2001/04/xmlenc#aes128-cbc")}
    with pytest.raises(Unreadable, match="^Книга защищена от копирования. Выберите файл без защиты.$"):
        read_book(books.epub(tmp_path / "b.epub", books.DE, extra=extra), "de")


def test_epub_with_obfuscated_fonts_is_fine(tmp_path):
    extra = {"META-INF/encryption.xml": books.encryption("OEBPS/fonts/a.otf", "http://www.idpf.org/2008/embedding")}
    assert read_book(books.epub(tmp_path / "b.epub", books.DE, extra=extra), "de").chapters


def test_epub_titles_from_contents_when_pages_have_no_headings(tmp_path):
    ncx = ('<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>'
           '<navPoint><navLabel><text>Erstes Kapitel</text></navLabel><content src="text/c0.xhtml#a"/></navPoint>'
           '<navPoint><navLabel><text>Zweites Kapitel</text></navLabel><content src="text/c2.xhtml"/></navPoint></navMap></ncx>')
    chapters = [("", ["Erstes Kapitel", "Eins."]), ("", ["Noch eins."]), ("", ["Zwei."])]
    path = books.epub(tmp_path / "b.epub", chapters, extra={"OEBPS/toc.ncx": ncx}, nav=False)
    text = read_book(path, "de")
    assert [(c.title, c.paragraphs) for c in text.chapters] == [
        ("Erstes Kapitel", [["Eins."], ["Noch eins."]]), ("Zweites Kapitel", [["Zwei."]])]


def test_epub_two_chapters_in_one_page(tmp_path):
    chapter = ("Teil 1", ["Eins.</p><h2>II</h2><p>Zwei."])
    text = read_book(books.epub(tmp_path / "b.epub", [chapter]), "de")
    assert [(c.title, c.paragraphs) for c in text.chapters] == [("Teil 1", [["Eins."]]), ("II", [["Zwei."]])]


def test_epub3_titles_from_nav(tmp_path):
    chapters = [("", ["Eins."]), ("", ["Zwei."])]
    path = books.epub(tmp_path / "b.epub", chapters,
                      nav='<li><a href="text/c0.xhtml">Anfang</a></li><li><a href="text/c1.xhtml#x">Ende</a></li>')
    assert [c.title for c in read_book(path, "de").chapters] == ["Anfang", "Ende"]


def test_s12_wrong_language(tmp_path):
    p = tmp_path / "roman.txt"
    p.write_text("Es war kein Traum.")
    with pytest.raises(Unreadable, match="^В файле roman.txt нет русского текста. Выберите перевод на русский.$"):
        read_book(p, "ru")
    p.write_text("Это был не сон.")
    with pytest.raises(Unreadable, match="^В файле roman.txt нет немецкого текста. Выберите немецкую книгу.$"):
        read_book(p, "de")


def shape(text):
    return [(c.title, c.paragraphs) for c in text.chapters]


def txt(tmp_path, body):
    p = tmp_path / "b.txt"
    p.write_text(body, encoding="utf-8")
    return read_book(p, "de")


def test_txt_blank_lines_only_around_headings(tmp_path):
    text = txt(tmp_path, "Kapitel 1\n\nEr ging.\nSie blieb.\nEs war kein Traum.\n\nKapitel 2\n\nEnde.\nSchluss.")
    assert shape(text) == [("Kapitel 1", [["Er ging."], ["Sie blieb."], ["Es war kein Traum."]]), ("Kapitel 2", [["Ende."], ["Schluss."]])]


def test_txt_heading_without_blank_line(tmp_path):
    assert shape(txt(tmp_path, "Kapitel 1\nEr ging\nnach Hause.\n\nEnde.")) == [("Kapitel 1", [["Er ging nach Hause."], ["Ende."]])]


def test_txt_sentence_with_teil_is_not_heading(tmp_path):
    assert shape(txt(tmp_path, "Teil des Hauses brannte.\n\nEnde.")) == [("", [["Teil des Hauses brannte."], ["Ende."]])]


@pytest.mark.parametrize("mark", ['<sup><a href="#f">1</a></sup>', '<a href="#f"><sup>1</sup></a>', '<a epub:type="noteref" href="n.xhtml">12</a>',
                                  '<a role="doc-noteref" href="#f">*</a>', '<a href="#f">[3]</a>'])
def test_epub_footnote_marks_are_skipped(tmp_path, mark):
    text = read_book(books.epub(tmp_path / "b.epub", [("I", [f"Er ging nach Hause.{mark} Dann schlief er."])]), "de")
    assert text.chapters[0].paragraphs == [["Er ging nach Hause.", "Dann schlief er."]]


def test_epub_link_text_stays(tmp_path):
    text = read_book(books.epub(tmp_path / "b.epub", [("I", ['Er las <a href="#x">den Brief</a>.'])]), "de")
    assert text.chapters[0].paragraphs == [["Er las den Brief."]]


PAGE = '<html><body>{}<p id="k1">Kap 1</p><p>Eins.</p><p><a id="k2"></a>Kap 2</p><p>Zwei.</p><div id="k3"><p>Drei.</p></div></body></html>'
LINKS = "".join(f'<li><a href="text/c0.xhtml#k{i}">Kap {i}</a></li>' for i in (1, 2, 3))
CHAPTERS = [("Kap 1", [["Eins."]]), ("Kap 2", [["Zwei."]]), ("Kap 3", [["Drei."]])]


def test_epub_chapters_start_at_contents_anchors(tmp_path):
    p = books.epub(tmp_path / "b.epub", [("", [])], nav=f"</p><ol>{LINKS}</ol><p>")
    assert shape(read_book(replaced(p, "OEBPS/text/c0.xhtml", PAGE.format("")), "de")) == CHAPTERS


def test_epub_anchors_under_book_heading(tmp_path):
    p = books.epub(tmp_path / "b.epub", [("", [])], nav=f"</p><ol>{LINKS}</ol><p>")
    text = read_book(replaced(p, "OEBPS/text/c0.xhtml", PAGE.format("<h1>Roman</h1>")), "de")
    assert [c.title for c in text.chapters] == ["Roman. Kap 1", "Kap 2", "Kap 3"]


def test_epub_anchor_at_heading_does_not_repeat_it(tmp_path):
    p = books.epub(tmp_path / "b.epub", [("", [])], nav='</p><a href="text/c0.xhtml#a">I</a> <a href="text/c0.xhtml#b">II</a><p>')
    page = '<html><body><h2 id="a">I</h2><p>Eins.</p><a id="b"></a><h2>II</h2><p>Zwei.</p></body></html>'
    assert shape(read_book(replaced(p, "OEBPS/text/c0.xhtml", page), "de")) == [("I", [["Eins."]]), ("II", [["Zwei."]])]


def test_epub_page_list_is_not_contents(tmp_path):
    nav = ('</p><nav epub:type="toc"><a href="text/c0.xhtml">Anfang</a></nav>'
           '<nav epub:type="page-list"><a href="text/c1.xhtml#p17">17</a></nav><p>')
    text = read_book(books.epub(tmp_path / "b.epub", [("", ["Eins."]), ("", ["Zwei."])], nav=nav), "de")
    assert shape(text) == [("Anfang", [["Eins."], ["Zwei."]])]


def replaced(path, name, body):
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    files[name] = body
    with zipfile.ZipFile(path, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    return path


def test_s12_damaged_compressed_data(tmp_path):
    p = books.epub(tmp_path / "b.epub", books.DE)
    with zipfile.ZipFile(p) as z:
        files = {n: z.read(n) for n in z.namelist()}
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b * 1)
        info = z.getinfo("OEBPS/text/c0.xhtml")
    raw = bytearray(p.read_bytes())
    start = info.header_offset + 30 + len(info.filename)
    raw[start:start + 40] = b"\xff" * 40
    p.write_bytes(raw)
    with pytest.raises(Unreadable, match="повреждён"):
        read_book(p, "de")


def test_epub_title_split_into_paragraphs_is_not_text(tmp_path):
    p = books.epub(tmp_path / "b.epub", [("", ["Глава 1", "БОЛЬШОЙ ДОМ", "Это был не сон."])], nav='</p><a href="text/c0.xhtml">Глава 1 Большой дом</a><p>')
    assert shape(read_book(p, "ru")) == [("Глава 1 Большой дом", [["Это был не сон."]])]


def test_epub_text_that_starts_like_title_stays(tmp_path):
    p = books.epub(tmp_path / "b.epub", [("", ["Es war.", "Ende."])], nav='</p><a href="text/c0.xhtml">Es war. Einmal</a><p>')
    assert shape(read_book(p, "de")) == [("Es war. Einmal", [["Es war."], ["Ende."]])]
