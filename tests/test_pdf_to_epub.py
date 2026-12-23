import importlib.util
from pathlib import Path

from reader.importer import read_book

spec = importlib.util.spec_from_file_location("pdf_to_epub", Path(__file__).parent.parent / "tools/pdf_to_epub.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

L = tool.Line
NUMBER = L(190, 500, 12, "7")


def body(*lines, x=42):
    return [L(x, 40 + 14 * i, 12, t) for i, t in enumerate(lines)]


def test_paragraph_continues_on_next_page_and_words_are_joined():
    pages = [[L(100, 40, 22, "Der Morgen"), L(62, 70, 12, "Er ging ohne Früh-"), L(42, 84, 12, "stück zur U-"), L(42, 98, 12, "Bahn und war mü-"), NUMBER],
             [*body("de. Es regnete."), L(62, 80, 12, "Dann kam Anna."), NUMBER]]
    assert tool.chapters(pages) == [("Der Morgen", ["Er ging ohne Frühstück zur U-Bahn und war müde. Es regnete.", "Dann kam Anna."])]


def test_two_line_heading_and_pages_before_first_chapter():
    pages = [body("Verlag", "1998"), [L(100, 40, 22, "Anna,"), L(80, 64, 22, "die Katze"), L(62, 90, 12, "Sie schlief.")]]
    assert tool.chapters(pages) == [("Anna, die Katze", ["Sie schlief."])]


def test_pieces_of_one_line_are_joined():
    pages = [[L(100, 40, 22, "Eins"), L(42, 70, 12, "Sie sah"), L(339, 70.3, 12, "ihn"), L(42, 84, 12, "an.")]]
    assert tool.chapters(pages) == [("Eins", ["Sie sah ihn an."])]


def test_broken_paragraph_is_joined():
    text = [(62, "Es hatte nicht"), (62, "geregnet."), *[(42, f"Zeile {n}.") for n in range(5)], (62, "Nummer 4"), (62, "Surrey")]
    pages = [[L(100, 40, 22, "Eins"), *(L(x, 70 + 14 * i, 12, t) for i, (x, t) in enumerate(text))]]
    joined = "Es hatte nicht geregnet. Zeile 0. Zeile 1. Zeile 2. Zeile 3. Zeile 4."
    assert tool.chapters(pages) == [("Eins", [joined, "Nummer 4", "Surrey"])]



def test_scan_spaces():
    assert tool.fix_scan("»Ich dachte . .. vielleicht « , sagte er . »Ja. « Gut.") == "»Ich dachte ... vielleicht«, sagte er. »Ja.« Gut."


def test_scan_errors():
    assert tool.fix_scan("»Nun Ja, Jetzt schon.« Jeder stand auf Er lief. »Ja.« Mein Ja gilt.") == \
        "»Nun ja, jetzt schon.« Jeder stand auf. Er lief. »Ja.« Mein Ja gilt."


def test_epub_opens_in_reader(tmp_path):
    out = tmp_path / "b.epub"
    tool.write_epub(out, "Titel & Co", "Autor", [("Eins", ["Er sah <sie>."]), ("Zwei", ["Ende."])])
    text = read_book(out, "de")
    assert (text.title, text.author) == ("Titel & Co", "Autor")
    assert [(c.title, c.paragraphs) for c in text.chapters] == [("Eins", [["Er sah <sie>."]]), ("Zwei", [["Ende."]])]
