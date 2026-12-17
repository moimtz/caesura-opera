"""Mending the sung text, and the glossary of what is written around the music."""

import pytest

from caesura_analysis.score import terms, wording

NAMES = wording.names_of(["Zerlina", "Leporello", "La Contessa", "Figaro"])
needs_list = pytest.mark.skipif(wording._list()[0] is None, reason="wordfreq is not installed")


@needs_list
@pytest.mark.parametrize("read, mended", [
    ("Inquesta forma dunque", "In questa forma dunque"), ("Madamina, il ca talogoè questo", "Madamina, il catalogo è questo"),
    ("Leporelloprestoin tavola", "Leporello presto in tavola"), ("Fin ch'han dal vino calda la tes ta", "Fin ch'han dal vino calda la testa"),
    ("Notte e giorno faticar, per chi nulla sa gradir", "Notte e giorno faticar, per chi nulla sa gradir")])
def test_words_run_together_or_in_pieces(read, mended):
    assert wording.mend(read, "it", NAMES) == mended


@pytest.mark.parametrize("read, sung", [("Zer. Tra quest'arbori celata", "Tra quest'arbori celata"), ("LA CONTESSA. Più lieta", "Più lieta"),
                                        ("Ah. Dove sei", "Ah. Dove sei"), ("Notte e giorno", "Notte e giorno")])
def test_names_before_the_words(read, sung):
    assert wording.without_labels(read, NAMES, "it") == sung


@needs_list
def test_names_and_directions_are_not_sung():
    assert wording.sung("IL CONTE", NAMES, "it") == 0
    assert wording.sung("Porta del gabinetto con impeto", NAMES, "it") < wording.sung("Porgi amor qualche ristoro", NAMES, "it")


@pytest.mark.parametrize("text, kind", [
    ("And'e maestos0, 3/4", "tempo"), ("All° assai", "tempo"), ("Rit: a tempo affrett.", "change"), ("con dolore", "character"),
    ("a due", "players"), ("fuori scena", "place"), ("senza sord.", "technique"), ("pp", "dynamics"), ("Mette tutto sul tavolo", None)])
def test_what_the_words_around_the_music_are(text, kind):
    assert terms.kind(text) == kind
