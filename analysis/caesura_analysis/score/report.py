"""A report of how the app reads a score: for each page, the picture with its map drawn over it (systems,
staves, barlines, noteheads, and every text coloured by its role), and the same as a list. One HTML file with
its pictures, in data/analysis/<score>/ (not in git: it shows the user's scores)."""

from __future__ import annotations

import html
import json
from pathlib import Path

from caesura_analysis import REPO_ROOT
from caesura_analysis.score import changes, doublebars, pages
from caesura_analysis.score.changes import Change
from caesura_analysis.score.instruments import NAMES_ES
from caesura_analysis.score.layout import PageMap, StaffMap

ROLE_COLOURS = {
    "page_number": "#7f8c8d", "heading": "#c0392b", "tempo": "#d35400", "direction": "#8e44ad",
    "expression": "#16a085", "label_voice": "#2980b9", "label_instrument": "#95a5a6", "lyric": "#27ae60",
    "translation": "#b7950b", "other": "#bdc3c7",
}
ROLE_NAMES = {
    "page_number": "número de página", "heading": "encabezado", "tempo": "tempo", "direction": "acotación",
    "expression": "expresión / dinámica", "label_voice": "etiqueta de voz", "label_instrument": "etiqueta de instrumento",
    "lyric": "letra (original)", "translation": "traducción", "other": "otro",
}

HEAD_COLOURS = {"filled": "#e74c3c", "half": "#d63bd6", "whole": "#f39c12"}
HEAD_NAMES = {"filled": "negra o más breve", "half": "blanca", "whole": "redonda"}
SYMBOL_NAMES = {
    "flat": "bemol", "natural": "becuadro", "sharp": "sostenido", "double_sharp": "doble sostenido",
    "rest_bar": "silencio de redonda o blanca", "rest_quarter": "silencio de negra",
    "rest_eighth": "silencio de corchea", "rest_16th": "silencio de semicorchea", "rest_32nd": "silencio de fusa",
    "dynamic": "dinámica", "time": "compás", "fermata": "calderón", "accent": "acento", "trill": "trino",
    "clef_g": "clave de sol", "clef_f": "clave de fa", "clef_c": "clave de do", "flag": "corchete",
    "tremolo_1": "trémolo (1 trazo)", "tremolo_2": "trémolo (2 trazos)", "tremolo_3": "trémolo (3 trazos)",
    "tremolo_4": "trémolo (4 trazos)",
}


def _plays(s: StaffMap) -> str:
    """What the app understands of a staff: 'trompa in Mib (clave de sol, 3 bemoles)'."""
    name = NAMES_ES.get(s.instrument or "unknown", s.instrument or "?")
    key = f", {abs(s.key)} {'sostenido' if s.key > 0 else 'bemol'}{'s' if s.key > 1 else 'es' if s.key < -1 else ''}" if s.key else ""
    clef = {"G": "clave de sol", "F": "clave de fa", "C": "clave de do (contralto)", "C4": "clave de do (tenor)",
            "C1": "clave de do (soprano)"}.get(s.clef or "", "clave ?")
    return name + (f" {s.players}" if s.players else "") + (f" in {s.tuned_in}" if s.tuned_in else "") + f" ({clef}{key}{', ' + s.time if s.time else ''})"


