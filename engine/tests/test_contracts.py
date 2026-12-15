"""Phase 1: the contracts in shared/contracts are well formed and agree with each other."""

import copy
import json

import pytest
from jsonschema import Draft202012Validator

from caesura_engine import CONTRACTS_DIR


def load(name):
    return json.loads((CONTRACTS_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def validator():
    schema = load("project.schema.json")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def test_example_project_is_valid(validator):
    errors = [e.message for e in validator.iter_errors(load("project_example.json"))]
    assert errors == []


@pytest.mark.parametrize(
    "path, bad",
    [
        (("work", "title", "source"), "guess"),  # unknown source
        (("acts", 0, "numbers", 1, "sections", 0, "kind", "value"), "cantata"),  # unknown kind
        (("inputs", "score", "format"), "png"),
        (("inputs", "audio", 0, "sha256"), "not-a-hash"),
        (("acts", 0, "numbers", 1, "sections", 0, "start", "value"), -1),
        (("export", "if_exists"), "maybe"),
    ],
)
def test_schema_rejects_bad_values(validator, path, bad):
    project = copy.deepcopy(load("project_example.json"))
    node = project
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = bad
    assert list(validator.iter_errors(project)), path


def test_value_needs_a_source(validator):
    project = copy.deepcopy(load("project_example.json"))
    del project["work"]["title"]["source"]
    assert list(validator.iter_errors(project))


def test_naming_cases_are_consistent():
    data = load("naming_cases.json")
    schema = load("project.schema.json")
    kinds = set(schema["$defs"]["SectionKind"]["enum"])
    for case in data["sections"]:
        work = data["works"][case["work"]]
        cast = {c["id"] for c in work["cast"]}
        assert case["kind"] in kinds, case
        assert set(case.get("characters", [])) <= cast, case
        assert case["expected"]["path"].endswith(".mp3"), case
        file_stem = case["expected"]["path"].rsplit("/", 1)[1][: -len(".mp3")]
        assert not any(ch in file_stem for ch in '<>:"/\\|?*'), case  # no character Windows forbids
    for t in data["tracks"]:
        firsts = [t["first_track"]]
        for n in t["sections_per_act"][:-1]:
            firsts.append(firsts[-1] + n)
        assert firsts == t["expected"]["first_track_of_each_act"]
        assert firsts[-1] + t["sections_per_act"][-1] - 1 == t["expected"]["last_track"]


def test_lrc_cases_use_known_characters():
    data = load("lrc_cases.json")
    cast = {c["id"] for c in data["cast"]}
    for case in data["cases"]:
        assert {p["character"] for p in case["phrases"]} <= cast, case["name"]
