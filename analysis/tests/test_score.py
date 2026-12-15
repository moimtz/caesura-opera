"""Reading a table of contents from word boxes (no OCR needed), and the small rules around it."""

from caesura_analysis.score import toc
from caesura_analysis.score.ocr import Word
from caesura_analysis.score.structure import _expand, match_singers

H = 40  # word height in pixels


def line(y: int, *parts: tuple[int, str]) -> list[Word]:
    """Words at x positions on a line: line(100, (80, 'N°4.'), (600, 'Madamina,'))."""
    return [Word(text, 90.0, x, y, max(30, 22 * len(text)), H) for x, text in parts]


def page() -> list[Word]:
    """A two-column table of contents like the Leuckart Don Giovanni (left column only is enough)."""
    ws = []
    ws += line(100, (1100, "Register."))
    ws += line(200, (300, "Ouvertura......"), (2400, "3"))
    ws += line(300, (1150, "ATTO"), (1450, "PRIMO."))
    ws += line(420, (100, "N°1."), (450, "Introduzione"), (1200, "21"))
    ws += line(480, (700, "Notte"), (850, "e"), (900, "giorno"), (1060, "faticar....."), (1200, "22"))
    ws += line(530, (700, "Nichts"), (850, "als"), (950, "Plage"))
    ws += line(590, (560, "Rec."), (700, "Leporello,"), (930, "ove"), (1020, "sei?"), (1200, "35"))
    ws += line(640, (700, "Leporello,"), (930, "wo"), (1000, "bist"), (1100, "du?"))
    ws += line(700, (100, "N°4."), (250, "Aria"), (350, "di"), (420, "Lep."), (700, "Madamina,"), (920, "il"),
               (970, "catalogo"), (1200, "62"))
    ws += line(750, (700, "Meine"), (850, "Gnäd'ge"))
    ws += line(810, (100, "N°4."), (250, "Aria"), (700, "Dalla"), (830, "sua"), (900, "pace"), (1200, "129"))
    ws += line(870, (100, "N°5."), (300, "Finale."))
    ws += line(930, (430, "(Andante,"), (600, "3)."), (700, "Tra"), (780, "quest'"), (900, "arbori"), (1200, "162"))
    ws += line(990, (700, "Hinter"), (850, "Bäumen"))
    # the right column, with an appendix below that must be left out
    ws += line(420, (1500, "N°6."), (1700, "Rec.coi"), (1850, "strom."), (2100, "Don"), (2200, "Ottavio,"), (2400, "170"))
    ws += line(480, (2100, "Wie"), (2200, "es"))
    ws += line(1100, (1200, "ANHANG."))
    ws += line(1200, (100, "I."), (200, "Schlussabschnitt"), (900, "des"), (2400, "469"))
    return ws


def test_reading_a_table_of_contents():
    entries = toc.parse([(toc.reading_order(page(), 2600), 2600)])
    got = [(e.act, e.number, e.kind, e.incipit, e.page, e.tempo) for e in entries]
    assert got[0][:3] == (1, None, "overture")
    assert got[1:] == [
        (1, "I", "movement", "Notte e giorno faticar", 22, None),
        (1, "I", "recitativo", "Leporello, ove sei?", 35, None),
        (1, "IV", "aria", "Madamina, il catalogo", 62, None),
        (1, "IVb", "aria", "Dalla sua pace", 129, None),  # the same number again: its small letter was not read
        (1, "V", "movement", "Tra quest' arbori", 162, "Andante"),
        (1, "VI", "recitativo_accompagnato", "Don Ottavio", 170, None),
    ]
    by_incipit = {e.incipit: e for e in entries}
    assert by_incipit["Notte e giorno faticar"].translation == "Nichts als Plage"
    assert by_incipit["Madamina, il catalogo"].singers == "Lep"
    assert not any("Schlussabschnitt" in e.incipit for e in entries)  # the appendix is not part of the opera


def test_kinds_tempos_and_numbers():
    assert toc.kind_of("Rec. coi strom.") == "recitativo_accompagnato"
    assert toc.kind_of("Ree.") == "recitativo"  # how OCR often reads "Rec."
    assert toc.kind_of("Scena ed Aria") == "aria"
    assert toc.kind_of("Duetto con Coro.") == "duetto_con_coro"
    assert toc.tempo_of("(All° assai, C)") == "Allegro assai"
    assert toc.tempo_of("(Andte maestoso, C)") == "Andante maestoso"
    assert toc.tempo_of("(Tempo di Menuetto).") == "Tempo di minuetto"  # as in the library
    assert toc._expected_number("411", 10) == 11  # OCR added a digit
    assert toc._expected_number("12", 11) == 12


def test_cast_names():
    cast = [{"name": _expand(p), "printed": p} for p in ("D. Anna", "D. Elvira", "D. Ottavio", "Leporello", "Zerlina")]
    assert [c["name"] for c in cast] == ["Donna Anna", "Donna Elvira", "Don Ottavio", "Leporello", "Zerlina"]
    assert match_singers("Lep.", cast) == ["Leporello"]
    assert match_singers("D.Elw:", cast) == ["Donna Elvira"]  # an OCR slip
    assert match_singers("Zerl", cast) == ["Zerlina"]
    assert match_singers(None, cast) == []
