"""The catalogue of symbols: what it says must agree with SMuFL and with what the reader really does."""

import json

from caesura_analysis.score import catalogue, header, symbols
from caesura_analysis.score.catalogue import DATA, READ, SCOPES


def _ours():
    return json.loads((DATA / "symbols.json").read_text(encoding="utf-8"))


def test_every_symbol_with_facts_is_in_smufl():
    names = json.loads((DATA / "smufl" / "glyphnames.json").read_text(encoding="utf-8"))
    assert [g for g in _ours()["glyphs"] if g not in names] == []


def test_every_smufl_range_has_a_palette():
    ranges = json.loads((DATA / "smufl" / "ranges.json").read_text(encoding="utf-8"))
    ours = _ours()
    palettes = {p["id"] for p in ours["palettes"]}
    assert set(ranges) == set(ours["ranges"])
    assert all(p in palettes and s in SCOPES for p, s in ours["ranges"].values())


def test_facts_use_known_values():
    cat = catalogue.load()
    palettes = {p["id"] for p in cat.palettes}
    for e in cat.entries.values():
        assert e.palette in palettes, e.name
        assert e.scope in SCOPES, e.name
        if e.facts:
            assert e.read in READ, e.name
            assert e.facts.get("level") in ("A", "B", "C", "D"), e.name
            assert e.facts.get("means"), e.name


def test_names_in_near_and_confused_exist():
    """A single word there is a symbol of the catalogue; a phrase (with spaces) describes a shape that is none."""
    cat = catalogue.load()
    for e in cat.entries.values():
        for other in e.facts.get("near", []) + e.facts.get("confused", []):
            assert " " in other or other in cat.entries, (e.name, other)


def test_what_the_reader_draws_is_in_the_catalogue_and_read():
    cat = catalogue.load()
    used = {c for codes in symbols.GLYPHS.values() for c in codes}
    used |= {c for c, _ in header.CLEFS.values()} | set(header.DIGITS) | {header.FLAT, header.SHARP, header.NATURAL}
    used |= set(symbols._HEADS.values()) | set(symbols._ACCIDENTALS.values()) | set(symbols._STROKES.values())
    for code in used:
        e = cat.by_code(code)
        assert e is not None, hex(code)
        assert e.facts and e.read in ("yes", "seen"), e.name


def test_page_is_written(tmp_path):
    out = catalogue.write(tmp_path / "catalogue.html")
    text = out.read_text(encoding="utf-8")
    assert "accidentalSharp" in text and "Bravura" in text


def test_what_is_drawn_with_lines_has_a_picture():
    cat = catalogue.load()
    assert [e.name for e in cat.entries.values() if e.code is None and e.name not in catalogue.DRAWN] == []
