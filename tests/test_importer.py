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