def _svg(pm: PageMap, scale: float) -> str:
    def r(v: float) -> str:
        return f"{v * scale:.1f}"

    parts = []
    for sy in pm.systems:
        parts.append(f'<rect x="{r(sy.left - 8)}" y="{r(sy.top - 8)}" width="{r(sy.right - sy.left + 16)}" '
                     f'height="{r(sy.bottom - sy.top + 16)}" class="system"><title>sistema {sy.index + 1}: '
                     f'{len(sy.staves)} pentagramas</title></rect>')
    for s in pm.staves:
        cls = "staff voice" if s.voice else "staff"
        parts.append(f'<rect x="{r(s.left)}" y="{r(s.top)}" width="{r(s.right - s.left)}" height="{r(s.bottom - s.top)}" '
                     f'class="{cls}"><title>pentagrama {s.index + 1}: {html.escape(_plays(s))}\netiqueta: '
                     f'{html.escape(s.label or "sin etiqueta")} (parecido {int(s.instrument_conf * 100)} %)\n'
                     f'{len(s.barlines)} barras, {len(s.noteheads)} cabezas de nota</title></rect>')
        parts.append(f'<text x="{r(s.right + 8)}" y="{r((s.top + s.bottom) / 2 + 6)}" class="plays">{html.escape(_plays(s).split(" (")[0])}</text>')
        for x in s.barlines:
            parts.append(f'<line x1="{r(x)}" y1="{r(s.top)}" x2="{r(x)}" y2="{r(s.bottom)}" class="bar"/>')
        if s.header_end:
            parts.append(f'<rect x="{r(s.left)}" y="{r(s.top - s.spacing)}" width="{r(s.header_end - s.left)}" '
                         f'height="{r(s.bottom - s.top + 2 * s.spacing)}" class="header"><title>'
                         f'{html.escape(_plays(s))}</title></rect>')
        for q in s.symbols:
            l, t, rt, b = q.box
            parts.append(f'<rect x="{r(l)}" y="{r(t)}" width="{r(rt - l)}" height="{r(b - t)}" class="symbol{" tremolo" if q.kind.startswith("tremolo") else ""}"><title>'
                         f'{SYMBOL_NAMES.get(q.kind, q.kind)} ({int(q.score * 100)} %)</title></rect>')
        for n in s.noteheads:
            parts.append(f'<circle cx="{r(n.x)}" cy="{r(n.y)}" r="{max(1.5, s.spacing * scale * 0.45):.1f}" class="head" '
                         f'style="fill:{HEAD_COLOURS[n.kind]}"><title>{HEAD_NAMES[n.kind]}</title></circle>')
    for i, t in enumerate(pm.texts):
        colour = ROLE_COLOURS.get(t.role, "#bdc3c7")
        l, tp, rt, b = t.box
        tip = f"{ROLE_NAMES.get(t.role, t.role)} · zona {t.zone}" + (f" · idioma {t.language}" if t.language else "") \
            + (f" · {int(t.notes_under * 100)} % bajo notas" if t.notes_under is not None else "") + f"\n{t.text}"
        parts.append(f'<rect x="{r(l)}" y="{r(tp)}" width="{r(rt - l)}" height="{r(b - tp)}" style="stroke:{colour};'
                     f'fill:{colour}22" class="text"><title>{html.escape(tip)}</title></rect>')
    return "\n".join(parts)


def _changes(found: list[Change]) -> str:
    """The new keys and times of a page, in words."""
    out = []
    for c in found:
        key = None if c.key is None else "sin alteraciones" if not c.key else f"{abs(c.key)} {'sostenidos' if c.key > 0 else 'bemoles'}"
        out.append(f"sistema {c.system + 1}: {' y '.join(x for x in (key, c.time) if x)}{' (de cortesía)' if c.courtesy else ''}")
    return " · ".join(out)


