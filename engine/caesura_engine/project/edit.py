"""Edits of the cuts and fields of a project, as the app asks for them (POST /projects/<id>/edit).

Every edited value gets source 'manual' (it then wins over any analysis). Sections are edited as one flat list
per act; numbers are rebuilt from it: consecutive sections with the same number label form one number.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from caesura_engine.audio import total_duration
from caesura_engine.project.store import plain, value

MIN_SECTION = 0.5  # seconds: no section shorter than this
SECTION_FIELDS = {"kind", "incipit", "tempo_marking", "title", "characters"}
WORK_FIELDS = {"title", "composer"}
TAG_FIELDS = {"album", "artist", "orchestra", "composer", "genre"}


class EditError(ValueError):
    pass


@dataclass
class Flat:
    act: dict[str, Any]  # the act dict (index, label, ...) without its numbers
    number: dict[str, Any]  # the number dict the section came from (label, heading, ...) without sections
    section: dict[str, Any]


def flatten(project: dict[str, Any]) -> list[Flat]:
    out = []
    for a in project["acts"]:
        act = {k: v for k, v in a.items() if k != "numbers"}
        for n in a["numbers"]:
            number = {k: v for k, v in n.items() if k != "sections"}
            for s in n["sections"]:
                out.append(Flat(act, number, s))
    return out


def rebuild(project: dict[str, Any], flat: list[Flat]) -> None:
    """Acts and numbers from the flat list (acts keep their order by index; ids are renewed)."""
    acts: dict[int, dict[str, Any]] = {}
    for f in flat:
        idx = f.act["index"]
        act = acts.setdefault(idx, {**f.act, "id": f"a{idx}", "numbers": []})
        numbers = act["numbers"]
        label = plain(f.number.get("label"))
        if label is not None and numbers and plain(numbers[-1]["label"]) == label:
            numbers[-1]["sections"].append(f.section)
        else:
            numbers.append({**f.number, "id": f"a{idx}-n{len(numbers) + 1}", "sections": [f.section]})
    project["acts"] = [acts[i] for i in sorted(acts)]


def _find(flat: list[Flat], section_id: str) -> int:
    for i, f in enumerate(flat):
        if f.section["id"] == section_id:
            return i
    raise EditError(f"unknown section {section_id}")


def _new_id(flat: list[Flat]) -> str:
    used = {f.section["id"] for f in flat}
    n = len(flat) + 1
    while f"s{n}" in used:
        n += 1
    return f"s{n}"


def _manual(v: Any) -> dict[str, Any]:
    return value(v, "manual", 1)


def _empty_section(sid: str, start: float, end: float) -> dict[str, Any]:
    return {"id": sid, "kind": value("other", "default"), "incipit": value("", "default"),
            "start": _manual(round(start, 3)), "end": _manual(round(end, 3)), "title": value(None, "default")}


# ------------------------------------------------------------------------------------------------ operations

def start_manual(project: dict[str, Any]) -> None:
    """A project without sections gets one: the whole work, in act I, to be split with the cursor."""
    if any(n["sections"] for a in project["acts"] for n in a["numbers"]):
        return
    total = total_duration(project["inputs"]["audio"])
    project["acts"] = [{"id": "a1", "index": 1, "numbers": [
        {"id": "a1-n1", "label": value(None, "default"), "sections": [_empty_section("s1", 0.0, total)]}]}]


def split(project: dict[str, Any], section: str, time: float) -> str:
    """Cuts the section at `time`; the second part is a new section in the same number. Returns its id."""
    flat = flatten(project)
    i = _find(flat, section)
    s = flat[i].section
    start, end = plain(s["start"]), plain(s["end"])
    if not (start + MIN_SECTION <= time <= end - MIN_SECTION):
        raise EditError("the cut must be inside the section, at least half a second from its ends")
    new = _empty_section(_new_id(flat), time, end)
    s["end"] = _manual(round(time, 3))
    flat.insert(i + 1, Flat(flat[i].act, flat[i].number, new))
    rebuild(project, flat)
    return new["id"]


def merge_next(project: dict[str, Any], section: str) -> None:
    """Joins the section with the next one of its act (the next one's fields are dropped)."""
    flat = flatten(project)
    i = _find(flat, section)
    if i + 1 >= len(flat) or flat[i + 1].act["index"] != flat[i].act["index"]:
        raise EditError("there is no next section in this act")
    flat[i].section["end"] = _manual(plain(flat[i + 1].section["end"]))
    del flat[i + 1]
    rebuild(project, flat)


def move_cut(project: dict[str, Any], section: str, edge: str, time: float) -> None:
    """Moves the start or end of a section; a neighbour that touched that cut moves with it."""
    flat = flatten(project)
    i = _find(flat, section)
    s = flat[i].section
    time = round(time, 3)
    total = total_duration(project["inputs"]["audio"])
    if edge == "start":
        old = plain(s["start"])
        prev = flat[i - 1].section if i > 0 else None
        low = plain(prev["start"]) + MIN_SECTION if prev and abs(plain(prev["end"]) - old) < 1e-6 else 0.0
        if not (low <= time <= plain(s["end"]) - MIN_SECTION):
            raise EditError("the start must stay between the previous cut and the end of the section")
        s["start"] = _manual(time)
        if prev and abs(plain(prev["end"]) - old) < 1e-6:
            prev["end"] = _manual(time)
    elif edge == "end":
        old = plain(s["end"])
        nxt = flat[i + 1].section if i + 1 < len(flat) else None
        high = plain(nxt["end"]) - MIN_SECTION if nxt and abs(plain(nxt["start"]) - old) < 1e-6 else total
        if not (plain(s["start"]) + MIN_SECTION <= time <= high):
            raise EditError("the end must stay between the start of the section and the next cut")
        s["end"] = _manual(time)
        if nxt and abs(plain(nxt["start"]) - old) < 1e-6:
            nxt["start"] = _manual(time)
    else:
        raise EditError("edge must be 'start' or 'end'")
    rebuild(project, flat)


def set_number(project: dict[str, Any], section: str, label: str | None) -> None:
    """The number label of the section ('IV', 'Xb', or none); it joins neighbours with the same label."""
    flat = flatten(project)
    i = _find(flat, section)
    label = (label or "").strip() or None
    flat[i] = Flat(flat[i].act, {"label": _manual(label)}, flat[i].section)
    rebuild(project, flat)


def new_act(project: dict[str, Any], section: str) -> None:
    """Starts a new act at this section: it and the following sections of its act move to the next act index;
    later acts move one index up."""
    flat = flatten(project)
    i = _find(flat, section)
    idx = flat[i].act["index"]
    if i == 0 or flat[i - 1].act["index"] != idx:
        raise EditError("this section already starts its act")
    shifted: dict[int, dict[str, Any]] = {}
    for j, f in enumerate(flat):
        a = f.act["index"]
        if a > idx or (a == idx and j >= i):
            key = a if a > idx else -1
            if key not in shifted:
                base = f.act if a > idx else {k: v for k, v in f.act.items() if k != "label"}
                shifted[key] = {**base, "index": (a + 1) if a > idx else idx + 1}
            flat[j] = Flat(shifted[key], f.number, f.section)
    rebuild(project, flat)


def set_section_fields(project: dict[str, Any], section: str, fields: dict[str, Any]) -> None:
    unknown = set(fields) - SECTION_FIELDS
    if unknown:
        raise EditError(f"unknown section fields: {', '.join(sorted(unknown))}")
    flat = flatten(project)
    s = flat[_find(flat, section)].section
    for key, v in fields.items():
        if key in ("title", "tempo_marking") and isinstance(v, str) and not v.strip():
            v = None
        s[key] = _manual(v)


def set_work(project: dict[str, Any], fields: dict[str, Any]) -> None:
    for key, v in fields.items():
        if key == "language":
            project["work"]["language"] = str(v)
        elif key in WORK_FIELDS:
            project["work"][key] = _manual(v)
        elif key in TAG_FIELDS:
            tags = project.setdefault("tags", {})
            if v in (None, ""):
                tags.pop(key, None)  # back to the suggestion
            else:
                tags[key] = _manual(v)
        elif key == "naming":
            project["naming"] = {**project.get("naming", {}), **v}
        elif key == "export":
            project["export"] = {**project.get("export", {}), **v}
        else:
            raise EditError(f"unknown work field {key}")


def set_cast(project: dict[str, Any], cast: list[dict[str, Any]]) -> None:
    """The whole cast, in its fixed order. A character still named by a section cannot be removed."""
    import re

    out, seen = [], set()
    for c in cast:
        name = (c.get("name") or "").strip()
        if not name:
            raise EditError("every character needs a name")
        cid = c.get("id") or re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "character"
        base, k = cid, 2
        while cid in seen:
            cid, k = f"{base}_{k}", k + 1
        seen.add(cid)
        entry = {"id": cid, "name": name, "lrc_label": (c.get("lrc_label") or name).strip().upper()}
        if (c.get("possessive") or "").strip():
            entry["possessive"] = c["possessive"].strip()
        out.append(entry)
    used = {ch for f in flatten(project) for ch in (plain(f.section.get("characters")) or [])}
    missing = used - seen
    if missing:
        raise EditError(f"characters still used by sections: {', '.join(sorted(missing))}")
    project["cast"] = out


def set_singers(project: dict[str, Any], section: str, names: list[str]) -> None:
    """The singers of a section by name ("Leporello", "Rigoletto, Gilda"); a new name joins the cast."""
    import re

    ids = []
    for name in (n.strip() for n in names):
        if not name:
            continue
        found = next((c for c in project["cast"] if c["name"].lower() == name.lower()), None)
        if found is None:
            base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "character"
            cid, k = base, 2
            while any(c["id"] == cid for c in project["cast"]):
                cid, k = f"{base}_{k}", k + 1
            found = {"id": cid, "name": name, "lrc_label": name.upper()}
            project["cast"].append(found)
        ids.append(found["id"])
    flat = flatten(project)
    flat[_find(flat, section)].section["characters"] = _manual(ids)


def apply(project: dict[str, Any], op: dict[str, Any]) -> dict[str, Any]:
    """Applies one operation ({'op': name, ...}) to a copy of the project and returns it."""
    p = copy.deepcopy(project)
    name = op.get("op")
    if name == "start_manual":
        start_manual(p)
    elif name == "split":
        split(p, op["section"], float(op["time"]))
    elif name == "merge_next":
        merge_next(p, op["section"])
    elif name == "move_cut":
        move_cut(p, op["section"], op["edge"], float(op["time"]))
    elif name == "set_number":
        set_number(p, op["section"], op.get("label"))
    elif name == "new_act":
        new_act(p, op["section"])
    elif name == "set_section":
        set_section_fields(p, op["section"], op["fields"])
    elif name == "set_work":
        set_work(p, op["fields"])
    elif name == "set_cast":
        set_cast(p, op["cast"])
    elif name == "set_singers":
        set_singers(p, op["section"], op["names"])
    else:
        raise EditError(f"unknown operation {name!r}")
    return p
