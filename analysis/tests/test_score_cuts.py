"""Cuts with the score: following a recording, the places to cut, their names, and the table of contents."""

import itertools
import json
from pathlib import Path

import numpy as np
import pytest

from caesura_analysis.score import toc
from caesura_analysis.score.changes import Change
from caesura_analysis.score.layout import PageMap, StaffMap, SystemMap, TextItem
from caesura_analysis.score.pitches import Bar
from caesura_analysis.tasks.audio_cuts import features
from caesura_analysis.tasks.score_cuts import assemble, chooser, contents, ending, events, follow, places, shown
from caesura_analysis.tasks.score_cuts.join import bar_times


def _bars(count, seed=1):
    rng = np.random.default_rng(seed)
    return [Bar(k // 8, 0, 0, 100, 0, [(0.25 * c, int(p), "filled") for c in range(4) for p in rng.choice(12, 3, False)])
            for k in range(count)]


def test_the_walk_follows_and_waits_and_jumps():
    """Two seconds a bar; applause (silence for the walk) after bar 20; bars 40 to 59 are not played."""
    bars = _bars(100)
    rows = follow.score_rows(bars)
    played = [*range(0, 20), *[None] * 10, *range(20, 40), *range(60, 100)]
    audio = np.concatenate([np.zeros((4, 12), np.float32) if k is None else rows[k * 4:k * 4 + 4] for k in played])
    audio = audio + np.random.default_rng(2).normal(0, 0.05, audio.shape) * (np.abs(audio).sum(axis=1, keepdims=True) > 0)
    walk = follow.walk(rows, audio.astype(np.float32), np.arange(0, 100, 4) * 4)
    times = bar_times(walk, 100)
    assert abs(times[10] - 20) <= 1.5 and abs(times[30] - (60 + 20)) <= 2
    assert abs(times[80] - (played.index(80) * 2)) <= 2  # found again after the bars left out


def _page(page, texts=(), staves=2):
    ss = [StaffMap(k, 100 + 200 * k, 164 + 200 * k, 50, 1050, system=0, barlines=[300, 550, 800, 1048], clef="G",
                   header_end=100) for k in range(staves)]
    systems = [SystemMap(0, list(range(staves)), 100, 164 + 200 * (staves - 1), 50, 1050)] if staves else []
    return PageMap(page, 1100, 800, 300, number=str(page + 1), staves=ss, systems=systems, texts=list(texts))


def _text(text, role, zone="above_system", x=60, staff=None):
    return TextItem(text, (x, 40, x + 200, 70), zone, role, 0, staff, 90.0)


def test_the_score_tells_its_events():
    maps = [_page(0), _page(1, staves=0),  # a cover with lines, and a page of text: not music
            _page(2, [_text("ATTO PRIMO", "heading", "top"), _text("N° 1. Duettino", "heading", "top")]),
            _page(3, [_text("Allegro", "tempo", x=560)]), _page(4), _page(5, [_text("N° 2. Aria", "heading")])]
    score = events.read(maps, doubles={4: [(0, 550)]})
    assert score.bars[0].page == 2
    found = {(e.kind, e.value, score.bars[e.bar].page, score.bars[e.bar].x0) for e in score.events if e.kind != "key"}
    assert ("number", "I", 2, 90) in {(k, v, p, x if k != "number" else 90) for k, v, p, x in found}
    assert any(k == "number" and v == "II" and p == 5 for k, v, p, _ in found)
    assert any(k == "tempo" and p == 3 and x == 550 for k, _, p, x in found)  # in the middle of the system
    assert any(k == "double" and p == 4 and x == 550 for k, _, p, x in found)  # what follows the double bar


def test_the_bars_that_sound_have_their_place_on_the_page():
    score = events.read([_page(k) for k in range(3)])
    count = len(score.bars)
    rows = np.array([k for k in range(count * 4) if not 4 * 4 <= k < 6 * 4])  # bars 4 and 5 are not played
    found = shown.bars(score, follow.Walk(rows, np.ones(len(rows))))
    assert len(found) == count and found[0][:2] == [0.0, 1] and found[-1][1] == 3
    assert [k for k, b in enumerate(found) if b[0] is None] == [4, 5]
    heard = [b[0] for b in found if b[0] is not None]
    assert heard == sorted(heard)
    score.announced = {(0, 0, score.bars[3].x0)}  # a courtesy sign after the last barline of the first page
    assert len(shown.bars(score, follow.Walk(rows, np.ones(len(rows))))) == count - 1
    time, page, left, top, right, bottom = found[1]
    assert (time, page) == (2.0, 1) and (left, right) == pytest.approx((300 / 1100, 550 / 1100), abs=1e-3)
    assert (top, bottom) == pytest.approx((100 / 800, 364 / 800), abs=1e-3)


def _recording(parts):
    """Frames from (seconds, level, flatness)."""
    level = np.concatenate([np.full(int(s / 0.05), v, np.float32) for s, v, _ in parts])
    flat = np.concatenate([np.full(int(s / 0.05), f, np.float32) for s, _, f in parts])
    return features.Frames(0.05, level, flat, np.ones((len(level), 12), np.float32) / 12, np.zeros((len(level), 8), np.float32))


def test_the_cut_goes_after_the_chord_or_after_the_applause():
    music, hush, clapping = (-20, 0.01), (-60, 0.01), (-25, 0.5)
    sound = ending.hear(_recording([(30, *music), (4, *hush), (30, *music)]))
    assert 30.5 <= ending.moment(sound, 30.2) <= 31.5  # the chord has died away
    assert ending.moment(sound, 15.0) == 15.0  # music that goes on: nothing to move to
    sound = ending.hear(_recording([(30, *music), (0.4, *hush), (30, *music)]))
    assert 30.0 < ending.moment(sound, 30.0) <= 30.4  # a short pause: before the next sound
    sound = ending.hear(_recording([(30, *music), (1, *hush), (9, *clapping), (3, *hush), (30, *music)]))
    assert 39.5 <= ending.moment(sound, 32.0) <= 42.0  # when the applause ends


def test_the_table_of_contents_is_placed_by_its_words():
    maps = [_page(k) for k in range(12)]
    bars = [b for k in range(12) for b in [Bar(k, 0, 0, 100)] * 4]
    words = ["notte e giorno faticar", "ah chi mi dice mai", "madamina il catalogo", "la ci darem la mano", "batti batti o bel masetto",
             "fin chan dal vino", "vedrai carino", "deh vieni alla finestra", "mi tradi quell alma"]
    sung = [events.Sung(4 * k + 2, w, None, "it", 4) for k, w in enumerate(words, 1)]
    listed = [{"label": None, "sections": [{"kind": "overture", "incipit": "", "printed_page": None, "tempo_marking": None}]}]
    listed += [{"label": f"N{k}", "sections": [{"kind": "aria", "incipit": w.capitalize(), "printed_page": k + 1,
                                               "tempo_marking": None}]} for k, w in enumerate(words, 1)]
    found = contents.locate({"acts": [{"index": 1, "numbers": listed}]}, maps, sung, bars)
    assert [e.bar for e in found] == [0, *[4 * k + 2 for k in range(1, 10)]]
    german = [{**n, "sections": [{**n["sections"][0], "incipit": "Schön ist die Nacht und Tag"}]} for n in listed[1:]]
    assert contents.locate({"acts": [{"index": 1, "numbers": german}]}, maps, sung, bars) == []  # another language


def _learnt():
    """Places with a number of kinds: those with a new number or forces are cuts, two seconds after the score says."""
    rng = np.random.default_rng(0)
    table = 2 + rng.random((300, len(places.PLACE_NAMES))).astype(np.float32)
    cut = rng.random(300) < 0.4
    table[:, places.PLACE_NAMES.index("forces")] = cut
    found = [places.Place(40.0 * k + 50, 40.0 * k + 50, k, {"forces"} if c else {"key"}, []) for k, c in enumerate(cut)]
    times = np.concatenate([[p.time + d for d in (-4, 0, 2, 6)] for p in found])
    owner = np.repeat(np.arange(300), 4)
    rows = np.zeros((1200, len(places.NAMES)), np.float32)
    rows[:, :len(places.PLACE_NAMES)] = table[owner]
    rows[:, places.NAMES.index("gap")] = np.tile([-4, 0, 2, 6], 300)
    rows[:, places.NAMES.index("pause_length")] = np.tile([0, 0, 1, 0], 300)
    return found, table, places.Pairs(times, owner, rows), [p.time + 2 for p, c in zip(found, cut) if c]


def test_the_choosers_learn_where_and_when(tmp_path):
    found, table, near, true = _learnt()
    model = chooser.learn([chooser.Example(found, table, near, true)], ["test"])
    cuts = model.cuts(found, table, near)
    assert [c.time for c in cuts] == pytest.approx(true)
    sure = places.Place(12100.0, 12100.0, 9, {"number"}, [])  # a number is a section though nothing was learnt of it
    more = model.cuts([*found, sure], np.vstack([table, np.full((1, table.shape[1]), 2, np.float32)]), near)
    assert more[-1].time == 12100.0
    model.save(tmp_path / "m.pkl")
    assert len(chooser.Chooser.load(tmp_path / "m.pkl").cuts(found, table, near)) == len(cuts)


def test_sections_get_their_names():
    bars = [Bar(k, 0, 0, 100) for k in range(40)]
    entry = contents.Entry(20, 1, "IV", "aria", "Madamina, il catalogo è questo", None, ["Leporello"], 1.0)
    evs = [events.Event(0, "number", "N° 1. Preludio", "I", "prelude"), events.Event(10, "number", "N° 2. Duetto", "II", "duetto"),
           events.Event(10, "tempo", "All°assai, 3/4"), events.Event(15, "tempo", "Recitativo"), events.Event(20, "contents", "x", "IV", "aria", entry)]
    sung = [events.Sung(11, "Notte e giorno faticar, per chi nulla sa gradir", "LEPORELLO", "it", 8),
            events.Sung(15, "Leporello, ove sei? Son qui", "D. GIOVANNI", "it", 5)]
    score = events.Score(bars, evs, sung, np.array([0]), np.full(40, 5), np.zeros(40, bool), ["Leporello", "Don Giovanni"])
    walk = follow.Walk(np.arange(0, 160), np.ones(160))
    cuts = [chooser.Cut(t, 0.9, places.Place(t, t, b, {e.kind for e in evs if e.bar == b}, [e for e in evs if e.bar == b]))
            for t, b in ((20.0, 10), (30.0, 15), (40.0, 20))]
    result = assemble.sections(score, walk, cuts, 80.0)
    numbers = result["acts"][0]["numbers"]
    assert [n["label"] for n in numbers] == ["I", "II", "IV"]
    flat = [s for n in numbers for s in n["sections"]]
    assert [s["kind"] for s in flat] == ["prelude", "duetto", "recitativo", "aria"]
    assert [s["incipit"] for s in flat] == ["", "Notte e giorno faticar, per chi nulla sa", "Leporello, ove sei?",
                                            "Madamina, il catalogo è questo"]
    assert flat[3]["singers"] == ["Leporello"] and (flat[3]["start"], flat[3]["end"]) == (40.0, 80.0)


@pytest.mark.parametrize("printed, written", [("All°assai", "Allegro assai"), ("And'emaestoso", "Andante maestoso"),
                                              ("Allegro con brio ♩ = 120", "Allegro con brio"), ("Tempo di Menuetto", "Tempo di minuetto"),
                                              ("Molto all'", "Molto all'"), ("", None), ("Andante sostenuto j", "Andante sostenuto"), ("Vivace jd", "Vivace"), ("D", None)])
def test_tempos_as_titles_write_them(printed, written):
    assert assemble.tidy_tempo(printed) == written


def test_labels_stand_for_characters():
    cast = ["Don Giovanni", "Donna Anna", "Leporello", "Rigoletto"]
    assert [assemble.singer_of(x, cast) for x in ("R.", "Rig.", "LEPORELLO", "D. ANNA", "D.G.", "Viol.", None)] == \
        ["Rigoletto", "Rigoletto", "Leporello", "Donna Anna", "Don Giovanni", None, None]


@pytest.mark.parametrize("read, written", [
    ("(O mio bab - bino ca - ro,", "O mio bab bino ca ro"), ("Povero Buo.......so! ah", "Povero Buo so!"),
    ("— Fi - ren - ze è come un albero fio|rito", "Fi ren ze è come un albero fio"), ("Sola, sola in bujo loco", "Sola, sola in bujo loco"),
    ("Avete torto!.. È fine", "Avete torto!")])
def test_the_first_words_lose_what_is_not_sung(read, written):
    assert assemble.clean_incipit(read) == written


def test_a_name_read_badly_is_not_another_character():
    labels = ["SCHICCHI"] * 9 + ["SIMONE"] * 6 + ["SCHICCH"] * 3 + ["SCHICCRI"] * 2 + ["NELLA"] * 4 + ["GHERARDO"] * 3 + ["GHER"] * 5
    score = events.Score([], [], [events.Sung(0, "x", label, "it") for label in labels], np.array([0]), np.zeros(0), np.zeros(0))
    assert assemble.cast_of(score) == ["Schicchi", "Simone", "Gher", "Nella"]


def test_a_double_barline_with_a_new_meter_begins_a_section():
    maps = [_page(0), _page(1), _page(2)]
    maps[2].staves[0].time = "3/4"
    doubles = {0: [(0, 550)], 1: [(0, 300), (0, 1048)]}
    signs = {1: [Change(0, 300, 340, "6/8")]}
    score = events.read(maps, doubles)
    found = events.new_meters(maps, score.bars, doubles, signs)
    assert sorted((score.bars[k].page, score.bars[k].x0) for k in found) == [(1, 300), (2, score.bars[8].x0)]  # not the one of page 1


def test_without_numbers_the_best_places_are_taken():
    """Nothing is sure for the chooser, yet an opera of ten minutes is not one section."""
    found, table, near, true = _learnt()
    model = chooser.learn([chooser.Example(found, table, near, true)], ["test"])
    quiet = [k for k, p in enumerate(found) if p.kinds == {"key"}][:40]  # places that are no cut for what was learnt
    few = [places.Place(60.0 * i + 60, 60.0 * i + 60, i, {"key"}, []) for i in range(len(quiet))]
    none = places.Pairs(np.array([0.0]), np.array([-1]), np.zeros((1, len(places.NAMES)), np.float32))
    cuts = model.cuts(few, table[quiet], none)
    assert len(cuts) == pytest.approx(40 * 60 / chooser.SPARSE, abs=1)
    few[5].new_meter = True
    assert few[5] in [c.place for c in model.cuts(few, table[quiet], none)]


def test_every_kind_is_one_the_project_accepts():
    """The catalogue may number a part without saying what it is: its kind is then an empty text, which no project takes."""
    contract = Path(__file__).resolve().parents[2] / "shared" / "contracts" / "project.schema.json"
    accepted = set(json.loads(contract.read_text(encoding="utf-8"))["$defs"]["SectionKind"]["enum"])
    read = [None, "", "other", *(kind for _, kind in toc.KINDS)]
    for listed, titled, number_kind in itertools.product(read, repeat=3):
        for dry, new_number in itertools.product((False, True), repeat=2):
            assert assemble._kind(listed, titled, dry, new_number, number_kind) in accepted
    assert assemble._kind("", None, False, True, "") == "movement"
    assert assemble._kind("", None, True, True, "") == "recitativo"
