"""What is taken from MusicBrainz, with its answers written by hand."""

import json
import urllib.error

import pytest

from caesura_engine import catalogue


@pytest.mark.parametrize("title, expected", [
    ("Così fan tutte: Atto I. No. 17. Aria “Un’aura amorosa” (Ferrando)",
     {"act": 1, "number": "17", "kind": "Aria", "incipit": "Un'aura amorosa", "singers": ["Ferrando"]}),
    ("Le nozze di Figaro, K. 492: Atto II, Scena II. (no. 12) Canzona “Voi che sapete” (Cherubino)",
     {"act": 2, "number": "12", "kind": "Canzona", "incipit": "Voi che sapete", "singers": ["Cherubino"]}),
    ("Gianni Schicchi: “Povero Buoso!” (La Vecchia, La Ciesca)",
     {"act": None, "number": None, "kind": "", "incipit": "Povero Buoso!", "singers": ["La Vecchia", "La Ciesca"]}),
    ("Die Oper: Zweiter Akt. Nr. 12a Rezitativ „Ihr Herren” … „Nein”",
     {"act": 2, "number": "12a", "kind": "Rezitativ", "incipit": "Ihr Herren", "singers": []}),
    ("Così fan tutte: Atto I. »Grazie«", {"act": 1, "number": None, "kind": "", "incipit": "Grazie", "singers": []}),
    ("Rigoletto: N°1 Preludio", {"act": None, "number": "1", "kind": "Preludio", "incipit": "", "singers": []}),
    ("Don Giovanni: III. \"Ah! chi mi dice mai\"",
     {"act": None, "number": None, "kind": "", "incipit": "Ah! chi mi dice mai", "singers": []})])
def test_a_title_in_its_pieces(title, expected):
    assert catalogue.part_of(title) == expected


def _server(asked):
    def rel(key, wid, title, direction="forward"):
        return {"type": "parts", "direction": direction, "ordering-key": key, "work": {"id": wid, "title": title}}

    answers = {"work/a": [], "work/b": [rel(2, "b2", "X: Atto II"), rel(1, "b1", "X: Atto I"), rel(9, "c", "Cycle", "backward")],
               "work/b1": [rel(1, "n1", "X: Ouverture"), rel(2, "n2", "X: No. 1 Aria “Uno” (A)")], "work/b2": [rel(1, "n3", "X: “Due”")]}

    def get(url):
        asked.append(url)
        path = url.split("/ws/2/")[1].split("?")[0]
        if path == "work":
            return json.dumps({"works": [{"id": "a", "title": "X"}, {"id": "b", "title": "X"}, {"id": "z", "title": "Another thing"}]}).encode()
        return json.dumps({"relations": answers[path]}).encode()
    return get


def test_the_parts_of_the_acts_in_order():
    asked = []
    (work,) = catalogue.look_up("X", "PUCCINI, Giacomo", _server(asked))
    assert "Puccini" in asked[0] or "PUCCINI" in asked[0]
    assert work["id"] == "b" and [(p["act"], p["incipit"]) for p in work["parts"]] == [(1, ""), (1, "Uno"), (2, "Due")]


def test_without_the_network_there_is_nothing_and_nothing_breaks():
    def down(url):
        raise urllib.error.URLError("no network")

    assert catalogue.look_up("Tosca", "Puccini", down) is None
    assert catalogue.look_up("Tosca", "Puccini") is None  # told not to ask
    assert catalogue.look_up("", "Puccini", down) is None
    assert catalogue.look_up("Tosca", "", lambda url: b'{"works": []}') == []
