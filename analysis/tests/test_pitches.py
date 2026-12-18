"""The notes of a bar: clef, key, accidentals that hold until the barline, and transposing instruments."""

from caesura_analysis.score.layout import PageMap, StaffMap, SystemMap
from caesura_analysis.score.pitches import bars, tuning
from caesura_analysis.score.symbols import Head, Symbol

SP = 16


def _page(clef, heads, key=0, tuned_in=None, symbols=()):
    s = StaffMap(0, 100, 100 + 4 * SP, 50, 1050, system=0, barlines=[500, 1048], clef=clef, key=key, tuned_in=tuned_in,
                 header_end=110)
    s.noteheads = [Head(x, int(100 + pos * SP), kind) for x, pos, kind in heads]
    s.symbols = list(symbols)
    return PageMap(0, 1100, 400, 300, staves=[s], systems=[SystemMap(0, [0], 100, 164, 50, 1050)])


def _pitches(pm):
    return [[p for _, p, _ in b.notes] for b in bars(pm)]


def test_clefs_give_the_note():
    # the second line from below: G in G clef, B in F clef, F in alto, and middle C on the soprano's first line
    assert _pitches(_page("G", [(200, 3, "filled")])) == [[7], []]
    assert _pitches(_page("F", [(200, 3, "filled")])) == [[11], []]
    assert _pitches(_page("C", [(200, 2, "filled")])) == [[0], []]
    assert _pitches(_page("C1", [(200, 4, "filled")])) == [[0], []]
    assert _pitches(_page("C4", [(200, 1, "filled")])) == [[0], []]


def test_key_and_accidentals():
    flats = _page("G", [(200, 2, "filled"), (300, 0.5, "filled")], key=-2)  # B flat, E flat
    assert _pitches(flats)[0] == [10, 3]
    natural = Symbol("natural", (270, int(100 + 2 * SP - 12), 284, int(100 + 2 * SP + 12)))
    marked = _page("G", [(200, 2, "filled"), (300, 2, "filled"), (400, 2, "filled"), (700, 2, "filled")], key=-2,
                   symbols=[natural])
    assert _pitches(marked) == [[10, 11, 11], [10]]  # the natural holds until the barline


def test_transposing_instruments_sound():
    assert tuning("Sib") == 10 and tuning("Mib") == 3 and tuning("La") == 9 and tuning("Do") == 0 and tuning("G") == 7
    assert _pitches(_page("G", [(200, 2.5, "filled")], tuned_in="Sib"))[0] == [7]  # written A sounds G


def test_a_clef_inside_the_staff_counts_from_there():
    pm = _page("G", [(200, 3, "filled"), (420, 3, "filled")])
    pm.staves[0].clefs = [(400, "F")]
    assert _pitches(pm)[0] == [7, 11]  # G in G clef, then B in F clef


def test_an_accidental_belongs_to_one_note():
    """A flat before B, and an A right after it half a space lower: only the B is flat."""
    y = int(100 + 2 * SP)
    flat = Symbol("flat", (270, y - int(0.72 * 36), 282, y + 36 - int(0.72 * 36)))
    assert _pitches(_page("G", [(300, 2, "filled"), (318, 2.5, "filled")], symbols=[flat]))[0] == [10, 9]
