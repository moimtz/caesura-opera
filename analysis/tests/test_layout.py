"""The page map on a synthetic page: systems, barlines, noteheads, and the role of each text."""

import json

import numpy as np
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
    pm = layout.build(page_pdf, 0, DPI, words=words, label_ocr=False, band_ocr=False)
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


def test_the_text_under_a_staff_is_split_in_lines():
    """Two lines of small blocks (letters), with a slur above and a stem that hangs from the staff."""
    import numpy as np

    from caesura_analysis.score import lyrics

    sp = 15
    ink = np.zeros((100, 900), bool)
    for x in range(100, 800, 20):
        ink[30:44, x:x + 10] = True  # the original
        ink[62:76, x:x + 10] = True  # the translation
    ink[0:20, 50:53] = True  # a stem
    ink[10:13, 300:500] = True  # the line of a melisma
    clean = lyrics.letters(ink, sp)
    assert not clean[0:20].any()
    rows = lyrics.rows_of(clean, sp)
    assert len(rows) == 2 and rows[0][0] < 37 < rows[0][1] and rows[1][0] < 69 < rows[1][1]


def test_long_blanks_are_shortened_and_remembered():
    import numpy as np

    from caesura_analysis.score import lyrics

    line = np.full((20, 1000), 255, np.uint8)
    line[:, 100:120] = 0
    line[:, 900:920] = 0
    short, places = lyrics._squeeze(line, 30)
    assert short.shape[1] < 120
    new, old = places[1]
    json.dumps(places)  # plain numbers: the map of a page is saved as JSON
    assert old <= 900 < old + short.shape[1] - new


def _staff(k, clef, key=0, instrument=None, braced=False, label=None):
    s = layout.StaffMap(k, 0, 60, 0, 1000, clef=clef, key=key, braced=braced, instrument=instrument, label=label)
    s.voice = instrument == "voice"
    return s


def test_a_system_without_labels_is_laid_along_the_last_named_one():
    """Oboes and trumpets rest, so they are not printed: the others keep their names."""
    named = [_staff(k, c, key, name, b, name) for k, (c, key, name, b) in enumerate([
        ("G", -1, "flute", False), ("G", -1, "oboe", False), ("G", 1, "clarinet", False), ("F", -1, "bassoon", False),
        ("G", 0, "horn", False), ("G", 0, "trumpet", False), ("G", -1, "violin", False), ("G", -1, "violin", True),
        ("C", -1, "viola", False), ("F", -1, "voice", False), ("F", -1, "cello_bass", False)])]
    now = [_staff(k, c, key, None, b) for k, (c, key, b) in enumerate([
        ("G", 1, False), ("F", -1, False), ("G", -1, False), ("G", -1, True), ("C", -1, False), ("F", -1, False),
        ("F", -1, False)])]
    found = layout.match_staves(now, named, sung={5})
    assert [o.instrument for o in found] == ["clarinet", "bassoon", "violin", "violin", "viola", "voice", "cello_bass"]


def test_directions_and_marks_are_not_sung():
    from caesura_analysis.score import lyrics

    line = [w(t, 10, 10) for t in "© | Un dì, se ben (piano a Gilda) ram - men -".split()]
    assert " ".join(x.text for x in lyrics.sung_words(line)) == "Un dì, se ben ram - men -"


def test_a_spread_crescendo_is_not_sung():
    assert layout._is_expression("Scen - - do") and layout._is_expression("cre - scen - do")
    assert not layout._is_expression("scendi, o dolce")


def _lines(height: int, width: int, rows: list[int], thick: int = 3) -> np.ndarray:
    dark = np.zeros((height, width), bool)
    for y in rows:
        dark[y:y + thick, 20:width - 20] = True
    return dark


def test_a_staff_is_placed_on_its_lines_at_full_size():
    """Found at half size, a staff may be a pixel off there, two here: on a small staff that is another note."""
    dark = _lines(200, 400, [50, 61, 72, 83, 94])
    s = pages.exact(pages.Staff(49, 93, 20, 380), dark)
    assert (s.top, s.bottom) == (51, 95)


def test_a_head_between_two_staves_belongs_to_where_its_ledger_lines_lead():
    """A note on two ledger lines above the lower staff is also, for the upper one, a note far below it."""
    sp = 12
    upper = layout.StaffMap(0, 100, 100 + 4 * sp, 20, 580, system=0)
    lower = layout.StaffMap(1, 220, 220 + 4 * sp, 20, 580, system=0)
    clean = np.zeros((400, 600), bool)
    for y in (220 - sp, 220 - 2 * sp):  # the ledger lines of the lower staff, under the head
        clean[y - 1:y + 2, 290:312] = True
    from caesura_analysis.score.symbols import Head
    upper.noteheads = [Head(300, 220 - 2 * sp, "filled")]
    lower.noteheads = [Head(301, 220 - 2 * sp, "filled")]
    layout._own_heads([upper, lower], clean)
    assert not upper.noteheads and len(lower.noteheads) == 1


def test_a_staff_that_took_a_beam_for_a_line_is_laid_again_with_the_page_spacing():
    """Rows of a page at half size: three staves 8 apart, and one whose first "line" was a thick beam 2 rows above it."""
    rows = 200
    thin, dark = np.zeros(rows), np.zeros(rows)
    for top in (20, 70, 120):
        for k in range(5):
            thin[top + 8 * k] = dark[top + 8 * k] = 1.0
    for k in range(5):  # the fourth staff, its lines half hidden by beams
        thin[160 + 8 * k] = 0.4
        dark[160 + 8 * k] = 1.0
    dark[150:153] = 1.0  # the beam
    tops = [(20, 52), (70, 102), (120, 152), (151, 192)]
    assert pages._even(tops, thin, dark)[-1] == (160, 192)


def test_the_names_of_the_notes_to_check():
    from caesura_analysis.score import check
    assert check.name(4 * 7, 0) == "Do4" and check.name(4 * 7 + 6, -1) == "Si♭4" and check.name(5 * 7 + 3, 1) == "Fa♯5"
