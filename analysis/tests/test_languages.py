import pytest

from caesura_analysis.score import languages, music
from caesura_analysis.score.toc import ACT_LINE, ACT_WORD, _ACT_WORDS, fold, kind_of


@pytest.fixture(autouse=True)
def back_to_italian():
    yield
    languages.use("it")


def test_each_language_is_told_by_its_usual_words():
    for tongue, text in (("fr", "Je ne vous aime pas, non, mais il est tout pour moi"), ("en", "The love that you have for me is not in thy heart"),
                         ("es", "Yo no sé por qué te quiero"), ("cs", "Když jsem ty, já se na to"), ("it", "Non so più cosa son, cosa faccio, mi"),
                         ("de", "Ich weiss nicht, was ich bin")):
        languages.use(tongue)
        assert languages.of(text) == tongue
    languages.use("fr")
    assert languages.of("Ich weiss nicht, was ich bin") == "de"  # its translation


def test_what_tesseract_is_asked_for(monkeypatch):
    monkeypatch.setattr(languages, "installed", lambda: {"ita", "deu", "fra", "fin"})
    assert languages.page_codes("it") == "ita+deu" and languages.line_codes("it") == ("ita", "ita+deu")
    assert languages.page_codes("fr") == "fra+ita+deu" and languages.page_codes("de") == "deu+ita"
    assert languages.page_codes("fin") == "fin+ita+deu"  # one that the table has not
    with pytest.raises(RuntimeError):
        languages.page_codes("en")


def test_another_language_is_another_reading(monkeypatch, tmp_path):
    monkeypatch.setattr(music.pages, "file_key", lambda pdf: "x")
    italian = music._map_file("s.pdf", 3, "heads")
    languages.use("fr")
    v = music.MAP_VERSION
    assert italian.name == f"v{v}-heads-0003.pkl" and music._map_file("s.pdf", 3, "heads").name == f"v{v}-heads-fr-0003.pkl"


@pytest.mark.parametrize("title, act", [("ATTO SECONDO", 2), ("ACTE III", 3), ("Zweiter Akt", 2), ("DEUXIÈME ACTE", 2), ("ACT 1", 1), ("Acto primero", None)])
def test_acts_in_several_languages(title, act):
    assert ACT_LINE.match(fold(title))
    word = ACT_WORD.search(fold(title))
    assert (_ACT_WORDS[word.group(1)] if word else None) == act


@pytest.mark.parametrize("title, kind", [("Air", "aria"), ("Duo", "duetto"), ("Trio et Finale", "terzetto"), ("Chœur", "coro"), ("Entr'acte", "intermezzo"),
                                         ("Quintette", "quintetto"), ("Chanson", "canzonetta"), ("Duetto", "duetto"), ("Wiegenlied", "canzonetta")])
def test_kinds_in_several_languages(title, kind):
    assert kind_of(title) == kind
