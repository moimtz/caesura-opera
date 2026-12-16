"""Understanding the labels of the staves: abbreviations, bad OCR, keys, soloists and the order of a score."""

import pytest

from caesura_analysis.score.instruments import Evidence, decide, likeness, parse


def best(name):
    looks = likeness(name)
    return max(looks, key=looks.get)


@pytest.mark.parametrize("label, instrument", [
    ("Fl.", "flute"), ("Ott.", "piccolo"), ("Clar.", "clarinet"), ("Ciar.", "clarinet"), ("Trbni", "trombone"),
    ("Trbe", "trumpet"), ("Cimb.", "tuba"), ("Violino II", "violin"), ("V-le", "viola"), ("Ve.", "cello"),
    ("Ch.", "double_bass"), ("Vio!", "violin"), ("Violoncello e Basso", "cello_bass"), ("Hörner", "horn"),
    ("Gr. C.", "bass_drum"), ("Pauken", "timpani")])
def test_a_label_finds_its_instrument(label, instrument):
    assert best(parse(label).name) == instrument


def test_a_label_is_taken_apart():
    one = parse("Corni in Mib")
    assert (one.name, one.key) == ("Corni", "Mib")
    two = parse("I. Solo Clar. in Si b")
    assert (two.name, two.key, two.players, two.solo) == ("Clar", "Sib", "I", True)
    assert parse("in Do").key == "Do" and parse("in Do").name == ""
    assert parse("Corni in G.").key == "G"
    joined = parse("2CorniinD")
    assert (joined.name, joined.key) == ("Corni", "D")


def test_a_system_is_understood_as_a_whole():
    """The strings without labels, under a singer: their clefs and places tell them."""
    system = [Evidence("Clar", "G"), Evidence("Fag", "F"), Evidence("R", "F", sung=True), Evidence("Viol", "G"),
              Evidence("Viol", "G", braced=True), Evidence(None, "C"), Evidence("Vc", "F"),
              Evidence(None, "F", braced=True)]
    assert [s for s, _ in decide(system)] == ["clarinet", "bassoon", "voice", "violin", "violin", "viola", "cello",
                                              "double_bass"]
