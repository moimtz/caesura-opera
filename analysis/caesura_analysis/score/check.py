"""A page to check the reading by eye: each note the app read, with its name, over the picture of the page; the clef and
the key it read at the start of each staff, and each clef written inside a staff. Clicks on a note mark it as read at
the wrong height, then as no note at all (a rest, a dot, a letter), then clear it; a click elsewhere marks a note it
missed.
The marks are kept in the browser and can be saved as JSON: they give how well the notes of a real score are read.

The names are those of the notes as written (what the eye sees on the page), not as they sound. One HTML file with its
pictures, in data/analysis/<score>/ (not in git: it shows the user's scores)."""

from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path

from caesura_analysis import REPO_ROOT
from caesura_analysis.score import pages, pitches
from caesura_analysis.score.layout import PageMap, StaffMap

NAMES = ["Do", "Re", "Mi", "Fa", "Sol", "La", "Si"]
SIGNS = {-1: "♭", 1: "♯", 2: "𝄪", -2: "𝄫"}
CLEFS = {"G": "Sol", "G8": "Sol de tenor (8.ª baja)", "F": "Fa", "C": "Do 3.ª", "C4": "Do 4.ª", "C1": "Do 1.ª"}
DPI = 200


def name(step: int, alter: int) -> str:
    """"Si♭4": the note as written, with the octave of middle C as 4."""
    return f"{NAMES[step % 7]}{SIGNS.get(alter, '')}{step // 7}"


def notes_of(pm: PageMap) -> list[dict]:
    """Each head read on a page, where it is on the page as printed and what it is: {"x", "y", "name", "staff"}."""
    out = []
    for _, staves, edges in pitches.spans(pm):
        for s in staves:
            written = pitches.written(s, edges)
            k = 0
            for bar, (x0, x1) in enumerate(edges):
                inside = sorted((n for n in s.noteheads if x0 <= n.x < x1), key=lambda n: n.x)
                for head in inside:  # `written` goes through the heads of a bar in this same order
                    if k < len(written) and written[k][0] == bar:
                        _, _, step, alter, _ = written[k]
                        out.append({"x": head.x, "y": round(pm.on_page(head.x, head.y)), "name": name(step, alter),
                                    "staff": s.index})
                        k += 1
            if s.clef not in pitches.TOP_LINE:
                out += [{"x": n.x, "y": round(pm.on_page(n.x, n.y)), "name": "?", "staff": s.index} for n in s.noteheads]
    return out


def _head(s: StaffMap) -> str:
    key = "" if not s.key else f" · {abs(s.key)}{'♯' if s.key > 0 else '♭'}"
    return f"{CLEFS.get(s.clef, 'sin clave')}{key}"


def write(pdf: str, maps: list[PageMap], name_: str) -> Path:
    out = REPO_ROOT / "data" / "analysis" / name_
    (out / "check").mkdir(parents=True, exist_ok=True)
    sections, total = [], 0
    reading = hashlib.sha1()  # marks are kept by the number of a note: another reading numbers them otherwise
    for pm in maps:
        scale = DPI / pm.dpi
        picture = f"check/{pm.page + 1:04d}.png"
        pages.picture(pdf, pm.page, DPI).save(out / picture)
        w, h = int(pm.width * scale), int(pm.height * scale)
        found = notes_of(pm)
        total += len(found)
        reading.update(json.dumps([pm.page, [(n["x"], n["y"]) for n in found]]).encode())
        dots = "".join(f'<g class="n" data-i="{i}"><circle cx="{n["x"] * scale:.1f}" cy="{n["y"] * scale:.1f}" r="{0.55 * pm.staves[n["staff"]].spacing * scale:.1f}"/>'
                       f'<text x="{n["x"] * scale + 0.7 * pm.staves[n["staff"]].spacing * scale:.1f}" y="{n["y"] * scale - 2:.1f}">{html.escape(n["name"])}</text></g>'
                       for i, n in enumerate(found))
        heads = "".join(f'<text class="head" x="{s.left * scale + 2:.1f}" y="{pm.on_page(s.left, s.bottom + 1.3 * s.spacing) * scale:.1f}">'
                        f'{html.escape(_head(s))}</text>' for s in pm.staves)
        heads += "".join(f'<text class="head" x="{x * scale:.1f}" y="{pm.on_page(x, s.bottom + 1.3 * s.spacing) * scale:.1f}">'
                         f'{html.escape(CLEFS.get(clef, clef))}</text>' for s in pm.staves for x, clef in s.clefs)
        sections.append(f"""
<section data-page="{pm.page + 1}">
  <h2>Página {pm.page + 1} <small>{len(found)} notas leídas · <span class="tally"></span></small></h2>
  <div class="pic"><svg viewBox="0 0 {w} {h}" data-w="{w}">
    <image href="{picture}" width="{w}" height="{h}"/>{heads}{dots}<g class="missing"></g></svg></div>
</section>""")
    page = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>Revisar las notas: {html.escape(name_)}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;color:#222}}
