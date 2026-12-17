"""The catalogue's parts and the heard words, laid on the text of a score."""

import numpy as np

from caesura_analysis.score.pitches import Bar
from caesura_analysis.tasks.score_cuts import assemble, events, follow, known, words

LINES = ["Povero Buoso Povero cugino", "O Simone che cosa fai", "Se tutto andra come si speras", "Firenze e come un albe ro fiorito", "Avete torto avete torto",
         "O mio babbino ca ro mi piace e bello", "Datemi il testamen to presto", "Era eguale la voce Tale e quale", "Addio Firenze addio cielo divino",
         "Lauretta mia staremo sempre qui", "Ditemi voi signori se i quattrini"]


def _sung():
    return [events.Sung(4 * k, text, "SCHICCHI" if k % 2 else "RINUC", "it", 4, 4 * k + 3) for k, text in enumerate(LINES)]


def _parts(*incipits):
    return [{"act": None, "number": None, "kind": "Aria" if "babbino" in t else "", "incipit": t, "singers": ["Gianni Schicchi", "tutti"]} for t in incipits]


def test_the_parts_are_found_in_order_and_the_others_passed_over():
    found = known.locate(_parts("Povero Buoso!", "Se tutto andrà come si spera", "Chi vien dal mare lontano?", "O mio babbino caro", "Era uguale la voce?",
                                "Firenze è come un albero", "Ditemi voi, signori"), _sung())
    # "Firenze" goes back, so it is left out; the sea is not in this opera
    assert [(e.bar, e.incipit[:6]) for e in found] == [(0, "Povero"), (8, "Se tut"), (20, "O mio "), (28, "Era ug"), (40, "Ditemi")]
    assert found[2].kind == "aria"
    assert known.locate(_parts("Nessun dorma", "Vissi d'arte", "Che gelida manina", "Un bel dì vedremo"), _sung()) == []


def test_the_catalogue_stands_in_for_a_table_of_contents_and_spells():
    bars = [Bar(k // 8, 0, 0, 100) for k in range(44)]
    score = events.Score(bars, [events.Event(19, "tempo", "Andantino")], _sung(), np.array([0]), np.full(44, 5), np.zeros(44, bool))
    known.add(score, [{"parts": _parts("Nessun dorma")}, {"parts": _parts("Povero Buoso!", "Se tutto andrà come si spera", "O mio babbino caro", "Lauretta mia")}])
    assert [(e.bar, e.entry.incipit) for e in score.events if e.kind == "contents"][2] == (19, "O mio babbino caro")  # with its introduction
    score.events = [events.Event(10, "tempo", "Andantino")]  # far back, with other things sung in between: not its introduction
    known.add(score, [{"parts": score.parts}])
    assert (20, "O mio babbino caro") in [(e.bar, e.entry.incipit) for e in score.events if e.kind == "contents"]
    assert known.spelt("Se tutto andra come si speras", score.parts) == "Se tutto andrà come si spera"
    assert known.spelt("Addio Firenze", score.parts) == "Addio Firenze"
    assert known.cast(_parts("a")) == ["Gianni Schicchi"] and assemble.singer_of("SCHICCHI", ["Gianni Schicchi"]) == "Gianni Schicchi"


def _say(line, start, pace=0.4):
    return [(start + pace * k, start + pace * (k + 0.9), w) for k, w in enumerate(line.split())]


def test_words_badly_heard_find_their_line():
    text = words.Text(_sung())
    (first, last, like), *_ = text.find("omiobambinocaro")
    assert 19.5 <= first < 21 and last < 24 and like > 0.8
    assert text.find("schubertundbrahms") == []
    assert [len(p) for p in words.phrases(_say("Datemi il testamento presto", 10) + _say("Era uguale la voce tale", 30))] == [3, 5]


def test_the_words_lead_the_walk_where_the_harmony_says_nothing():
    """Ten minutes on one chord: only the words tell the bars."""
    bars = [Bar(k // 8, 0, 0, 100, 0, [(0.0, 0, "whole"), (0.0, 4, "whole")]) for k in range(44)]
    rows = follow.score_rows(bars)
    audio = np.repeat(rows[:1], 176, axis=0)  # 88 seconds
    heard = _say("O mio bambino caro mi piace", 60) + _say("Datemi il testamento", 64)
    entries = np.arange(0, 44, 4) * 4
    alone = follow.walk(rows, audio, entries).rows[120] / 4  # the bar at second 60
    led = follow.walk(rows, audio, entries, words=words.evidence(_sung(), heard)).rows[120] / 4
    assert abs(led - 20) <= 2 < abs(alone - 20)
