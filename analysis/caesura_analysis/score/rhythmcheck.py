"""A page to check the rhythm by eye: over the picture of each page, every bar with what the reader read in it (the value
of each note and rest, the time of the bar), framed green when it adds up to its time and orange when it does not. Clicks on
a bar mark it as read wrong, then as read right, then clear it; a page ticked as checked counts its bars left unmarked as
right. The marks are kept in the browser and can be saved as JSON: they say how well the rhythm of a real score is read,
and which bars that add up are wrong all the same.

One HTML file with its pictures, in data/analysis/<score>/ (not in git: it shows the user's scores)."""

from __future__ import annotations

import hashlib
import html
import json
from fractions import Fraction
from pathlib import Path

from caesura_analysis import REPO_ROOT
from caesura_analysis.score import pages, rhythm, values
from caesura_analysis.score.layout import PageMap

DPI = 200
FIGURES = {Fraction(8): "0", Fraction(4): "1", Fraction(2): "2", Fraction(1): "4", Fraction(1, 2): "8",
           Fraction(1, 4): "16", Fraction(1, 8): "32"}


def label(e: rhythm.Event) -> str:
    """"8.", "16³", "s4", "s compás", "a8" (grace): what the reader read, short."""
    if e.rest and e.value is None:
        return "s compás"
    figure = FIGURES.get(e.value, "?") if e.value is not None else FIGURES.get(e.length, "?")
    text = figure + "." * e.dots + ("³" if e.tuplet == 3 else "")
    return ("s" if e.rest else "a" if e.grace else "") + text


def _read_label(item) -> str:
    """The label of a note or rest as read (score/values.py), for a bar whose values did not fit."""
    if isinstance(item, values.Rest):
        plain = values.REST[item.kind]
    else:
        plain = values.HEAD[item.kind] if item.kind != "filled" else Fraction(1, 2 ** item.beams)
    text = FIGURES.get(plain, "?") + "." * item.dots + ("³" if item.tuplet == 3 else "")
    return ("s" if isinstance(item, values.Rest) else "a" if item.grace else "") + text


def bars_of(pdf: str, pm: PageMap, time: str | None, carried: dict | None = None) -> tuple[list[dict], str | None]:
    """Each bar of each staff of a page as read, on the page as printed: its frame, whether it adds up, its time (marked
    when no sign gave it), and the labels of its notes and rests."""
    systems, time_after, reasons = rhythm.read_page(pdf, pm, time, carried)
    inferred = {int(r.split(":")[0].split()[1]) - 1 for r in reasons}
    out, k, before = [], 0, None
    for sb in systems:
        for b, ((x0, x1), when) in enumerate(zip(sb.edges, sb.times)):
            changed, before = b == 0 or when != before, when  # shown at each system and at each change
            for s in sb.staves:
                events = sb.events[s.index][b]
                sp = s.spacing
                room = rhythm.metre_length(when)
                notes = [e for e in events if e.read and e.x is not None]
                labels = [[e.x, round(pm.on_page(e.x, (s.top - 1.4 * sp) if e.voice == 1 else (s.bottom + 2.2 * sp))),
                           label(e), False] for e in notes]
                if not notes and s.values is not None:  # the values did not fit: what was read of each, all the same
                    items = [q for q in [*s.values.chords, *s.values.rests] if x0 <= q.x < x1]
                    labels = [[q.x, round(pm.on_page(q.x, s.top - 1.4 * sp)), _read_label(q), True] for q in items]
                out.append({
                    "staff": s.index, "box": [x0, round(pm.on_page(x0, s.top - 0.6 * sp)), x1,
                                              round(pm.on_page(x0, s.bottom + 0.6 * sp))],
                    "sums": rhythm.sums(events, room), "notes": any(not e.rest for e in events),
                    "borrowed": any(e.borrowed for e in events),
                    "time": when, "show_time": changed and s is sb.staves[0], "inferred": k in inferred,
                    "labels": labels,
                })
            k += 1
    return out, time_after


