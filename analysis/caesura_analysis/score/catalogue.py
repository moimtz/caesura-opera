"""The catalogue of musical symbols: every symbol of SMuFL (shared/data/smufl/), with what it means to the reader
(shared/data/symbols.json), grouped as MuseScore Studio groups them in its palettes.

The reader may only name symbols of this catalogue: what fits none of them is left unknown, not given the nearest name.
For each one the catalogue says where it sits (on a line, left of a head, above the staff), what it belongs to, what
is usually near it and what it can be taken for: what the rules weigh when a shape alone does not decide.

`write` draws the whole catalogue in one HTML page, palette by palette, with the Bravura font of the reader."""

from __future__ import annotations

import html
import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from caesura_analysis import SHARED_DIR

DATA = SHARED_DIR / "data"
FONT = Path(__file__).parent / "fonts" / "Bravura.otf"
SCOPES = ("common", "rare", "other")
READ = ("yes", "seen", "planned", "no")


@dataclass
class Entry:
    name: str  # SMuFL name ("accidentalSharp"), or the id of a drawn element ("beam")
    code: int | None  # code point in a SMuFL font; None for what is drawn with lines
    description: str  # SMuFL's own
    group: str  # SMuFL range; "drawn" for lines
    palette: str
    scope: str
    facts: dict = field(default_factory=dict)  # means, place, on, near, confused, xml, level, read, kind

    @property
    def read(self) -> str:
        return self.facts.get("read", "no")


@dataclass
class Catalogue:
    palettes: list[dict]
    entries: dict[str, Entry]

    def palette(self, pid: str) -> list[Entry]:
        return [e for e in self.entries.values() if e.palette == pid]

    def by_code(self, code: int) -> Entry | None:
        return next((e for e in self.entries.values() if e.code == code), None)

    def by_kind(self, kind: str) -> list[Entry]:
        return [e for e in self.entries.values() if e.facts.get("kind") == kind]


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load() -> Catalogue:
    names = _json(DATA / "smufl" / "glyphnames.json")
    ranges = _json(DATA / "smufl" / "ranges.json")
    ours = _json(DATA / "symbols.json")
    group = {g: r for r, v in ranges.items() for g in v["glyphs"]}
    entries = {}
    for name, v in names.items():
        r = group.get(name, "")
        palette, scope = ours["ranges"].get(r, ("other", "other"))
        facts = dict(ours["glyphs"].get(name, {}))
        if not facts and scope == "common":  # common is only what has facts
            scope = "rare"
        entries[name] = Entry(name, int(v["codepoint"][2:], 16), v["description"], r, facts.pop("palette", palette),
                              facts.pop("scope", scope), facts)
    for d in ours["drawn"]:
        facts = {k: v for k, v in d.items() if k not in ("id", "palette", "scope")}
        entries[d["id"]] = Entry(d["id"], None, d["means"], "drawn", d["palette"], d.get("scope", "common"), facts)
    return Catalogue(ours["palettes"], entries)


# The page

FACT_NAMES = {"means": "Means", "place": "Where", "on": "Belongs to", "near": "Usually near", "confused": "Taken for",
              "xml": "MusicXML", "level": "Level", "kind": "Name in the reader"}
LEVELS = {"A": "skeleton", "B": "pitches", "C": "rhythm", "D": "expression"}
READ_NAMES = {"yes": "read", "seen": "seen, not used yet", "planned": "to be read", "no": "not read"}
EM = 100  # font size of the drawings: one em is four staff spaces


@lru_cache(maxsize=1)
def _font():
    from PIL import ImageFont

    return ImageFont.truetype(str(FONT), EM)


def _glyph_svg(code: int) -> str:
    """The glyph in a box at least one em high, so that every symbol is drawn at the same scale, and a large one (a
    brace) is made smaller to fit instead of being cut."""
    left, top, right, bottom = _font().getbbox(chr(code), anchor="ls")
    w, h = max(right - left, 1), max(bottom - top, 1)
    width, height = max(w, 0.6 * EM) + 10, max(h, EM) + 10
    x0, y0 = left - (width - w) / 2, top - (height - h) / 2
    return (f'<svg viewBox="{x0:.0f} {y0:.0f} {width:.0f} {height:.0f}"><text font-family="Bravura" font-size="{EM}">'
            f'&#x{code:X};</text></svg>')


def _bravura(code: int, x: float, y: float, size: float = 40) -> str:
    return f'<text x="{x}" y="{y}" font-family="Bravura" font-size="{size}">&#x{code:X};</text>'


def _words(text: str, x: float, y: float, size: float = 18, style: str = "") -> str:
    return f'<text x="{x}" y="{y}" font-family="Georgia,serif" font-size="{size}" {style}>{html.escape(text)}</text>'


