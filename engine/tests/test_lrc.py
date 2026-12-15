"""The LRC writer against shared/contracts/lrc_cases.json (rules in lrc.md)."""

import json

import pytest

from caesura_engine import CONTRACTS_DIR
from caesura_engine.lyrics.lrc import CastMember, LrcPhrase, render_lrc, timestamp

DATA = json.loads((CONTRACTS_DIR / "lrc_cases.json").read_text(encoding="utf-8"))
CAST = [CastMember(c["id"], c["lrc_label"]) for c in DATA["cast"]]


@pytest.mark.parametrize("case", DATA["cases"], ids=[c["name"][:40] for c in DATA["cases"]])
def test_lrc_case(case):
    phrases = [LrcPhrase(p["character"], p["start"], p["end"], p["text"]) for p in case["phrases"]]
    out = render_lrc(
        phrases,
        CAST,
        case["languages"],
        case["section_start"],
        case.get("group_ms", DATA["defaults"]["group_ms"]),
        case.get("min_state_ms", DATA["defaults"]["min_state_ms"]),
    )
    assert out == ("\n".join(case["lrc"]) + "\n" if case["lrc"] else "")


@pytest.mark.parametrize(
    "seconds, text",
    [(0, "[0:00.000]"), (59.9996, "[1:00.000]"), (61.5, "[1:01.500]"), (3599.999, "[59:59.999]"), (3600, "[60:00.000]")],
)
def test_timestamp(seconds, text):
    assert timestamp(seconds) == text
