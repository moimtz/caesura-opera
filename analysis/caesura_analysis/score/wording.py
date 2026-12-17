"""Mending what OCR read of the sung text: words run together, words in pieces, the names of who sings and the stage directions
that are printed beside it. How usual each word is in the sung language decides (wordfreq); without that list, the text is only
cleaned of names."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from functools import lru_cache

from caesura_analysis.score import languages
from caesura_analysis.score.toc import fold

UNKNOWN = 11.0  # what a word that nobody uses costs: more than the rarest one of the list
LETTER = 0.35  # and for each of its letters
MOVED = 2.5  # a space put where there was none, or taken away
BROKEN = 3.0  # more, inside a word that was right
LONGEST = 16  # letters of a word that is sought inside another
# what a score says around the words; none of it is sung
ROLES = re.compile(r"\b(tutti|soli|coro|chor|choeur|choir|scena|scène|atto|acte|akt|clarin\w*|corn[io]|viol\w*|fag\w*|tromb\w*|timp\w*|oboe?i?)\b", re.IGNORECASE)
DIRECTIONS = re.compile(
    r"\b(a parte|da se|a figaro|sottovoce|sotto voce|con impeto|parte|partono|entra(no)?|esce|escono|fuori dalla|dalla finestra|porta del|"
    r"gabinetto con|s'inginocchia|si alza|cade|ridendo|piangendo|à part|à lui-même|il sort|elle sort|ils sortent|sortent|entrent|"
    r"für sich|beiseite|ab\)|aside|exit|exeunt|enters)\b", re.IGNORECASE)
_PIECE = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*['’]?|[^\w\s]+|\d+|\s+|_")


@lru_cache(maxsize=1)
def _list():
    try:
        from wordfreq import available_languages, zipf_frequency
    except ImportError:
        return None, ()
    return zipf_frequency, tuple(available_languages())


@lru_cache(maxsize=200_000)
def usual(word: str, language: str) -> float:
    """How usual a word is, from 0 to about 8 (a thousand times more usual is 3 more)."""
    plain = word.lower().replace("’", "'")
    if plain in languages.table().get(language, {}).get("common", ()):
        return 6.0
    zipf, known = _list()
    if zipf is None or language not in known:
        return 0.0
    found = zipf(plain, language)
    if len(plain) <= 2 and not languages.is_short(plain) and "'" not in plain and (len(plain) == 1 or found < 5.4):
        return 0.0  # the list has every letter and syllable
    if language == "it" and found < 3 and len(plain) > 3 and plain[-1] in "lmnr":  # "faticar", "cuor": the poets leave the last vowel out
        found = max(found, *(zipf(plain + end, language) - 0.5 for end in "eo"))
    return found if len(plain) > 3 or found >= 4.0 else 0.0  # short ones are easily a piece of something


def _cost(word: str, language: str, names: frozenset[str]) -> float:
    z = 5.5 if fold(word) in names else usual(word, language)
    return 9.0 - z if z > 1.0 else UNKNOWN + LETTER * len(word)


def words(run: str, language: str, names: frozenset[str] = frozenset()) -> str:
    """A run of letters and spaces, with its spaces where the words of the language say."""
    tokens = run.split()
    letters = "".join(tokens)
    if not letters or len(letters) > 400:
        return run
    ends, whole, at = set(), set(), 0
    for t in tokens:
        if usual(t, language) >= 3.0:
            whole.update(range(at + 1, at + len(t)))
        at += len(t)
        ends.add(at)
    starts = {0, *ends}
    n = len(letters)
    best = [0.0] + [1e9] * n
    came = [0] * (n + 1)
    for i in range(n):
        if best[i] >= 1e9:
            continue
        own = next((e for e in sorted(ends) if e > i), n)
        for j in {*range(i + 1, min(n, i + LONGEST) + 1), own}:
            word = letters[i:j]
            if word[0] in "'’" or (j < n and letters[j] in "'’"):
                continue
            joined = sum(i < e < j for e in ends)
            cost = _cost(word, language, names)
            if cost > UNKNOWN and not (i in starts and j in ends and not joined):
                continue  # a word that is not known stays as it was read
            # a capital inside a word is where another one begins
            new = (i in whole) * BROKEN + (i not in starts) * (0.2 if letters[i].isupper() and i and letters[i - 1].islower() else MOVED)
            if best[i] + cost + new + MOVED * joined < best[j]:
                best[j], came[j] = best[i] + cost + new + MOVED * joined, i
    if best[n] >= 1e9:
        return run
    out, j = [], n
    while j:
        out.append(letters[came[j]:j])
        j = came[j]
    return " ".join(reversed(out))


def mend(text: str, language: str, names: frozenset[str] = frozenset()) -> str:
    """A sung line with its words apart and whole; stops and marks stay where they were."""
    if _list()[0] is None or language not in _list()[1]:
        return text
    parts = re.split(r"([^\w\s'’]+|\d+|_+)", text)
    out = [p if k % 2 else (p[:len(p) - len(p.lstrip())] + words(p, language, names) + p[len(p.rstrip()):] if p.strip() else p)
           for k, p in enumerate(parts)]
    return "".join(out)


def names_of(cast: list[str]) -> frozenset[str]:
    return frozenset(x for c in cast for x in re.findall(r"[a-z]{3,}", fold(c)))


def without_labels(text: str, names: frozenset[str], language: str) -> str:
    """A line without the names printed before it: "Zer. Tra quest'arbori" -> "Tra quest'arbori", "LA CONTESSA. Più lieta"."""
    while True:
        m = re.match(r"^\W*((?:[^\W\d_]+['’]?\s+){0,2}[^\W\d_]+)\s*([.;:,)]+)\s*(?=[A-ZÀ-Ý(\"'])", text)
        if not m:
            m = re.match(r"^\W*((?:(?:IL|LA|LE|LES|DER|DIE|THE|D\.|DON|DONNA)\s*)?[A-ZÀ-Ý.']{3,})([\s.;:,)]+)(?=[A-ZÀ-Ý][a-zà-ÿ'’])", text)
            if not m:
                return text
        label = m.group(1).strip()
        tokens = [fold(t) for t in re.findall(r"[^\W\d_]+", label)]
        if not tokens:
            return text
        shouted = label.isupper() and len(label) >= 3
        named = all(any(n.startswith(t) or len(t) >= 3 and SequenceMatcher(None, t, n[:len(t)]).ratio() >= 0.66 for n in names) or
                    t in ("il", "la", "i", "le", "les", "der", "die") for t in tokens)
        loose = len(tokens) == 1 and len(tokens[0]) <= 4 and "." in m.group(2) and usual(tokens[0], language) < 4.0
        if not (shouted or loose or named and (len(tokens[0]) <= 4 or len(tokens) > 1) and usual(label, language) < 4.5):
            return text
        text = text[m.end():]


def sung(text: str, names: frozenset[str], language: str) -> float:
    """How much a text reads like something that is sung, from 0 to 1."""
    tokens = re.findall(r"[^\W\d_]+['’]?", text)
    if not tokens:
        return 0.0
    letters = sum(map(len, tokens))
    upper = sum(len(t) for t in tokens if t.isupper() and len(t) > 2) / letters
    if upper > 0.5:
        return 0.0
    if _list()[0] is not None and language in _list()[1]:
        real = sum(len(t) for t in tokens if usual(t, language) >= 2.0 or fold(t) in names) / letters
    else:
        real = 0.8
    score = real - upper
    if DIRECTIONS.search(text) or ROLES.match(text.strip()):
        score -= 0.5
    if sum(len(t) <= 2 for t in tokens) > 0.7 * len(tokens) and len(tokens) > 2:
        score -= 0.3
    return max(0.0, min(1.0, score))
