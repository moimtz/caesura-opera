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


def test_a_tremolo_slash_is_not_a_flag():
    page, s = _staff()
    heads = [_head(page, x, 250) for x in (150, 300)]
    for x in (150, 300):
        sx = _stem_up(page, x, 250)
        mid = int(250 - 2.8 * SP)
        page[mid:mid + int(0.4 * SP), sx - SP:sx + SP] = True  # a stroke across the stem
    slash = Symbol("tremolo_1", (150 + int(0.55 * SP) - 12, 250 - int(2.8 * SP) - 6, 150 + int(0.55 * SP) + 12,
                                 250 - int(2.8 * SP) + 10))
    found = values.read(page, s, heads, [slash])
    assert [c.value for c in found.chords] == [1, Fraction(1, 2)]  # the marked one keeps its quarter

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


def test_a_bar_takes_the_rhythm_of_a_staff_with_the_same_columns():
    from collections import Counter

    eighth = rhythm.Event(Fraction(0), Fraction(1, 2), [rhythm.Note(30, 0, Head(10, 0, "filled"))], x=10,
                          value=Fraction(1, 2))
    quarter_rest = rhythm.Event(Fraction(0), Fraction(1), x=40, value=Fraction(1))
    beamed = values.Chord([Head(10, 0, "filled")], 10, stem_x=10, tip=0, up=True, beams=0, group=3)
    alone = values.Chord([Head(10, 0, "filled")], 10, stem_x=10, tip=0, up=True, beams=1, group=4)
    groups = Counter({3: 2, 4: 1})
    assert rhythm._may_take(beamed, eighth, groups)  # a quarter as read becomes the eighth above it
    quarter = rhythm.Event(Fraction(0), Fraction(1), [rhythm.Note(30, 0, Head(10, 0, "filled"))], x=10, value=Fraction(1))
    assert not rhythm._may_take(alone, quarter, groups)  # a note with its own flag does not become longer
    assert rhythm._may_take(values.Rest("rest_quarter", 40, 0), quarter_rest, groups)
    assert not rhythm._may_take(values.Rest("rest_8th", 40, 0), quarter_rest, groups)  # rests must agree


def test_a_rest_off_its_place_means_two_voices():
    up = values.Chord([Head(10, 100, "filled")], 10, stem_x=16, tip=60, up=True, beams=0)
    down = values.Chord([Head(40, 125, "filled")], 40, stem_x=34, tip=165, up=False, beams=0)
    low_rest = values.Rest("rest_quarter", 10, 135)  # a voice's rest two spaces below the middle (115)
    assert rhythm._voices([up, down], [low_rest], middle=115, sp=10, room=Fraction(2)) is not None
    mid_rest = values.Rest("rest_quarter", 10, 115)  # in its place: one voice
    assert rhythm._voices([up, down], [mid_rest], middle=115, sp=10, room=Fraction(2)) is None


def test_col_parte_names():
    from caesura_analysis.score import layout

    assert layout._instrument("uelli") == "cello" and layout._instrument("bassi") == "double_bass"
    assert layout._instrument("fagotti") == "bassoon" and layout._instrument("legno") == ""
    assert layout._directive(["7", "1", "vol", "gelli", "4"]) == ("col", "cello")  # "Col Celli" as a scan reads it
    assert layout._directive(["coi", "bassi"]) == ("col", "double_bass")
    assert layout._directive(["col", "legno"]) is None  # a way to play, not a part
    assert layout._directive(["tacet"]) == ("tacet", None)
    assert layout._directive(["dolce"]) is None


def test_a_doubling_lasts_until_the_staff_plays_its_own_notes():
    s = StaffMap(index=0, top=100, bottom=140, left=0, right=1000)
    s.instrument = "double_bass"
    s.doubles = "cello"
    carried: dict = {}
    assert rhythm.doubling(s, carried) == "cello"
    later = StaffMap(index=5, top=600, bottom=640, left=0, right=1000)  # the same instrument in the next system
    later.instrument, later.values = "double_bass", values.Values()
    assert rhythm.doubling(later, carried) == "cello"
    later.values = values.Values([values.Chord([Head(10, 620, "filled")], 10, stem_x=16, tip=580, up=True)])
    assert rhythm.doubling(later, carried) is None  # notes of its own: the doubling is over