BLACK, BREVE, SHARP = 0xE0A4, 0xE0A1, 0xE262
LINE = 'fill="none" stroke="currentColor" stroke-width="3"'
_STAFF = "".join(f'<line x1="5" x2="95" y1="{y}" y2="{y}" stroke="currentColor" stroke-width="1.2"/>' for y in range(30, 80, 10))

# What is drawn with lines has no glyph: a small picture of it instead (100 x 100)
DRAWN = {
    "key signature": _STAFF + _bravura(SHARP, 30, 30) + _bravura(SHARP, 48, 45),
    "beam": _bravura(BLACK, 18, 78) + _bravura(BLACK, 58, 70) + f'<path d="M30 76V30M70 68V22" {LINE}/>'
            '<path d="M29 26L71 18L71 26L29 34Z" fill="currentColor"/>',
    "beam corner": _bravura(BLACK, 18, 78) + _bravura(BLACK, 58, 70) + f'<path d="M30 76V30M70 68V22" {LINE}/>'
                   '<path d="M29 26L71 18L71 26L29 34Z M71 30L58 32.5L58 40L71 37.5Z" fill="currentColor"/>',
    "slur": _bravura(BLACK, 6, 82, 60) + _bravura(BLACK, 76, 82, 60) + f'<path d="M18 68Q50 20 86 68" {LINE}/>',
    "tie": _bravura(BLACK, 8, 58, 60) + _bravura(BLACK, 74, 58, 60) + f'<path d="M22 72Q50 94 82 72" {LINE}/>',
    "hairpin": f'<path d="M12 50L88 34M12 50L88 66" {LINE}/>',
    "volta": f'<path d="M10 85V25H92" {LINE}/>' + _words("1.", 18, 52, 26),
    "tuplet bracket": f'<path d="M12 46V34H40M60 34H88V46" {LINE}/>' + _words("3", 44, 42, 20, 'font-style="italic"'),
    "octave line": _words("8va", 6, 40, 20, 'font-style="italic"') + f'<path d="M40 34H86V46" {LINE} stroke-dasharray="6 5"/>',
    "glissando": _bravura(BLACK, 4, 84, 60) + _bravura(BLACK, 76, 26, 60) + f'<path d="M26 76L74 36" {LINE}/>',
    "multi-bar rest number": f'<path d="M12 42V70M88 42V70" {LINE}/><rect x="12" y="50" width="76" height="12" '
                             'fill="currentColor"/>' + _words("12", 38, 36, 20, 'font-weight="bold"'),
    "longa stem": _bravura(BREVE, 28, 50, 60) + f'<path d="M53 50V96" {LINE}/>',
    "words": _words("Allegro", 8, 58, 22, 'font-style="italic" font-weight="bold"'),
    "rehearsal mark": f'<rect x="32" y="28" width="36" height="40" {LINE}/>' + _words("A", 39, 60, 28, 'font-weight="bold"'),
    "instrument name": _words("Violino I", 6, 58, 20),
    "lyrics": _words("a - mor", 14, 58, 22),
    "bar number": _words("12", 36, 58, 24, 'font-style="italic"'),
}

