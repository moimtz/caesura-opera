"""The naming engine against shared/contracts/naming_cases.json, plus its own edge cases."""

import json

import pytest

from caesura_engine import CONTRACTS_DIR
from caesura_engine.naming import (
    Character, NamingOptions, SectionInfo, load, name_sections, proposal, roman, safe_name, scan_library,
    section_path, title, to_authority, tracks, work_tags,
)

DATA = json.loads((CONTRACTS_DIR / "naming_cases.json").read_text(encoding="utf-8"))
CONV = load("opera", "it")


def _work(key):
    w = DATA["works"][key]
    cast = {c["id"]: Character(c["id"], c["name"], c.get("possessive")) for c in w["cast"]}
    return w, cast, NamingOptions(**w["naming"])


@pytest.mark.parametrize("case", DATA["sections"], ids=[c["expected"]["title"][:45] for c in DATA["sections"]])
def test_section_case(case):
    w, cast, options = _work(case["work"])
    info = SectionInfo(case["kind"], case["number"], case.get("incipit"), case.get("tempo_marking"),
                       tuple(case.get("characters", ())))
    t = title(info, cast, options, CONV)
    assert t == case["expected"]["title"]
    path, warnings = section_path(w["composer"], w["title"], case["act"], t, CONV)
    assert path == case["expected"]["path"]
    assert warnings == case["expected"].get("warnings", [])


@pytest.mark.parametrize("case", DATA["tags"], ids=[c["work"] for c in DATA["tags"]])
def test_tags_case(case):
    w = DATA["works"][case["work"]]
    assert work_tags(w["title"], w["composer"], w["artist"], w["orchestra"], CONV) == case["expected"]


@pytest.mark.parametrize("case", DATA["tracks"])
def test_tracks_case(case):
    numbers = tracks(case["sections_per_act"], case["first_track"])
    assert [act[0] for act in numbers] == case["expected"]["first_track_of_each_act"]
    assert numbers[-1][-1] == case["expected"]["last_track"]


@pytest.mark.parametrize("case", DATA["people"], ids=[c["input"] for c in DATA["people"]])
def test_people_case(case):
    assert to_authority(case["input"], case["authority"]) == case["expected"]


# ---------------------------------------------------------------------------------------------- edge cases

@pytest.mark.parametrize("n, text", [(1, "I"), (4, "IV"), (9, "IX"), (13, "XIII"), (14, "XIV"), (40, "XL"), (1994, "MCMXCIV")])
def test_roman(n, text):
    assert roman(n) == text


@pytest.mark.parametrize(
    "text, name, warnings",
    [
        ("¿Chi è là?", "¿Chi è là", []),  # D19: only '?' goes; '¿' stays
        ("¡Mia figlia!", "¡Mia figlia!", []),
        ("Chi è là? Chi va là?", "Chi è là, Chi va là", []),
        ("Ah, più non ragiono!...", "Ah, più non ragiono!...", []),
        ("A: b * c", "A b c", ["removed from the file name: * :"]),
        ("Atto I/II", "Atto III", ["removed from the file name: /"]),
    ],
)
def test_safe_name(text, name, warnings):
    assert safe_name(text) == (name, warnings)


def test_folder_drops_trailing_dots():
    assert safe_name("Così fan tutte...", folder=True) == ("Così fan tutte", ["removed trailing dots or spaces"])


def test_trailing_dots_are_kept_inside_a_file_name():
    path, warnings = section_path("VERDI, Giuseppe", "Rigoletto", 3, "XIII. Ah, più non ragiono!...", CONV)
    assert path.endswith("/Atto III/XIII. Ah, più non ragiono!....mp3")  # the dots are before the extension
    assert warnings == []


def test_album_without_orchestra():
    assert work_tags("Ballades", "CHOPIN, Fryderyk", "ZIMERMAN, Krystian", None, CONV)["album"] == \
        "Ballades - CHOPIN, Fryderyk"


def test_unknown_kind_is_an_error():
    with pytest.raises(KeyError):
        title(SectionInfo("cantata", "I", "x"), {}, NamingOptions(), CONV)


def test_missing_conventions():
    with pytest.raises(FileNotFoundError):
        load("cantata", "it")


def test_a_language_without_conventions_takes_the_english_ones():
    assert load("opera", "fi").act_folder == "Act {roman}"


@pytest.mark.parametrize("language, kind, singer, expected", [
    ("fr", "aria", "Orphée", "I. Mot - Air d'Orphée"), ("fr", "aria", "Sophie", "I. Mot - Air de Sophie"),
    ("de", "aria", "Sarastro", "I. Mot - Arie von Sarastro"), ("es", "terzetto", "Ana", "I. Mot - Terceto"),
    ("en", "coro", "Ann", "I. Mot - Chorus")])
def test_titles_in_other_languages(language, kind, singer, expected):
    cast = {"x": Character("x", singer)}
    assert title(SectionInfo(kind, "I", "Mot", None, ["x"]), cast, NamingOptions(), load("opera", language)) == expected


@pytest.mark.parametrize(
    "name, expected",
    [("Wolfgang Amadeus Mozart", "MOZART, Wolfgang Amadeus"), ("KARAJAN, Herbert von", "KARAJAN, Herbert von"),
     ("Cher", "CHER"), ("  Carlo   Maria  Giulini ", "GIULINI, Carlo Maria")],
)
def test_proposal(name, expected):
    assert proposal(name) == expected


def test_ambiguous_surname_is_not_guessed():
    authority = ["BACH, Johann Sebastian", "BACH, Johann Christian"]
    assert to_authority("Johann Bach", authority) == "BACH, Johann"


def test_scan_library_reads_person_folders(tmp_path):
    for folder in ("MOZART, Wolfgang Amadeus", "CHOPIN, Fryderyk", "Playlists"):
        (tmp_path / folder).mkdir()
    assert scan_library(tmp_path) == ["CHOPIN, Fryderyk", "MOZART, Wolfgang Amadeus"]


def test_name_sections_of_the_example_project():
    project = json.loads((CONTRACTS_DIR / "project_example.json").read_text(encoding="utf-8"))
    names = name_sections(project)
    assert [(n["title"], n["track"]) for n in names] == [("Overture", 1), ("I. Notte e giorno faticar", 2)]
    assert names[0]["path"] == "MOZART, Wolfgang Amadeus/Operas/Don Giovanni/Atto I/Overture.mp3"
    assert all(n["warnings"] == [] for n in names)


def test_manual_title_wins():
    project = json.loads((CONTRACTS_DIR / "project_example.json").read_text(encoding="utf-8"))
    section = project["acts"][0]["numbers"][1]["sections"][0]
    section["title"] = {"value": "I. Notte e giorno - Introduzione", "source": "manual", "confidence": 1}
    assert name_sections(project)[1]["title"] == "I. Notte e giorno - Introduzione"


def test_long_title_warning():
    project = json.loads((CONTRACTS_DIR / "project_example.json").read_text(encoding="utf-8"))
    project["naming"]["max_title_length"] = 20
    assert "title longer than 20 characters" in name_sections(project)[1]["warnings"]
