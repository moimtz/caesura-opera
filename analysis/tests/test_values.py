from fractions import Fraction

import numpy as np

from caesura_analysis.score import rhythm, values
from caesura_analysis.score.layout import StaffMap
from caesura_analysis.score.symbols import Head, Symbol

SP = 20  # pixels a space


def _staff() -> tuple[np.ndarray, StaffMap]:
    """A page without staff lines (as `values.read` gets it) and its staff, lines from y=200 to y=280."""
    return np.zeros((520, 700), bool), StaffMap(index=0, top=200, bottom=280, left=40, right=660)


def _head(page: np.ndarray, x: int, y: int) -> Head:
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    page |= ((xx - x) / (0.6 * SP)) ** 2 + ((yy - y) / (0.5 * SP)) ** 2 <= 1
    return Head(x, y, "filled")


def _stem_up(page: np.ndarray, x: int, y: int, length: float = 3.5) -> int:
    """A stem from the right of a head at (x, y), going up: the x of the stem and the y of its tip."""
    sx, tip = x + int(0.55 * SP), int(y - length * SP)
    page[tip:y + 2, sx - 1:sx + 2] = True
    return sx


def test_a_quarter_two_beamed_eighths_and_a_dotted_quarter():
    page, s = _staff()
    heads = []
    h = _head(page, 120, 250)
    _stem_up(page, 120, 250)
    heads.append(h)
    xs = []
    for x in (220, 300):  # two eighths under one beam
        heads.append(_head(page, x, 250))
        xs.append(_stem_up(page, x, 250))
    tip = int(250 - 3.5 * SP)
    page[tip:tip + int(0.5 * SP), xs[0]:xs[1] + 2] = True
    heads.append(_head(page, 420, 250))
    _stem_up(page, 420, 250)
    dot = Symbol("dot", (445, 235, 455, 245))  # in the space above a head on a line
    found = values.read(page, s, heads, [dot])
    assert [c.x for c in found.chords] == [120, 220, 300, 420]
    assert [c.beams for c in found.chords] == [0, 1, 1, 0]
    assert found.chords[1].group == found.chords[2].group >= 0
    assert [c.dots for c in found.chords] == [0, 0, 0, 1]
    assert [c.value for c in found.chords] == [1, Fraction(1, 2), Fraction(1, 2), Fraction(3, 2)]


def test_a_rest_and_a_grace_note():
    page, s = _staff()
    grace = _head(page, 150, 250)
    grace.grace = True
    _stem_up(page, 150, 250, 2.6)
    note = _head(page, 200, 250)
    _stem_up(page, 200, 250)
    rest = Symbol("rest_quarter", (290, 230, 310, 270))
    found = values.read(page, s, [grace, note], [rest])
    assert [c.grace for c in found.chords] == [True, False]
    assert [(q.kind, q.value) for q in found.rests] == [("rest_quarter", 1)]


def _chord(x: int, beams: int = 0, dots: int = 0, tuplet: int = 0, grace: bool = False) -> values.Chord:
    return values.Chord([Head(x, 100, "filled", grace=grace)], x, beams=beams, dots=dots, tuplet=tuplet)


def test_a_bar_follows_its_written_values():
    chords = [_chord(10, beams=1), _chord(20, beams=1), _chord(30, grace=True), _chord(40)]
    rests = [values.Rest("rest_quarter", 50, 100)]
    notes = {id(h): rhythm.Note(30, 0, h) for c in chords for h in c.heads}
    events = rhythm.read_bar(chords, rests, notes, Fraction(3))
    assert [(e.onset, e.length, e.grace) for e in events] == [
        (0, Fraction(1, 2), False), (Fraction(1, 2), Fraction(1, 2), False), (1, 0, True), (1, 1, False), (2, 1, False)]
    assert rhythm.sums(events, Fraction(3))
    assert rhythm.read_bar(chords, rests, notes, Fraction(2)) is None  # it overruns a bar of 2/4