header{{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;padding:8px 16px;z-index:2;display:flex;gap:18px;align-items:center;flex-wrap:wrap}}
header b{{font-size:15px}} .pic{{overflow:auto;border:1px solid #ccc;margin:0 16px 24px}}
section h2{{margin:16px;font-size:17px}} svg{{display:block}}
.n circle{{fill:rgba(46,160,67,.12);stroke:#2ea043;stroke-width:1.5;cursor:pointer}}
.n text{{font-size:11px;fill:#1a7f37;pointer-events:none;paint-order:stroke;stroke:#fff;stroke-width:3px}}
.n.bad circle{{fill:rgba(220,38,38,.25);stroke:#dc2626;stroke-width:2.5}} .n.bad text{{fill:#dc2626}}
.n.none circle{{fill:rgba(234,88,12,.25);stroke:#ea580c;stroke-width:2.5}} .n.none text{{fill:#ea580c;text-decoration:line-through}}
.labels-off .n text{{display:none}} .head{{font-size:12px;fill:#6f42c1;paint-order:stroke;stroke:#fff;stroke-width:3px}}
.missing circle{{fill:rgba(37,99,235,.2);stroke:#2563eb;stroke-width:2.5;cursor:pointer}}
</style></head><body>
<header><b>Revisar las notas: {html.escape(name_)}</b>
<span>Clic en una nota: <span style="color:#dc2626">altura mal</span>; otro: <span style="color:#ea580c">no es una nota</span>; otro: sin marca.
Clic donde falta una nota: <span style="color:#2563eb">no leída</span> (clic en ella para quitarla).</span>
<label><input type="checkbox" id="labels" checked> nombres</label>
<label>tamaño <input type="range" id="zoom" min="0.5" max="3" step="0.1" value="1"></label>
<span id="all"></span><button id="save">Guardar marcas (JSON)</button></header>
<p style="margin:8px 16px;color:#555">Los nombres son las notas como están escritas (Do4 = do central). En morado, bajo el comienzo
de cada pentagrama, la clave y la armadura leídas; también bajo cada cambio de clave dentro del pentagrama. Las marcas se
guardan en este navegador. Los instrumentos transpositores se revisan como están escritos, no como suenan.</p>
{''.join(sections)}
<script>
const KEY = "check:" + {json.dumps(name_)} + ":" + {json.dumps(reading.hexdigest()[:10])};
const state = JSON.parse(localStorage.getItem(KEY) || "{{}}");
const NS = "http://www.w3.org/2000/svg";
function page(sec) {{ const p = sec.dataset.page; state[p] = state[p] || {{}}; state[p].wrong = state[p].wrong || []; state[p].none = state[p].none || []; state[p].missing = state[p].missing || []; return state[p]; }}
function tally() {{
  let read = 0, wrong = 0, none = 0, missing = 0;
  document.querySelectorAll("section").forEach(sec => {{
    const s = page(sec), n = sec.querySelectorAll(".n").length;
    read += n; wrong += s.wrong.length; none += s.none.length; missing += s.missing.length;
    sec.querySelector(".tally").textContent = `${{s.wrong.length}} altura mal · ${{s.none.length}} no son notas · ${{s.missing.length}} sin leer`;
  }});
  const truth = read - none + missing, right = read - none - wrong;
  document.getElementById("all").textContent = truth ? `Bien: ${{right}} de ${{truth}} notas (${{(100 * right / truth).toFixed(1)}} %)` : "";
  localStorage.setItem(KEY, JSON.stringify(state));
}}
function drawMissing(sec) {{
  const g = sec.querySelector(".missing"); g.innerHTML = "";
  page(sec).missing.forEach(([x, y], i) => {{
    const c = document.createElementNS(NS, "circle"); c.setAttribute("cx", x); c.setAttribute("cy", y); c.setAttribute("r", 9);
    c.addEventListener("click", e => {{ e.stopPropagation(); page(sec).missing.splice(i, 1); drawMissing(sec); tally(); }});
    g.appendChild(c);
  }});
}}
document.querySelectorAll("section").forEach(sec => {{
  const s = page(sec), svg = sec.querySelector("svg");
  sec.querySelectorAll(".n").forEach(n => {{
    const i = +n.dataset.i;
    if (s.wrong.includes(i)) n.classList.add("bad");
    if (s.none.includes(i)) n.classList.add("none");
    n.addEventListener("click", e => {{
      e.stopPropagation();
      // no mark -> wrong height -> no note at all -> no mark
      if (n.classList.contains("bad")) {{ n.classList.replace("bad", "none"); s.wrong = s.wrong.filter(x => x !== i); s.none.push(i); }}
      else if (n.classList.contains("none")) {{ n.classList.remove("none"); s.none = s.none.filter(x => x !== i); }}
      else {{ n.classList.add("bad"); s.wrong.push(i); }}
      tally();
    }});
  }});
  svg.addEventListener("click", e => {{
    const p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY;
    const q = p.matrixTransform(svg.getScreenCTM().inverse());
    s.missing.push([Math.round(q.x), Math.round(q.y)]); drawMissing(sec); tally();
  }});
  drawMissing(sec);
}});
function zoom() {{ document.querySelectorAll(".pic svg").forEach(s => s.style.width = (s.dataset.w * document.getElementById("zoom").value) + "px"); }}
document.getElementById("zoom").addEventListener("input", zoom); zoom();
document.getElementById("labels").addEventListener("change", e => document.body.classList.toggle("labels-off", !e.target.checked));
document.getElementById("save").addEventListener("click", () => {{
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify({{score: {json.dumps(name_)}, reading: {json.dumps(reading.hexdigest()[:10])}, dpi: {DPI}, pages: state}}, null, 1)], {{type: "application/json"}}));
  a.download = {json.dumps(name_)} + "-check.json"; a.click();
}});
tally();
</script></body></html>"""
    path = out / "check.html"
    path.write_text(page, encoding="utf-8")
    return path