def write(pdf: str, maps: list[PageMap], name: str, dpi: int = 90) -> Path:
    found = changes.find(pdf, maps, doublebars.find(pdf, maps))
    out = REPO_ROOT / "data" / "analysis" / name
    (out / "pages").mkdir(parents=True, exist_ok=True)
    for pm in maps:
        pages.picture(pdf, pm.page, dpi).save(out / "pages" / f"{pm.page + 1:04d}.png")
    legend = "".join(f'<span class="chip" style="border-color:{c};background:{c}22">{ROLE_NAMES[k]}</span>'
                     for k, c in ROLE_COLOURS.items())
    sections = []
    for pm in maps:
        scale = dpi / pm.dpi
        w, h = pm.width * scale, pm.height * scale
        rows = []
        for t in sorted(pm.texts, key=lambda t: (t.box[1], t.box[0])):
            where = t.zone + (f" · sistema {t.system + 1}" if t.system is not None else "") + \
                (f" · pentagrama {t.staff + 1}" if t.staff is not None else "")
            extra = (f" · {t.language}" if t.language else "") + (f" · {int(t.notes_under * 100)} % bajo notas"
                                                                  if t.notes_under is not None else "")
            rows.append(f'<tr><td><span class="dot" style="background:{ROLE_COLOURS.get(t.role)}"></span>'
                        f'{ROLE_NAMES.get(t.role, t.role)}</td><td>{where}{extra}</td><td>{html.escape(t.text)}</td></tr>')
        staves = "".join(f'<li>{html.escape(_plays(s))} <small>«{html.escape(s.label or "sin etiqueta")}»'
                         f'{" ⎬ con el anterior" if s.braced else ""}</small></li>' for s in pm.staves)
        systems = " · ".join(f"sistema {sy.index + 1}: {len(sy.staves)} pentagramas, ~{sy.measures} compases"
                             for sy in pm.systems)
        sections.append(f"""
<section id="p{pm.page + 1}">
  <h2>Página {pm.page + 1}{f" (impresa {pm.number})" if pm.number else ""}</h2>
  <p class="summary">{systems or "sin pentagramas"}</p>
  {f'<p class="summary">Cambios de armadura o compás: {_changes(found[pm.page])}</p>' if found[pm.page] else ""}
  <details><summary>Qué toca o canta cada pentagrama</summary><ol>{staves}</ol></details>
  <div class="page">
    <div class="pic" style="width:{w:.0f}px;height:{h:.0f}px">
      <img src="pages/{pm.page + 1:04d}.png" width="{w:.0f}" height="{h:.0f}">
      <svg width="{w:.0f}" height="{h:.0f}">{_svg(pm, scale)}</svg>
    </div>
    <table><tr><th>papel</th><th>dónde</th><th>texto</th></tr>{''.join(rows)}</table>
  </div>
</section>""")
    nav = " ".join(f'<a href="#p{pm.page + 1}">{pm.page + 1}</a>' for pm in maps)
    (out / "report.html").write_text(f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>Cómo lee la app: {html.escape(name)}</title>
<style>
body {{ font: 13px/1.4 system-ui, sans-serif; margin: 16px; color: #222; }}
h1 {{ font-size: 18px; }} h2 {{ font-size: 15px; margin: 24px 0 4px; }}
.summary {{ color: #555; margin: 0 0 8px; }}
.legend .chip {{ display: inline-block; border: 1.5px solid; border-radius: 9px; padding: 1px 8px; margin: 2px; }}
nav a {{ margin-right: 6px; }}
.page {{ display: flex; gap: 16px; align-items: flex-start; }}
.pic {{ position: relative; flex: none; border: 1px solid #ddd; }}
.pic img, .pic svg {{ position: absolute; left: 0; top: 0; }}
.system {{ fill: none; stroke: #2c3e50; stroke-width: 1; stroke-dasharray: 4 3; }}
.staff {{ fill: #3498db10; stroke: #3498db; stroke-width: .6; }}
.staff.voice {{ fill: #27ae6018; stroke: #27ae60; stroke-width: 1.2; }}
.bar {{ stroke: #e67e22; stroke-width: 1; }}
.head {{ opacity: .6; }}
.symbol {{ fill: #2471a310; stroke: #2471a3; stroke-width: .7; }}
.symbol.tremolo {{ fill: #6c348340; stroke: #6c3483; stroke-width: 1.3; }}
.header {{ fill: #f4d03f30; stroke: #b7950b; stroke-width: .7; }}
.plays {{ font: 600 7px system-ui; fill: #1a5276; }}
details {{ margin: 0 0 8px; }}
.text {{ stroke-width: 1.2; }}
table {{ border-collapse: collapse; font-size: 12px; }}
td, th {{ border-bottom: 1px solid #eee; padding: 2px 6px; text-align: left; vertical-align: top; }}
.dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 5px; }}
</style></head><body>
<h1>Cómo lee la app la partitura: {html.escape(name)}</h1>
<p>Recuadro punteado: sistema · azul: pentagrama · verde: pentagrama de voz · naranja: barra de compás ·
notas: rojo = negra o más breve, magenta = blanca, ámbar = redonda · amarillo: columna de clave, armadura y compás · morado: trémolo · recuadro azul fino: otro símbolo (silencio,
alteración, dinámica, calderón) · sobre cada pentagrama, lo que la app cree que toca · color del texto: su papel. Pasa el ratón sobre un recuadro para ver el detalle.</p>
<p class="legend">{legend}</p>
<nav>Páginas: {nav}</nav>
{''.join(sections)}
</body></html>""", encoding="utf-8")
    (out / "map.json").write_text(json.dumps([pm.to_json() for pm in maps], ensure_ascii=False), encoding="utf-8")
    return out / "report.html"
