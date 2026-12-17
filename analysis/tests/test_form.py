"""Understanding the form of a piece, on small scores made here."""

import numpy as np
import pytest

from caesura_analysis.form import analyse, evidence, reader, report, sonata
from caesura_analysis.form.similarity import Likeness, novelty, passage
from caesura_analysis.score import musicxml
from caesura_analysis.score.layout import PageMap, StaffMap, SystemMap, TextItem
from caesura_analysis.score.symbols import Head

NAMES = "C C# D D# E F F# G G# A A# B".split()


def _xml(bars: list[dict], part: str = "Violin") -> str:
    """A score of one part. Each bar: notes (midi, a quarter each) and, if any, words, time, repeat, style, sung."""
    out = []
    for k, b in enumerate(bars):
        own = ""
        if k == 0 or "time" in b or "key" in b:
            up, down = b.get("time", (4, 4))
            own += f"<attributes><divisions>1</divisions><key><fifths>{b.get('key', 0)}</fifths></key><time><beats>{up}</beats><beat-type>{down}</beat-type></time></attributes>"
        for w in b.get("words", []):
            own += f"<direction><direction-type><words>{w}</words></direction-type></direction>"
        for i, n in enumerate(b["notes"]):
            name = NAMES[n % 12]
            alter = "<alter>1</alter>" if "#" in name else ""
            lyric = f"<lyric><text>{b['sung']}</text></lyric>" if i == 0 and "sung" in b else ""
            own += f"<note><pitch><step>{name[0]}</step>{alter}<octave>{n // 12 - 1}</octave></pitch><duration>1</duration>{lyric}</note>"
        if "repeat" in b or "style" in b:
            own += f'<barline location="right"><bar-style>{b.get("style", "light-heavy")}</bar-style>{"<repeat direction=%sbackward%s/>" % (chr(34), chr(34)) if "repeat" in b else ""}</barline>'
        out.append(f'<measure number="{b.get("number", k + 1)}">{own}</measure>')
    return (f'<score-partwise version="4.0"><work><work-title>Test</work-title></work><part-list><score-part id="P1"><part-name>{part}</part-name>'
            f'</score-part></part-list><part id="P1">{"".join(out)}</part></score-partwise>')


def _piece(tmp_path, bars, part="Violin") -> reader.Piece:
    file = tmp_path / "x.musicxml"
    file.write_text(_xml(bars, part), encoding="utf-8")
    return reader.read(file)


def _tune(seed: int, count: int, move: int = 0) -> list[dict]:
    rng = np.random.default_rng(seed)
    scale = [60, 62, 64, 65, 67, 69, 71, 72]
    return [{"notes": [int(scale[i]) + move for i in rng.integers(0, 8, 4)]} for _ in range(count)]


def test_reads_bars_texts_and_barlines(tmp_path):
    bars = _tune(0, 4)
    bars[1] |= {"words": ["Allegro con brio"], "time": (3, 4), "key": 2, "notes": [62, 66, 69]}
    bars[2] |= {"repeat": True}
    p = _piece(tmp_path, bars)
    assert len(p.bars) == 4 and p.title == "Test"
    assert p.bars[1].texts == [("tempo", "Allegro con brio")] and p.bars[1].new_time and p.bars[1].new_key and p.bars[1].time == "3/4"
    assert p.bars[2].repeat_to and not p.bars[2].ends and p.bars[1].chroma[2] == 1 and p.bars[2].start == 7.0


def test_a_passage_that_comes_back_is_found_in_another_key(tmp_path):
    tune, other = _tune(1, 8), _tune(2, 8)
    p = _piece(tmp_path, tune + other + [{"notes": [n + 5 for n in b["notes"]]} for b in tune])
    like = Likeness(p.bars)
    i, j, size, _ = passage(like.block(np.arange(16, 24), np.arange(0, 16), 5), 0.7)
    assert (i, j, size) == (0, 0, 8)
    new = novelty(like)
    assert len(new) == 24 and new[0] == 0


def _sonata() -> list[dict]:
    first, bridge, second, middle = _tune(3, 12), _tune(4, 6), _tune(5, 14), _tune(6, 18)
    up = [{"notes": [n + 7 for n in b["notes"]]} for b in second]
    up[-1] |= {"repeat": True}
    return first + bridge + up + middle + first + _tune(7, 6) + second


def test_sonata_form(tmp_path):
    p = _piece(tmp_path, _sonata())
    found = sonata.find(p)
    assert (found.development, found.recapitulation) == (32, 50) and found.moved == 5
    root = analyse.analyse(p)
    assert root.kind == "sonata form" and [c.kind for c in root.children] == ["exposition", "development", "recapitulation"]
    assert (root.children[1].first, root.children[1].last) == (33, 50)


def test_movements_and_variations(tmp_path):
    theme = _tune(8, 8)
    parts = [dict(b) for _ in range(5) for b in theme]
    for k in range(5):
        parts[8 * k] |= {"words": [f"Var. {k}"]} if k else {"words": ["Thema"], "time": (2, 4)}
    first = [b | {"number": k + 1} for k, b in enumerate(_sonata())]
    p = _piece(tmp_path, first + [b | {"number": k + 1} for k, b in enumerate(parts)])
    root = analyse.analyse(p)
    assert [c.kind for c in root.children] == ["sonata form", "variations"]
    assert [c.first - root.children[1].first for c in root.children[1].children] == [0, 8, 16, 24, 32]


