"""The page map on a synthetic page: systems, barlines, noteheads, and the role of each text."""

import pymupdf
import pytest

from caesura_analysis.score import layout, pages
from caesura_analysis.score.ocr import Word

DPI = 300
PT = DPI / 72  # pixels per point


@pytest.fixture
def page_pdf(tmp_path, monkeypatch):
    """A page with two systems: system 1 = a voice staff and a violin staff joined by a bracket line, with
    noteheads; system 2 = one staff. Barlines at x = 200 and 400 pt on every staff."""
    monkeypatch.setenv("CAESURA_CACHE_DIR", str(tmp_path / "cache"))
    path = tmp_path / "score.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    tops = [150, 230, 500]
    for top in tops:
        for k in range(5):
            page.draw_line((60, top + 8 * k), (560, top + 8 * k), width=1)
        for x in (200, 400, 560):
            page.draw_line((x, top), (x, top + 32), width=1.2)
    page.draw_line((60, 150), (60, 262), width=2)  # the bracket of system 1
    for x in (100, 140, 240, 280, 330):  # noteheads on the voice staff
        page.draw_oval(pymupdf.Rect(x, 158, x + 10, 166), fill=(0, 0, 0), color=(0, 0, 0))
        page.draw_line((x + 9.5, 162), (x + 9.5, 136), width=1)  # its stem
    doc.save(path)
    return str(path)


def w(text, x_pt, y_pt, width_pt=None, height_pt=9):
    width_pt = width_pt or 5.5 * len(text)
    return Word(text, 90.0, int(x_pt * PT), int(y_pt * PT), int(width_pt * PT), int(height_pt * PT))


def test_the_map_of_a_page(page_pdf):
    words = [
        w("12", 300, 20),  # page number
        w("N°", 230, 60, height_pt=14), w("4.", 250, 60, height_pt=14), w("Aria", 265, 60, height_pt=14),
        w("Allegro", 70, 120), w("vivace", 110, 120),  # tempo above system 1
        w("GILDA", 10, 158),  # label of the voice staff
        w("Viol.", 10, 238),  # label of the violin staff
        w("Ca", 100, 200), w("-", 115, 200, 4), w("ro", 140, 200), w("no", 240, 200), w("-", 258, 200, 4),
        w("me", 280, 200), w("che", 330, 200),  # sung under the voice staff, under its notes
        w("Teu", 100, 212), w("-", 118, 212, 4), w("rer", 140, 212), w("Na", 240, 212), w("-", 258, 212, 4),
        w("me", 280, 212), w("der", 330, 212),  # the translation under it
        w("pp", 240, 272), w("dolce", 260, 272),  # expression under the violins
    ]
    pm = layout.build(page_pdf, 0, DPI, words=words, label_ocr=False)
    assert [len(s.staves) for s in pm.systems] == [2, 1]
    assert [len(s.barlines) for s in pm.staves] == [3, 3, 3]
    assert len(pm.staves[0].noteheads) == 5 and pm.staves[1].noteheads == []
    roles = {t.text: t.role for t in pm.texts}
    assert pm.number == "12"
    assert roles["N° 4. Aria"] == "heading"
    assert roles["Allegro vivace"] == "tempo"
    assert roles["GILDA"] == "label_voice" and roles["Viol."] == "label_instrument"
    lyric = next(t for t in pm.texts if t.role == "lyric")
    assert lyric.staff == 0 and lyric.notes_under >= 0.8 and lyric.language == "it"
    translation = next(t for t in pm.texts if t.role == "translation")
    assert translation.staff == 0
    assert roles["pp dolce"] == "expression"
    assert pm.staves[0].voice and not pm.staves[1].voice


def test_notes_read_as_letters_are_not_directions():
    """OCR makes words of accents and beams; a stage direction is language."""
    assert not layout._reads([w(t, 10, 10) for t in "> > £ >".split()])
    assert not layout._reads([w(t, 10, 10) for t in "£ ha dba 2 de".split()])
    assert layout._reads([w(t, 10, 10) for t in "(Un gruppo di Dame e Cavalieri)".split()])


def test_a_tilted_scan_is_straightened(page_pdf, tmp_path):
    source = pymupdf.open(page_pdf)
    leaning = pymupdf.open()
    page = leaning.new_page(width=600, height=800)
    picture = source[0].get_pixmap(dpi=200)
    from PIL import Image

    img = Image.frombytes("RGB", (picture.width, picture.height), picture.samples).rotate(0.8, fillcolor="white")
    img.save(tmp_path / "leaning.png")
    page.insert_image(page.rect, filename=str(tmp_path / "leaning.png"))
    leaning.save(tmp_path / "leaning.pdf")
    path = str(tmp_path / "leaning.pdf")
    assert abs(abs(pages.tilt(path, 0)) - 0.8) <= 0.1
    assert len(pages.staves(path, 0)) == 3
    assert pages.tilt(page_pdf, 0) == 0.0