def write(pdf: str, maps: list[PageMap], name_: str) -> Path:
    out = REPO_ROOT / "data" / "analysis" / name_
    (out / "check").mkdir(parents=True, exist_ok=True)
    sections, time, carried = [], None, {}
    reading = hashlib.sha1()  # marks are kept by the number of a bar: another reading numbers them otherwise
    for pm in maps:
        scale = DPI / pm.dpi
        picture = f"check/{pm.page + 1:04d}.png"
        pages.picture(pdf, pm.page, DPI).save(out / picture)
        w, h = int(pm.width * scale), int(pm.height * scale)
        found, time = bars_of(pdf, pm, time, carried)
        notes = [(s.header_end, round(pm.on_page(s.header_end, s.top - 0.4 * s.spacing)), s.says +
                  (f" → toca con {s.doubles or 'el pentagrama de arriba'}" if s.doubles is not None else ""))
                 for s in pm.staves if s.says]
        reading.update(json.dumps([pm.page, [b["box"] for b in found]]).encode())
        parts = []
        for i, b in enumerate(found):
            left, t, r, bt = (v * scale for v in b["box"])
            kind = ("sums borrowed" if b["borrowed"] else "sums") if b["sums"] else "doubt"
            parts.append(f'<rect class="bar {kind}" data-i="{i}" data-notes="{int(b["notes"])}" data-sums="{int(b["sums"])}" '
                         f'x="{left:.1f}" y="{t:.1f}" width="{r - left:.1f}" height="{bt - t:.1f}"/>')
            if b["show_time"] and b["time"]:
                parts.append(f'<text class="time" x="{left + 2:.1f}" y="{t - 4:.1f}">{html.escape(b["time"])}'
                             f'{"*" if b["inferred"] else ""}</text>')
            parts += [f'<text class="v{" raw" if raw else ""}" x="{x * scale:.1f}" y="{y * scale:.1f}">{html.escape(text)}</text>'
                      for x, y, text, raw in b["labels"]]
        parts += [f'<text class="says" x="{x * scale:.1f}" y="{y * scale:.1f}">{html.escape(text)}</text>'
                  for x, y, text in notes]
        sections.append(f"""
<section data-page="{pm.page + 1}">
  <h2>Página {pm.page + 1} <small>{sum(b["notes"] for b in found)} compases con notas ·
  <label><input type="checkbox" class="done"> revisada: lo que no marqué está bien</label> · <span class="tally"></span></small></h2>
  <div class="pic"><svg viewBox="0 0 {w} {h}" data-w="{w}"><image href="{picture}" width="{w}" height="{h}"/>{"".join(parts)}</svg></div>
</section>""")
    page = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>Revisar el ritmo: {html.escape(name_)}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;color:#222}}