def test_letters_for_the_parts_that_come_back(tmp_path):
    a, b = _tune(9, 16), _tune(10, 16, 2)
    for x in (a, b):
        x[-1] = x[-1] | {"style": "light-light"}
    b[0] = b[0] | {"key": 2, "words": ["Andante"]}
    again = [dict(x) for x in a]
    again[0] |= {"key": 0, "words": ["Allegro"]}
    root = analyse.analyse(_piece(tmp_path, a + b + again))
    assert root.kind in ("ternary", "sonata form") and root.children[-1].first == 33


def test_an_opera_has_acts_numbers_and_sections(tmp_path):
    bars = _tune(11, 60)
    bars[0] |= {"words": ["ATTO PRIMO", "N. 1. Introduzione"], "sung": "Notte e giorno faticar"}
    bars[20] |= {"words": ["N. 2. Aria", "Allegro"], "time": (3, 4), "key": 1, "sung": "Madamina, il catalogo è questo"}
    bars[40] |= {"words": ["ATTO SECONDO", "N. 3. Duetto"], "sung": "Eh via buffone"}
    root = analyse.analyse(_piece(tmp_path, bars, "Leporello"))
    assert root.kind == "opera" and [(a.first, a.last) for a in root.children] == [(1, 40), (41, 60)]
    assert [n.name for a in root.children for n in a.children] == ["I. Introduzione", "II. Aria", "III. Duetto"]
    aria = root.children[0].children[1].children[0]
    assert aria.kind == "aria" and aria.name.startswith("Madamina") and any(w.startswith("tempo") for w in aria.why)


def test_every_reason_is_explained_and_the_page_is_written(tmp_path):
    assert set(evidence.weights()[0]) == set(report.REASONS) - {"printed"}
    assert set(evidence.weights()[0]) <= set(evidence.NAMES)
    p = _piece(tmp_path, _sonata())
    page = report.write(p, analyse.analyse(p), tmp_path / "form.html").read_text(encoding="utf-8")
    assert "exposición" in page and "compases 33–50" in page


def _scanned() -> PageMap:
    """A page with two systems of a violin and a clarinet in B flat, three bars each."""
    pm = PageMap(0, 1000, 800, 300)
    for y in range(2):
        for k, (name, key, tuned) in enumerate((("violin", 0, None), ("clarinet", 2, "B"))):
            s = StaffMap(2 * y + k, 300 * y + 100 * k + 50, 300 * y + 100 * k + 90, 50, 950, y, barlines=[350, 650, 950], clef="G", key=key,
                         time="3/4" if not y else None, header_end=100, instrument=name, tuned_in=tuned)
            s.noteheads = [Head(x, s.top + 20 - (5 if key else 0), "filled") for x in (110, 200, 290, 360, 660, 750)]
            pm.staves.append(s)
        pm.systems.append(SystemMap(y, [2 * y, 2 * y + 1], 300 * y + 50, 300 * y + 190, 50, 950))
    pm.texts.append(TextItem("All° assai", (110, 20, 200, 40), "top", "tempo", 0))
    return pm


def test_a_scanned_page_goes_to_musicxml_and_back(tmp_path):
    root, where = musicxml.build([_scanned()], {0: [(0, 650)]}, {}, "Test")
    file = musicxml.write(root, where, tmp_path / "x.mxl")
    p = reader.read(file)
    assert len(where) == len(p.bars) == 6 and where[0][:2] == [1, 1] and where[3][:2] == [1, 2]
    assert p.parts == ["violin", "clarinet"] and {b.time for b in p.bars} == {"3/4"} and {b.length for b in p.bars} == {3.0}
    assert p.bars[0].texts == [("tempo", "All° assai")] and [b.double for b in p.bars] == [False, True, False, False, False, False]
    # the third line of the staff is B; a clarinet in B flat that writes C sharp sounds B
    assert set(np.flatnonzero(p.bars[0].chroma)) == {11}


def test_only_scores_by_parts_are_read(tmp_path):
    file = tmp_path / "x.musicxml"
    file.write_text("<score-timewise/>", encoding="utf-8")
    with pytest.raises(ValueError):
        reader.read(file)


def test_the_score_can_be_heard(tmp_path):
    from caesura_analysis.score import sound

    file = tmp_path / "x.musicxml"
    file.write_text(_xml([{"notes": [69, 69, 69, 69]}, {"notes": [57, 57, 57, 57]}]), encoding="utf-8")
    found, total = sound.notes(reader._root(file), 1, 1)
    assert total == 4.0 and found[1] == (1.0, 1.0, 69)
    heard = sound.render(found, total, 60)
    spectrum = np.abs(np.fft.rfft(heard[:sound.RATE]))
    assert abs(int(np.argmax(spectrum)) - 440) <= 2  # the A of the tuning fork
