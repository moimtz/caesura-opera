"""Reading music pages: staves, syllables, the sung language, and the structure from page headings."""

import pymupdf
import pytest

from caesura_analysis.score import music, pages
from caesura_analysis.score.music import PageReading, TextLine


@pytest.fixture
def staff_pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESURA_CACHE_DIR", str(tmp_path / "cache"))
    path = tmp_path / "score.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    for top in (100, 300):  # two staves of five lines, 8 pt apart
        for k in range(5):
            y = top + 8 * k
            page.draw_line((60, y), (560, y), width=1)
    doc.save(path)
    return str(path)


def test_staves_are_found(staff_pdf):
    found = pages.staves(staff_pdf, 0)
    assert len(found) == 2
    top = found[0].top / 300 * 72  # back to points
    assert top == pytest.approx(100, abs=2) and found[0].spacing / 300 * 72 == pytest.approx(8, abs=1)
    assert pages.is_music(staff_pdf, 0)


@pytest.mark.parametrize(
    "raw, joined",
    [("Que - sta o quel - - la per me pa-ri so - no", "Questa o quella per me pari sono"),
     ("La don - na è mo - bi - le", "La donna è mobile"),
     ("Ca - ro no - me", "Caro nome"),
     ("Non più andrai far..fal lo.ne", "Non più andrai farfal lone")],
)
def test_join_syllables(raw, joined):
    assert music.join_syllables(raw) == joined


def test_language():
    assert music.language("Questa o quella per me pari sono") == "it"
    assert music.language("Ich weiss nicht wo ich bin") == "de"


def _reading(page, headings=(), tempos=(), lyrics=(), labels=()):
    return PageReading(page, staves=5, headings=list(headings), tempos=list(tempos), lyrics=list(lyrics), labels=list(labels))


def test_structure_from_page_headings_without_a_table_of_contents():
    readings = [
        _reading(0, headings=[(50, "ATTO PRIMO"), (90, "N° 1. Preludio")]),
        _reading(5, headings=[(60, "N° 2. Introduzione")],
                 lyrics=[TextLine("Della mia bella incognita borghese", 2, 900, "it"),
                         TextLine("Von meiner schönen Unbekannten", 2, 950, "de", translation=True)],
                 labels=[(2, "DUCA")]),
        _reading(9, headings=[(70, "BALLATA - Duca")],
                 lyrics=[TextLine("Questa o quella per me pari sono", 4, 1300, "it")], labels=[(4, "D.")]),
        _reading(14, tempos=[(3, 400, "Allegro con brio")],
                 lyrics=[TextLine("Partite? Crudele!", 3, 600, "it")], labels=[(3, "CONTESSA")]),
    ]
    secs = music.structure(readings)
    got = [(s["act"], s["number"], s["kind"], s["incipit"], s["singer"]) for s in secs]
    assert got == [
        (1, "I", "prelude", "", None),  # nothing is sung in the prelude
        (1, "II", "movement", "Della mia bella incognita borghese", "DUCA"),
        (1, "II", "ballata", "Questa o quella per me pari sono", "D."),
        (1, "II", "movement", "Partite? Crudele!", "CONTESSA"),
    ]
    assert all(s["incipit"] != "Von meiner schönen Unbekannten" for s in secs)  # the translation is not the incipit


def test_nobody_sings_in_a_prelude():
    """Until the next heading, what looks like sung text under an instrument is not."""
    prelude = music.PageReading(0, staves=5, headings=[(100, "Preludio")], tempos=[(-1, 120, "Andante sostenuto")],
                                lyrics=[music.TextLine("la mi per che", 0, 300, "it")])
    first = music.PageReading(1, staves=5, headings=[(100, "N° 1. Introduzione")],
                              lyrics=[music.TextLine("Della mia bella incognita", 0, 300, "it")])
    found = music.structure([prelude, first])
    assert [(x["kind"], x["incipit"]) for x in found][0] == ("prelude", "")
    assert found[-1]["incipit"].startswith("Della mia bella")


def test_a_missed_number_does_not_hide_the_next_ones():
    texts = ["N° 1. Duettino", "N°8. Coro", "N°9. Aria", "10. Cavatina.", "N°14. Duetto", "No! 3 duetto", "N°226. Aria", "N°27. Aria"]
    assert music.number_sequence(texts) == [1, 8, 9, 10, 14, None, 26, 27]


def test_the_table_of_contents_is_not_music():
    """Headings on a page without staves make no sections."""
    contents = PageReading(0, headings=[(10, "N° 1. Duettino"), (20, "N° 2. Aria")])
    first = PageReading(1, headings=[(10, "N° 1. Duettino")], lyrics=[TextLine("Cinque dieci venti", 0, 50, "it")], staves=5)
    found = music.structure([contents, first])
    assert [(x["number"], x["pdf_page"]) for x in found] == [("I", 2)]
