"""What MusicBrainz knows of an opera: its parts in order, with their first words and singers. A help to find the sections in the
score, never a need: without the network, or without the opera, there is simply nothing.

The core data of MusicBrainz is in the public domain (CC0). It asks for a request a second at most, and for a name of the
program; only the title and the composer are sent."""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from difflib import SequenceMatcher
from typing import Any

from caesura_engine import __version__

SERVER = "https://musicbrainz.org/ws/2/"
PAUSE = 1.1  # seconds between requests
PATIENCE = 75.0  # seconds in all
WORKS = 4  # works of that name looked at: some are empty, or in another language
_QUOTED = re.compile(r"[“„«»\"]\s*(.+?)\s*[”“»«\"]")
_ORDINALS = {"prim": 1, "second": 2, "deuxi": 2, "terz": 3, "troisi": 3, "quart": 4, "quatri": 4, "quint": 5, "cinqui": 5,
             "erst": 1, "zweit": 2, "dritt": 3, "viert": 4, "first": 1, "third": 3, "fourth": 4, "premi": 1}
_ROMANS = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6}
_ACT = re.compile(r"\b(?:(?P<before>\w+)\s+)?(?:atto|acte|act|akt|aufzug|acto)\b(?:\s+(?P<after>\w+))?", re.IGNORECASE)
_NUMBER = re.compile(r"\(?\b(?:no|nr|n)\s*[.°ºo]*\s*(\d{1,2}\s?[a-d]?)\b\)?[.:]?", re.IGNORECASE)


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


def act_of(text: str) -> int | None:
    """The act that a title tells: "Atto II", "Zweiter Akt", "Act 3"."""
    m = _ACT.search(_plain(text))
    for word in (m.group("after"), m.group("before")) if m else ():
        if word and word.isdigit():
            return int(word)
        if word in _ROMANS:
            return _ROMANS[word]
        for start, n in _ORDINALS.items():
            if word and word.startswith(start):
                return n
    return None


def part_of(title: str) -> dict[str, Any]:
    """The pieces of a part's title: 'Così fan tutte: Atto I. No. 17. Aria “Un’aura amorosa” (Ferrando)'."""
    head, colon, tail = title.partition(":")  # the opera, under this name or another ("Il dissoluto punito..." is Don Giovanni)
    rest = tail.strip() if colon and not _ACT.search(_plain(head)) and not _QUOTED.search(head) else title
    words = _QUOTED.search(rest)
    singers = re.search(r"\(([^()]*)\)\s*$", rest)
    before = rest[:words.start()] if words else rest
    number = _NUMBER.search(before)
    kind = _NUMBER.sub(" ", before)
    kind = re.sub(r"\b(scena|scene|scène|szene|auftritt)\s+([ivxlc]+|\d+)\b[a-z]?", " ", _ACT.sub(" ", kind), flags=re.IGNORECASE)
    kind = re.sub(r"^[\s.,:;-]*(?:[IVXL]+\.)?[\s.,:;-]*|[\s.,:;-]+$", "", kind)
    return {"act": act_of(before), "number": re.sub(r"\s", "", number.group(1)).lower() if number else None, "kind": kind,
            "incipit": words.group(1).replace("’", "'") if words else "",
            "singers": [x.strip() for x in singers.group(1).split(",") if x.strip()] if singers and words else []}


class _Server:
    def __init__(self, get: Callable[[str], bytes] | None = None):
        self._get = get or self._ask
        self._until = time.monotonic() + PATIENCE
        self._last = 0.0

    @staticmethod
    def _ask(url: str) -> bytes:
        request = urllib.request.Request(url, headers={"User-Agent": f"caesura-opera/{__version__}", "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=15) as answer:
            return answer.read()

    def json(self, path: str, **query: str) -> dict[str, Any]:
        url = SERVER + path + "?" + urllib.parse.urlencode({"fmt": "json", **query})
        while True:
            time.sleep(max(0.0, self._last + PAUSE - time.monotonic()) if self._get == self._ask else 0)
            self._last = time.monotonic()
            try:
                return json.loads(self._get(url))
            except (OSError, ValueError) as e:  # it says 503 when it is busy: again in a while
                busy = isinstance(e, urllib.error.HTTPError) and e.code in (429, 503)
                if not busy or time.monotonic() + 3 > self._until:
                    raise ConnectionError(str(e)) from e
                time.sleep(2.5)

    def parts(self, work: str) -> list[dict[str, Any]]:
        found = [r for r in self.json(f"work/{work}", inc="work-rels").get("relations", [])
                 if r.get("type") == "parts" and r.get("direction") == "forward"]
        return [r["work"] for r in sorted(found, key=lambda r: r.get("ordering-key") or 0)]


def look_up(title: str, composer: str, get: Callable[[str], bytes] | None = None) -> list[dict[str, Any]] | None:
    """The works of that name with their parts in order: [{"id", "title", "parts": [...]}], those with more parts first. An empty
    list when it is not there; None when it could not be asked."""
    if os.environ.get("CAESURA_OFFLINE") and get is None or not title.strip():
        return None
    server = _Server(get)
    asked = f'work:"{re.sub(chr(34), "", title.strip())}" AND type:opera'
    surname = composer.split(",")[0].strip() if "," in composer else (composer.split() or [""])[-1]
    if surname:
        asked += f' AND artist:"{surname}"'
    out: list[dict[str, Any]] = []
    try:
        works = server.json("work", query=asked, limit="10").get("works", [])
    except ConnectionError:
        return None
    alike = [w for w in works if _plain(title) in _plain(w["title"])
             or SequenceMatcher(None, _plain(w["title"]), _plain(title)).ratio() >= 0.7]
    for w in alike[:WORKS]:
        try:
            parts = []
            for p in server.parts(w["id"]):
                own = part_of(p["title"])
                inside = [part_of(q["title"]) for q in server.parts(p["id"])] if own["act"] and not own["incipit"] else []
                parts += [{**q, "act": q["act"] or own["act"]} for q in inside] or [own]
        except ConnectionError:
            break  # what is known already is better than nothing
        if parts:
            out.append({"id": w["id"], "title": w["title"], "parts": parts})
    return sorted(out, key=lambda w: -sum(bool(p["incipit"]) for p in w["parts"]))