def test_a_triplet_cut_short_is_not_filled_with_rests():
    chords = [_chord(10, beams=1, tuplet=3), _chord(20, beams=1, tuplet=3)]
    notes = {id(h): rhythm.Note(30, 0, h) for c in chords for h in c.heads}
    assert rhythm.read_bar(chords, [], notes, Fraction(2)) is None


def test_the_metre_is_guessed_from_what_bars_add_up_to():
    s = StaffMap(index=0, top=100, bottom=140, left=0, right=1000)
    s.values = values.Values([_chord(x, beams=1) for x in range(10, 400, 25)])  # sixteen eighths in four bars
    edges = [(0, 100), (100, 200), (200, 300), (300, 400)]
    assert rhythm.guess_time([(s, edges)]) == "2/4"
    s.values = values.Values([_chord(10, beams=1)])
    assert rhythm.guess_time([(s, edges)]) is None  # too few bars agree


def test_two_voices_are_read_when_one_does_not_add_up():
    def chord(x: int, y: int, up: bool, beams: int = 0) -> values.Chord:
        return values.Chord([Head(x, y, "filled")], x, stem_x=x, tip=y, up=up, beams=beams)

    upper = [chord(10, 100, True), chord(30, 100, True)]  # two quarters, stems up
    lower = [chord(10, 130, False, 1), chord(20, 130, False, 1), chord(30, 130, False)]  # two eighths and a quarter
    notes = {id(h): rhythm.Note(30, 0, h) for c in upper + lower for h in c.heads}
    events = rhythm.read_voices(upper + lower, [], notes, Fraction(2), middle=115, sp=10)
    assert {e.voice for e in events} == {1, 2}
    assert rhythm.sums(events, Fraction(2))
    assert [(e.onset, e.length) for e in events if e.voice == 2] == [(0, Fraction(1, 2)), (Fraction(1, 2), Fraction(1, 2)),
                                                                      (1, 1)]
    one = [chord(10, 100, True), chord(30, 130, False)]  # stems that turn with the pitch: still one voice
    notes = {id(h): rhythm.Note(30, 0, h) for c in one for h in c.heads}
    assert {e.voice for e in rhythm.read_voices(one, [], notes, Fraction(2), middle=115, sp=10)} == {1}


def test_the_time_of_each_bar():
    two, three = Fraction(2), Fraction(3)
    # a sign misread (2/4 taken for 4/4): the bars that follow it add up to 2/4
    times, reasons = rhythm.metres(None, ["4/4", None, None, None], [two, two, two, None])
    assert times == ["2/4"] * 4 and reasons
    # a change that no sign shows, once three bars in a row agree on it
    times, _ = rhythm.metres("2/4", [None] * 5, [two, three, three, three, None])
    assert times == ["2/4", "3/4", "3/4", "3/4", "3/4"]
    # one odd bar is not a change
    times, reasons = rhythm.metres("2/4", [None] * 4, [two, three, two, two])
    assert times == ["2/4"] * 4 and not reasons
    # a sign that its bars bear out stays
    assert rhythm.metres("2/4", [None, "3/4", None], [two, three, None])[0] == ["2/4", "3/4", "3/4"]


def test_labels_of_the_rhythm_check():
    from caesura_analysis.score import rhythmcheck

    head = Head(0, 0, "filled")
    note = rhythm.Event(Fraction(0), Fraction(3, 4), [rhythm.Note(30, 0, head)], value=Fraction(1, 2), dots=1)
    assert rhythmcheck.label(note) == "8."
    triplet = rhythm.Event(Fraction(0), Fraction(1, 6), [rhythm.Note(30, 0, head)], value=Fraction(1, 4), tuplet=3)
    assert rhythmcheck.label(triplet) == "16³"
    assert rhythmcheck.label(rhythm.Event(Fraction(0), Fraction(1), value=Fraction(1))) == "s4"
    assert rhythmcheck.label(rhythm.Event(Fraction(0), Fraction(3))) == "s compás"
    grace = rhythm.Event(Fraction(0), Fraction(0), [rhythm.Note(30, 0, head)], value=Fraction(1, 2), grace=True)
    assert rhythmcheck.label(grace) == "a8"
