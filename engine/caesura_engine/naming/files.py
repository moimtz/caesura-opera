"""Titles -> file and folder names that Windows accepts (D19), and the library path of a section."""

from __future__ import annotations

import re

from caesura_engine.naming.conventions import Conventions
from caesura_engine.naming.titles import roman

# '?' is handled on its own (D19); these are the other characters Windows forbids in names.
FORBIDDEN = '<>:"/\\|*'
_QUESTION_BEFORE_WORD = re.compile(r"\?(\s+)(?=\w)")


def safe_name(text: str, folder: bool = False) -> tuple[str, list[str]]:
    """A name for a file or folder, and warnings for what had to be removed.

    - '?' followed by a space and a word becomes ',' ("Crudele? Ah no" -> "Crudele, Ah no"); any other '?' is
      removed ("Leporello, ove sei?" -> "Leporello, ove sei", "Partite?..." -> "Partite..."). Not a warning: it
      is the rule (D19). '¿', '¡' and '!' are kept.
    - The other forbidden characters are removed, with a warning, so the user can decide.
    - For a folder, trailing dots and spaces are removed (Windows drops them), with a warning. A file keeps
      them: its extension follows ("Ah, più non ragiono!....mp3").
    """
    warnings: list[str] = []
    name = _QUESTION_BEFORE_WORD.sub(r",\1", text).replace("?", "")
    removed = sorted({ch for ch in name if ch in FORBIDDEN or ord(ch) < 32})
    if removed:
        name = "".join(ch for ch in name if ch not in removed)
        warnings.append("removed from the file name: " + " ".join(removed))
    name = re.sub(r"\s{2,}", " ", name).strip()
    stripped = name.rstrip(". ") if folder else name
    if stripped != name:
        warnings.append("removed trailing dots or spaces")
        name = stripped
    return name, warnings


def act_folder(index: int, conv: Conventions, label: str | None = None) -> str:
    return label or conv.act_folder.format(roman=roman(index))


def section_path(
    composer: str, work_title: str, act_index: int, title: str, conv: Conventions, ext: str = "mp3",
    act_label: str | None = None,
) -> tuple[str, list[str]]:
    """'<composer>/<category>/<work>/<act>/<file>.<ext>', relative to the library root, and its warnings."""
    warnings: list[str] = []
    parts = []
    for raw in (composer, conv.category_folder, work_title, act_folder(act_index, conv, act_label)):
        part, w = safe_name(raw, folder=True)
        parts.append(part)
        warnings += w
    stem, w = safe_name(title)
    warnings += w
    return "/".join([*parts, f"{stem}.{ext}"]), warnings