def test_two_lines_run_together_are_cut_apart():
    from caesura_analysis.score import pages

    fill = np.zeros(40)
    for y in (10, 11, 12, 13, 14, 15, 16):  # two lines at 10-11 and 15-16 with notes between them
        fill[y] = 0.8
    fill[13] = 0.45
    parts = pages._split_lines(np.arange(10, 17), fill, 5.0)
    assert len(parts) == 2
    assert len(pages._split_lines(np.arange(10, 13), fill, 5.0)) == 1  # one line, as thick as lines are


def test_two_values_on_one_stem_are_two_voices():
    half, black = Head(10, 100, "half"), Head(10, 120, "filled")
    shared = values.Chord([half, black], 10, stem_x=16, tip=60, up=True, beams=0)
    quarter = values.Chord([Head(30, 120, "filled")], 30, stem_x=24, tip=160, up=False, beams=0)
    notes = {id(h): rhythm.Note(30, 0, h) for h in (half, black, *quarter.heads)}
    events = rhythm.read_voices([shared, quarter], [], notes, Fraction(2), middle=115, sp=10)
    assert rhythm.sums(events, Fraction(2))
    assert [(e.voice, e.length) for e in events] == [(1, 2), (2, 1), (2, 1)]  # a half above two quarters


def test_a_whole_note_beside_a_stemmed_chord_is_another_voice():
    whole = values.Chord([Head(10, 100, "whole")], 10)
    halves = [values.Chord([Head(x, 125, "half")], x, stem_x=x - 6, tip=165, up=False) for x in (12, 50)]
    split = rhythm._voices([whole, *halves], [], middle=115, sp=10, room=Fraction(4))
    assert split is not None
    (high, _), (low, _) = split
    assert high == [whole] and low == halves


def test_a_rest_alone_in_a_bar_fills_it():
    for kind in ("rest_whole", "rest_half"):
        events = rhythm.read_bar([], [values.Rest(kind, 50, 230)], {}, Fraction(4))
        assert [(e.onset, e.length) for e in events] == [(0, 4)]
    events = rhythm.read_bar([], [values.Rest("rest_quarter", 50, 230)], {}, Fraction(4))
    assert events is None or sum(e.length for e in events) == 4  # a quarter rest alone is not stretched


def test_beams_run_together_count_by_the_edition_beam():
    """A dark print: each beam nine tenths of a space thick; two run together are counted by that, not as three."""
    page, s = _staff()
    heads, xs = [], []
    for x in (70, 110, 170, 210, 270, 310, 370, 410, 470, 510, 570, 610):
        heads.append(_head(page, x, 250))
        xs.append(_stem_up(page, x, 250))
    tip = int(250 - 3.5 * SP)
    for i in range(0, 12, 2):
        thick = 1.9 if i == 10 else 0.9  # the last pair: two beams, the gap between them filled by the scan
        page[tip:tip + int(thick * SP), xs[i]:xs[i + 1] + 2] = True
    found = values.read(page, s, heads, [])
    assert [c.beams for c in found.chords] == [1] * 10 + [2, 2]


def test_the_network_count_of_beams_at_a_tip_is_taken():
    page, s = _staff()
    heads, xs = [], []
    for x in (200, 260):
        heads.append(_head(page, x, 250))
        xs.append(_stem_up(page, x, 250))
    tip = int(250 - 3.5 * SP)
    page[tip:tip + int(0.5 * SP), xs[0]:xs[1] + 2] = True  # one beam drawn
    mark = Symbol("beam_2", (xs[1] - 8, tip - 8, xs[1] + 8, tip + 8), 0.9)  # the network sees two at the second tip
    found = values.read(page, s, heads, [mark])
    assert [c.beams for c in found.chords] == [1, 2]
