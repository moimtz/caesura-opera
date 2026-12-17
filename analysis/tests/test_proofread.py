"""The rules that correct what was read, and the ones that say why a cut is where it is."""

import numpy as np

from caesura_analysis.score import proofread, report
from caesura_analysis.score.layout import PageMap, StaffMap, SystemMap
from caesura_analysis.score.symbols import Head
from caesura_analysis.tasks.score_cuts import reasons

BAND = (("flute", "G"), ("clarinet", "G"), ("violin", "G"), ("viola", "C"), ("cello_bass", "F"))


def _page(page: int, keys: list[int], clefs: dict[int, str | None] | None = None, time: str | None = None) -> PageMap:
    """A page with a system for each key, all its staves in that key (the clarinet in B flat, two sharps more)."""
    pm = PageMap(page, 1000, 1400, 300)
    for y, key in enumerate(keys):
        first = len(pm.staves)
        for k, (name, clef) in enumerate(BAND):
            s = StaffMap(first + k, 100 * k + 600 * y, 100 * k + 600 * y + 40, 50, 900, y, instrument=name, instrument_conf=0.9,
                         clef=(clefs or {}).get(first + k, clef), key=key + 2 * (name == "clarinet"), time=time if not y else None)
            s.tuned_in = "B" if name == "clarinet" else None
            pm.staves.append(s)
        pm.systems.append(SystemMap(y, list(range(first, first + len(BAND))), 600 * y, 600 * y + 440, 50, 900))
    return pm


def test_a_key_holds_until_another_is_printed():
    maps = [_page(0, [-1, -1]), _page(1, [0, -1]), _page(2, [-1, 2]), _page(3, [2, 2]), _page(4, [2, 2])]
    marks = proofread.proofread(maps)
    assert {(m.rule, m.page, m.system) for m in marks} >= {("key_holds", 1, 0)} and {m.page for m in marks} == {1}
    assert [s.key for s in maps[1].staves[:5]] == [-1, 1, -1, -1, -1]
    assert maps[2].staves[-1].key == 2  # a new key that stays is no mistake


def test_one_staff_has_the_key_of_the_others():
    maps = [_page(p, [3, 3]) for p in range(3)]
    maps[1].staves[2].key = 1
    maps[1].staves[6].key = 0  # the clarinet in B flat
    marks = proofread.proofread(maps)
    assert {(m.rule, m.staff, m.now) for m in marks} == {("key_of_system", 2, 3), ("key_of_transposing", 6, 5)}


def test_an_edition_that_prints_the_key_only_at_the_top_of_the_left_page():
    maps = [_page(p, [-2 if p % 2 == 0 else 0, 0]) for p in range(60)]
    marks = proofread.proofread(maps)
    assert {m.rule for m in marks} <= {"key_left_out", "key_of_transposing"}
    assert all(s.key == -2 for m in maps for s in m.staves if s.instrument != "clarinet")


def test_clefs_not_seen_are_the_usual_ones_and_doubtful_ones_are_only_told():
    maps = [_page(0, [0], {2: None, 3: "C4"})]
    marks = {m.staff: m for m in proofread.proofread(maps)}
    assert maps[0].staves[2].clef == "G" and marks[2].done
    assert maps[0].staves[3].clef == "C4" and not marks[3].done and marks[3].now == "C"


def test_whole_notes_in_a_short_bar_tell_of_a_missed_time():
    maps = [_page(0, [0], time="3/4"), _page(1, [0])]
    for s in maps[1].staves:
        s.noteheads = [Head(300, s.top, "whole")]
    marks = proofread.proofread(maps)
    assert [(m.rule, m.page, m.done) for m in marks] == [("note_too_long", 1, False)]


def test_every_rule_is_explained():
    assert set(proofread.weights()) == set(report.RULES)


def test_the_rules_learn_their_weight_and_say_why():
    rng, names = np.random.default_rng(0), list(reasons.RULES)
    true = (rng.random((300, len(names))) < 0.3).astype(np.float32)
    cuts = (true[:, names.index("double_meter")] > 0) & (true[:, names.index("phrase_goes_on")] == 0)
    learnt = reasons.learn([true[:150], true[150:]], [cuts[:150], cuts[150:]])
    place = np.zeros(len(names), np.float32)
    place[[names.index("double_meter"), names.index("phrase_goes_on")]] = 1
    assert learnt.points["double_meter"] > 1 > 0 > learnt.points["phrase_goes_on"]
    assert learnt.why(place)[0][0] == "double_meter" and "phrase_goes_on" not in dict(learnt.why(place))
