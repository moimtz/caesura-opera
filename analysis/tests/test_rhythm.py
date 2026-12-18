from fractions import Fraction

from caesura_analysis.score import rhythm
from caesura_analysis.score.layout import StaffMap
from caesura_analysis.score.symbols import Head


def test_how_long_a_bar_is():
    assert rhythm.metre_length("3/4") == 3
    assert rhythm.metre_length("6/8") == 3
    assert rhythm.metre_length("12/8") == 6
    assert rhythm.metre_length("C") == 4
    assert rhythm.metre_length("C|") == 4
    assert rhythm.metre_length(None) == 4


def test_notes_stand_where_they_are_drawn_and_made_up_rests_fill_the_rest():
    s = StaffMap(index=0, top=100, bottom=140, left=0, right=1000)
    s.noteheads = [Head(100, 120, "filled"), Head(400, 120, "half")]
    found = [(0, 0.0, 30, 0, "filled"), (0, 0.5, 30, 0, "half")]
    events = rhythm.bar(rhythm.heads_of(s, 0, 1000), found, Fraction(4), first=0.0)
    notes = [e for e in events if not e.rest]
    assert [(e.onset, e.length) for e in notes] == [(0, 1), (Fraction(2), 2)]
    made_up = [e for e in events if e.rest]
    assert made_up and not any(e.read for e in made_up)
    assert sum(e.length for e in events) == 4
    assert not rhythm.sums(events, Fraction(4))  # a rest was made up


def test_a_bar_sums_only_with_what_was_read():
    head = Head(0, 0, "filled")
    full = [rhythm.Event(Fraction(0), Fraction(2), [rhythm.Note(30, 0, head)]),
            rhythm.Event(Fraction(2), Fraction(2))]
    assert rhythm.sums(full, Fraction(4))
    assert not rhythm.sums(full[:1], Fraction(4))
    two_voices = full + [rhythm.Event(Fraction(0), Fraction(3), [rhythm.Note(25, 0, head)], voice=2)]
    assert not rhythm.sums(two_voices, Fraction(4))  # the second voice is short
    assert not rhythm.sums([], Fraction(4))