header{{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;padding:8px 16px;z-index:2;display:flex;gap:18px;align-items:center;flex-wrap:wrap}}
header b{{font-size:15px}} .pic{{overflow:auto;border:1px solid #ccc;margin:0 16px 24px}}
section h2{{margin:16px;font-size:17px}} section h2 small{{font-weight:normal}} svg{{display:block}}
.bar{{fill:transparent;stroke-width:1.5;cursor:pointer}} .bar.sums{{stroke:#2ea043}} .bar.borrowed{{stroke:#2563eb;stroke-width:2.5}} .bar.doubt{{stroke:#ea580c;stroke-dasharray:5 3}}
.bar.bad{{fill:rgba(220,38,38,.22);stroke:#dc2626;stroke-width:2.5;stroke-dasharray:none}}
.bar.good{{fill:rgba(46,160,67,.18);stroke:#2ea043;stroke-width:2.5;stroke-dasharray:none}}
.v{{font-size:10px;fill:#1d4ed8;pointer-events:none;paint-order:stroke;stroke:#fff;stroke-width:3px;text-anchor:middle}}
.v.raw{{fill:#6b7280}} .says{{font-size:12px;font-style:italic;fill:#b45309;paint-order:stroke;stroke:#fff;stroke-width:3px}} .labels-off .v{{display:none}} .time{{font-size:13px;font-weight:bold;fill:#6f42c1;paint-order:stroke;stroke:#fff;stroke-width:3px}}
</style></head><body>
<header><b>Revisar el ritmo: {html.escape(name_)}</b>
<span>Clic en un compás: <span style="color:#dc2626">mal leído</span>; otro: <span style="color:#2ea043">bien</span>; otro: sin marca.</span>
<label><input type="checkbox" id="labels" checked> valores</label>
<label>tamaño <input type="range" id="zoom" min="0.5" max="3" step="0.1" value="1.2"></label>
<span id="all"></span><button id="save">Guardar marcas (JSON)</button></header>
<p style="margin:8px 16px;color:#555">Sobre cada nota, su valor leído: 1 redonda, 2 blanca, 4 negra, 8 corchea, 16 semicorchea,
32 fusa; un punto por puntillo; ³ tresillo; «s» delante, silencio («s compás», el de todo el compás); «a», nota de adorno. La
segunda voz de un pentagrama va debajo de él. En café, lo que se leyó escrito donde no había música («Col Celli») y
lo que el lector entendió. En morado, la métrica de los compases (con * cuando no la dio un signo impreso).
Marco verde: lo leído suma la métrica; azul: suma con las duraciones de otro pentagrama que tiene sus notas en las
mismas columnas; naranja punteado: no suma (en gris, lo que se leyó de cada nota y silencio). Un compás está bien solo si
cada nota y silencio tiene su valor y no falta ni sobra ninguno. Marca solo los que están mal y luego la casilla «revisada».</p>
{"".join(sections)}
<script>
const KEY = "rhythm:" + {json.dumps(name_)} + ":" + {json.dumps(reading.hexdigest()[:10])};
const state = JSON.parse(localStorage.getItem(KEY) || "{{}}");
function page(sec) {{ const p = sec.dataset.page; state[p] = state[p] || {{wrong: [], right: [], done: false}}; return state[p]; }}
function tally() {{
  let checked = 0, right = 0, sums = 0, sumsRight = 0;
  document.querySelectorAll("section").forEach(sec => {{
    const s = page(sec);
    let c = 0, r = 0;
    sec.querySelectorAll(".bar").forEach(b => {{
      if (b.dataset.notes !== "1") return;
      const i = +b.dataset.i, bad = s.wrong.includes(i), good = s.right.includes(i) || (s.done && !bad);
      if (!bad && !good) return;
      c++; r += good;
      if (b.dataset.sums === "1") {{ sums++; sumsRight += good; }}
    }});
    checked += c; right += r;
    sec.querySelector(".tally").textContent = `${{s.wrong.length}} mal · ${{c}} revisados`;
  }});
  document.getElementById("all").textContent = checked ?
    `Bien: ${{right}} de ${{checked}} compases con notas (${{(100 * right / checked).toFixed(1)}} %) · de los que suman, bien ${{sumsRight}} de ${{sums}}` : "";
  localStorage.setItem(KEY, JSON.stringify(state));
}}
document.querySelectorAll("section").forEach(sec => {{
  const s = page(sec), done = sec.querySelector(".done");
  done.checked = s.done;
  done.addEventListener("change", () => {{ s.done = done.checked; tally(); }});
  sec.querySelectorAll(".bar").forEach(b => {{
    const i = +b.dataset.i;
    if (s.wrong.includes(i)) b.classList.add("bad");
    if (s.right.includes(i)) b.classList.add("good");
    b.addEventListener("click", () => {{
      // no mark -> wrong -> right -> no mark
      if (b.classList.contains("bad")) {{ b.classList.replace("bad", "good"); s.wrong = s.wrong.filter(x => x !== i); s.right.push(i); }}
      else if (b.classList.contains("good")) {{ b.classList.remove("good"); s.right = s.right.filter(x => x !== i); }}
      else {{ b.classList.add("bad"); s.wrong.push(i); }}
      tally();
    }});
  }});
}});
function zoom() {{ document.querySelectorAll(".pic svg").forEach(s => s.style.width = (s.dataset.w * document.getElementById("zoom").value) + "px"); }}
document.getElementById("zoom").addEventListener("input", zoom); zoom();
document.getElementById("labels").addEventListener("change", e => document.body.classList.toggle("labels-off", !e.target.checked));
document.getElementById("save").addEventListener("click", () => {{
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify({{score: {json.dumps(name_)}, reading: {json.dumps(reading.hexdigest()[:10])}, pages: state}}, null, 1)], {{type: "application/json"}}));
  a.download = {json.dumps(name_)} + "-rhythm.json"; a.click();
}});
tally();
</script></body></html>"""
    path = out / "rhythm.html"
    path.write_text(page, encoding="utf-8")
    return path