STYLE = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#111418);--ink:light-dark(#14171c,#e6e8ec);--soft:light-dark(#5d6470,#9aa1ad);
--line:light-dark(#dde0e5,#2b3038);--yes:light-dark(#11703a,#6fd39a);--seen:light-dark(#0b4f8a,#7fb6ea);--plan:light-dark(#9a5b00,#f0b357)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 18px;z-index:1}
h1{font-size:22px;margin:0 0 6px}h2{font-size:19px;margin:26px 0 8px}main{padding:0 18px 40px;max-width:1300px}
.bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center}input,select{font:inherit;padding:5px 8px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:6px}
.g{border:1px solid var(--line);border-radius:6px;padding:4px 6px;cursor:pointer;background:none;color:inherit;text-align:left}
.g.c{border-color:currentColor}.sym{height:70px;display:flex;justify-content:center}.sym svg{height:100%;max-width:100%;fill:currentColor}
.n{font-size:12px;overflow-wrap:anywhere}.s{font-size:11px;color:var(--soft)}
.yes{color:var(--yes)}.seen{color:var(--seen)}.planned{color:var(--plan)}
dialog{max-width:560px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink)}
dialog .sym{height:140px}dt{font-weight:600;margin-top:6px}dd{margin:0}
"""


VIEWS = {"key signature": "0 18 100 64", "octave line": "0 12 100 46", "words": "0 30 100 40", "lyrics": "0 30 100 40",
         "instrument name": "0 30 100 40", "bar number": "0 30 100 40"}  # where the drawing does not fill its square


def _picture(e: Entry) -> str:
    if e.code is not None:
        return _glyph_svg(e.code)
    return f'<svg viewBox="{VIEWS.get(e.name, "0 0 100 100")}">{DRAWN.get(e.name, "")}</svg>'


def _card(e: Entry) -> str:
    status = e.read if e.facts else ""
    return (f'<button class="g{" c" if e.facts else ""}" data-n="{html.escape(e.name)}" data-s="{e.scope}" '
            f'data-r="{status}"><div class="sym">{_picture(e)}</div><div class="n">{html.escape(e.name)}</div>'
            f'<div class="s {status}">{READ_NAMES.get(status, "")}</div></button>')


def write(out: Path) -> Path:
    cat = load()
    out.parent.mkdir(parents=True, exist_ok=True)
    font = Path(os.path.relpath(FONT, out.parent)).as_posix()
    palettes = {p["id"]: p["name"] for p in cat.palettes}
    info = {e.name: {"d": e.description, "g": e.group, "p": palettes[e.palette], "s": e.scope,
                     "c": f"U+{e.code:04X}" if e.code is not None else "drawn with lines", "f": e.facts}
            for e in cat.entries.values()}
    sections = []
    for p in cat.palettes:
        found = sorted(cat.palette(p["id"]), key=lambda e: (SCOPES.index(e.scope), not e.facts, e.code or 0))
        if found:
            sections.append(f'<section><h2>{html.escape(p["name"])} <span class="s">{len(found)}</span></h2>'
                            f'<div class="grid">{"".join(map(_card, found))}</div></section>')
    known = sum(1 for e in cat.entries.values() if e.facts)
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Symbol catalogue</title>
<style>@font-face{{font-family:Bravura;src:url("{font}")}}{STYLE}</style></head><body>
<header><h1>Symbol catalogue</h1><div class="bar">
<input id="q" type="search" placeholder="Search a name or a meaning">
<select id="scope"><option value="common">Common in opera</option><option value="rare">Common and rare</option>
<option value="all">All ({len(cat.entries)})</option></select>
<label><input id="mine" type="checkbox"> With facts only ({known})</label></div></header>
<main><p class="s">The symbols of SMuFL (W3C Music Notation Community Group), grouped as the palettes of MuseScore
Studio. With a border: they have facts. Click one to see them.</p>{"".join(sections)}</main>
<dialog id="d"><div id="dc"></div><form method="dialog"><button>Close</button></form></dialog>
<script>
const INFO={json.dumps(info, ensure_ascii=False)};
const FACTS={json.dumps(FACT_NAMES)},READ={json.dumps(READ_NAMES)},LEVEL={json.dumps(LEVELS)};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}})[c]);
function show(){{
  const q=document.getElementById('q').value.trim().toLowerCase(),sc=document.getElementById('scope').value,
    mine=document.getElementById('mine').checked;
  for(const sec of document.querySelectorAll('section')){{let any=0;
    for(const b of sec.querySelectorAll('.g')){{const n=b.dataset.n,i=INFO[n],s=b.dataset.s;
      const ok=(sc==='all'||s==='common'||(sc==='rare'&&s==='rare'))&&(!mine||b.dataset.r)&&
        (!q||n.toLowerCase().includes(q)||i.d.toLowerCase().includes(q)||(i.f.means||'').toLowerCase().includes(q));
      b.hidden=!ok;any+=ok}}
    sec.hidden=!any}}
}}
for(const id of ['q','scope','mine'])document.getElementById(id).addEventListener('input',show);
document.querySelector('main').addEventListener('click',ev=>{{const b=ev.target.closest('.g');if(!b)return;
  const n=b.dataset.n,i=INFO[n];
  let h=`<div class="sym">${{b.querySelector('.sym').innerHTML}}</div><h2>${{esc(n)}}</h2>`+
    `<p class="s">${{esc(i.d)}} · ${{esc(i.c)}} · ${{esc(i.p)}} · ${{esc(i.g)}} · ${{esc(i.s)}}</p><dl>`;
  for(const[k,v]of Object.entries(i.f)){{if(k==='read')continue;
    const t=Array.isArray(v)?v.join(', '):k==='level'?`${{v}} (${{LEVEL[v]||''}})`:v;
    h+=`<dt>${{esc(FACTS[k]||k)}}</dt><dd>${{esc(t)}}</dd>`}}
  if(i.f.read)h+=`<dt>State</dt><dd class="${{i.f.read}}">${{esc(READ[i.f.read])}}</dd>`;
  document.getElementById('dc').innerHTML=h+'</dl>';document.getElementById('d').showModal()}});
show();
</script></body></html>"""
    out.write_text(page, encoding="utf-8")
    return out
