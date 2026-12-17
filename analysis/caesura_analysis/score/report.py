"""A report of how the app reads a score: for each page, the picture with its map drawn over it (systems,
staves, barlines, noteheads, and every text coloured by its role), and the same as a list. One HTML file with
its pictures, in data/analysis/<score>/ (not in git: it shows the user's scores)."""

from __future__ import annotations

import copy
import html
import json
from collections import Counter
from pathlib import Path

from caesura_analysis import REPO_ROOT
from caesura_analysis.score import changes, doublebars, pages, pitches, proofread
from caesura_analysis.score.changes import Change
from caesura_analysis.score.instruments import NAMES_ES
from caesura_analysis.score.layout import PageMap, StaffMap
from caesura_analysis.score.proofread import Mark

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


RULES = {
    "key_left_out": "Esta edición solo imprime la armadura en algunos sistemas; en los demás sigue valiendo.",
    "key_holds": "Una armadura vale hasta que se imprime otra.",
    "key_of_system": "Los instrumentos que suenan como se escriben comparten armadura.",
    "key_of_transposing": "Un instrumento transpositor lleva la armadura de las cuerdas, movida según su afinación.",
    "clef_missing": "Si no se vio la clave, es la habitual de ese instrumento o cantante.",
    "clef_of_instrument": "Hay instrumentos que nunca cambian de clave: o la clave o el instrumento se leyó mal.",
    "note_too_long": "Una redonda no cabe en un compás tan corto: seguramente falta un cambio de compás.",
}
CLEFS = {"G": "clave de sol", "F": "clave de fa", "C": "clave de do en 3.ª", "C4": "clave de do en 4.ª", "C1": "clave de do en 1.ª",
         None: "sin clave"}
CUTS = {
    "act": "Empieza un acto", "number": "Número impreso", "double_meter": "Doble barra con cambio de compás",
    "double": "Doble barra", "heading": "Título impreso", "scene": "Escena nueva", "to_secco": "Empieza un recitativo secco",
    "from_secco": "Termina un recitativo secco", "tempo": "Tempo nuevo", "key": "Armadura nueva", "contents": "Está en el índice",
}


def _key(k: int | None) -> str:
    return "sin alteraciones" if not k else f"{abs(k)} {'sostenido' if k > 0 else 'bemol'}{'' if abs(k) == 1 else 's' if k > 0 else 'es'}"


def _said(m: Mark) -> str:
    """What a rule did, in words: 'se leyó sin alteraciones → 2 sostenidos'."""
    if m.rule == "note_too_long":
        return f"redondas en un compás de {m.was}"
    words = (lambda x: CLEFS.get(x, x)) if m.rule.startswith("clef") else _key
    return f"se leyó {words(m.was)} → {'' if m.done else '¿'}{words(m.now)}{'' if m.done else '?'}"


def _plays(s: StaffMap) -> str:
    """What the app understands of a staff: 'trompa in Mib (clave de sol, 3 bemoles)'."""
    name = NAMES_ES.get(s.instrument or "unknown", s.instrument or "?")
    key = f", {abs(s.key)} {'sostenido' if s.key > 0 else 'bemol'}{'s' if s.key > 1 else 'es' if s.key < -1 else ''}" if s.key else ""
    clef = {"G": "clave de sol", "F": "clave de fa", "C": "clave de do (contralto)", "C4": "clave de do (tenor)",
            "C1": "clave de do (soprano)"}.get(s.clef or "", "clave ?")
    return name + (f" {s.players}" if s.players else "") + (f" in {s.tuned_in}" if s.tuned_in else "") + f" ({clef}{key}{', ' + s.time if s.time else ''})"


def _svg(pm: PageMap, scale: float, marks: list[Mark] = (), cuts: list[dict] = ()) -> str:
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
    by_staff: dict[int, list[Mark]] = {}
    for m in marks:
        if m.staff is not None:
            by_staff.setdefault(m.staff, []).append(m)
    for k, own in by_staff.items():
        s = pm.staves[k]
        done = any(m.done for m in own)
        tip = "\n".join(f"{'CORREGIDO' if m.done else 'DUDA'}: {_said(m)}\n{RULES[m.rule]}" for m in own)
        parts.append(f'<rect x="{r(s.left - 6)}" y="{r(s.top - 10)}" width="{r(max(60, s.header_end - s.left) + 12)}" height="{r(s.bottom - s.top + 20)}" '
                     f'rx="3" class="{"fixed" if done else "doubt"}"><title>{html.escape(tip)}</title></rect>')
    for c in cuts:
        parts.append(f'<g class="cut"><line x1="{r(c["x"])}" y1="{r(c["top"] - 70)}" x2="{r(c["x"])}" y2="{r(c["bottom"] + 8)}"/>'
                     f'<text x="{r(c["x"] - 10)}" y="{r(c["top"] - 40)}" text-anchor="end">{f"{round(c['share'] * 100)} %" if c["share"] else ""}</text><title>{html.escape(c["tip"])}</title></g>')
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


def _rules(marks: list[Mark], changed: int, notes: int) -> str:
    """What the rules did in the whole score."""
    count = Counter(m.rule for m in marks)
    given = proofread.weights()
    rows = "".join(
        f'<tr><td>{html.escape(RULES[r])}</td><td class="n">{"sin medir" if given[r] is None else f"{round(given[r] * 100)} %"}</td>'
        f'<td class="n">{n}</td><td>{"corrige" if any(m.done for m in marks if m.rule == r) else "solo avisa"}</td></tr>' for r, n in count.most_common())
    if not rows:
        return "<p>Ninguna regla tuvo nada que corregir.</p>"
    share = f" ({100 * changed / notes:.0f} %)" if notes else ""
    return (f"<p><b>{changed}</b> de {notes} notas cambian de sonido{share} gracias a las correcciones.</p>"
            f'<table class="rules"><tr><th>regla</th><th>acierta</th><th>veces aquí</th><th>qué hace</th></tr>{rows}</table>'
            '<p class="summary">«Acierta»: cuántas veces la grabación se parece más a lo corregido que a lo leído, medido en tres óperas. '
            "Si no llega al 50 %, la regla no corrige.</p>")


def _line_of_keys(read: list[tuple[int, int]], now: list[tuple[int, int]]) -> str:
    """The key of the strings in each system, as read and as corrected: (page from 1, sharps, or flats if negative)."""
    if not read:
        return ""
    wide, high, left = 980, 190, 46
    pages_ = [p for p, _ in read]
    first, span = min(pages_), max(1, max(pages_) - min(pages_))
    low, top = min(-3, *(k for _, k in read + now)), max(3, *(k for _, k in read + now))
    at = lambda i: left + (wide - left - 10) * i / max(1, len(read) - 1)  # noqa: E731
    y = lambda k: 12 + (high - 40) * (top - k) / (top - low)  # noqa: E731
    parts = [f'<line x1="{left}" y1="{y(k):.1f}" x2="{wide - 10}" y2="{y(k):.1f}" class="{"zero" if not k else "grid"}"/>'
             f'<text x="{left - 8}" y="{y(k) + 4:.1f}" class="axis" text-anchor="end">{"0" if not k else f"{abs(k)} {"♯" if k > 0 else "♭"}"}</text>'
             for k in range(low, top + 1) if k % 2 == 0]
    last = None
    for i, (p, _) in enumerate(read):
        step = max(1, span // 10)
        if p != last and (p - first) % step == 0:
            parts.append(f'<text x="{at(i):.1f}" y="{high - 8}" class="axis" text-anchor="middle">{p}</text>')
        last = p
    path = f"M{at(0):.1f} {y(now[0][1]):.1f}" + "".join(f"H{at(i):.1f}V{y(k):.1f}" for i, (_, k) in enumerate(now) if i)
    parts.append(f'<path d="{path}" class="now"/>')
    parts += [f'<circle cx="{at(i):.1f}" cy="{y(k):.1f}" r="2" class="{"same" if k == now[i][1] else "read"}"/>' for i, (_, k) in enumerate(read)]
    half = (wide - left) / max(1, len(read)) / 2
    parts += [f'<rect x="{at(i) - half:.1f}" y="0" width="{2 * half:.1f}" height="{high - 24}" class="over"><title>página {p}\n'
              f'leído: {_key(k)}\ncorregido: {_key(now[i][1])}</title></rect>' for i, (p, k) in enumerate(read)]
    wrong = sum(k != n for (_, k), (_, n) in zip(read, now))
    return (f'<h2>Armadura de cada sistema, a lo largo de la obra</h2><p class="summary">Arriba sostenidos, abajo bemoles; abajo, la página. '
            f'{wrong} de {len(read)} sistemas cambian.</p><p class="keys"><span class="k now"></span> corregida '
            f'<span class="k dot same"></span> leída, igual <span class="k dot read"></span> leída, distinta</p>'
            f'<div class="wide"><svg class="line" width="{wide}" height="{high}" viewBox="0 0 {wide} {high}">{"".join(parts)}</svg></div>')


def _system_keys(maps: list[PageMap]) -> list[tuple[int, int]]:
    from statistics import median

    return [(m.page + 1, int(median(m.staves[i].key for i in y.staves))) for m in maps for y in m.systems if y.staves]


def _compared(before: list[PageMap], after: list[PageMap]) -> tuple[int, int]:
    """(notes that sound otherwise, notes), over the whole score. A staff without a clef had no sound at all."""
    changed = notes = 0
    for a, b in zip(before, after):
        for was, now in zip(pitches.bars(a), pitches.bars(b)):
            notes += len(now.notes)
            changed += sum((Counter(now.notes) - Counter(was.notes)).values())
    return changed, notes


def _cuts(maps: list[PageMap], doubles: dict, found: dict, given: dict[str, float]) -> dict[int, list[dict]]:
    """The places where the score alone says that a section may begin, by page, and the rules that say so. `given`: how often
    each rule is right, as the app learnt it."""
    from caesura_analysis.tasks.score_cuts import events

    score = events.read(maps, doubles)
    score.meters = events.new_meters(maps, score.bars, doubles, found)
    out: dict[int, list[dict]] = {}
    groups: list[list] = []
    for e in (e for e in score.events if e.kind != "voice"):
        if groups and e.bar - groups[-1][0].bar <= 1:
            groups[-1].append(e)
        else:
            groups.append([e])
    for g in groups:
        rules = {{"forces": f"{'to' if e.text == 'secco' else 'from'}_secco"}.get(e.kind, e.kind) for e in g}
        bar = score.bars[next((e.bar for e in g if e.kind == "double"), g[0].bar)]
        if rules & {"double"} and any(e.bar in score.meters for e in g):
            rules = rules - {"double"} | {"double_meter"}
        rules = sorted(rules, key=lambda r: -given.get(r, 0.0))
        texts = {e.kind: e.text for e in g if e.text and e.kind not in ("forces", "key")}
        words = [f"{CUTS[r]}{f' «{texts[r]}»' if r in texts else ''}" + (f": es corte el {round(given[r] * 100)} % de las veces" if r in given else "")
                 for r in rules]
        height = score.sheets[bar.page][2][bar.system]
        out.setdefault(bar.page, []).append({"x": bar.x0, "top": height[0], "bottom": height[1], "system": bar.system, "words": words,
                                             "share": max((given.get(r, 0.0) for r in rules), default=0.0), "tip": "\n".join(words)})
    return out


def _learnt() -> dict[str, float]:
    """How often each rule of the cuts is right, if the app has learnt it."""
    from caesura_analysis.tasks.score_cuts import auto, chooser

    try:
        rules = chooser.Chooser.load(auto.model_path()).rules
    except (OSError, ValueError, AttributeError):
        return {}
    return dict(rules.share) if rules else {}


def write(pdf: str, maps: list[PageMap], name: str, dpi: int = 90, whole: list[PageMap] | None = None) -> Path:
    """The report of some pages. `whole`: the maps of all of them, when they are known: the rules then see what came before."""
    everything = sorted(whole or maps, key=lambda m: m.page)
    doubles = doublebars.find(pdf, everything)
    found = changes.find(pdf, everything, doubles)
    before = copy.deepcopy(everything)
    marks = proofread.proofread(everything, doubles, found)
    if whole is not None and whole is not maps:
        proofread.copy_into(everything, maps)
    changed, notes = _compared(before, everything)
    cuts = _cuts(everything, doubles, found, _learnt())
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
        own = [m for m in marks if m.page == pm.page]
        groups = Counter((m.rule, m.system, _said(m)) for m in own)
        told = "".join(f'<li>{"⚠ " if r == "note_too_long" or proofread.weights()[r] < 0.5 else "✓ "}sistema {y + 1}: {html.escape(what)}'
                       f'{f" en {n} pentagramas" if n > 1 else ""}. <small>{html.escape(RULES[r])}</small></li>' for (r, y, what), n in groups.items())
        places = "".join(f'<li>✂ sistema {c["system"] + 1}: {html.escape("; ".join(c["words"]))}</li>' for c in cuts.get(pm.page, []))
        sections.append(f"""
<section id="p{pm.page + 1}">
  <h2>Página {pm.page + 1}{f" (impresa {pm.number})" if pm.number else ""}</h2>
  <p class="summary">{systems or "sin pentagramas"}</p>
  {f'<p class="summary">Cambios de armadura o compás: {_changes(found[pm.page])}</p>' if found[pm.page] else ""}
  {f'<ul class="told">{told}{places}</ul>' if told or places else ""}
  <details><summary>Qué toca o canta cada pentagrama</summary><ol>{staves}</ol></details>
  <div class="page">
    <div class="pic" style="width:{w:.0f}px;height:{h:.0f}px">
      <img src="pages/{pm.page + 1:04d}.png" width="{w:.0f}" height="{h:.0f}">
      <svg width="{w:.0f}" height="{h:.0f}">{_svg(pm, scale, own, cuts.get(pm.page, []))}</svg>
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
table.rules {{ margin: 4px 0; }} td.n {{ text-align: right; font-variant-numeric: tabular-nums; }}
.told {{ margin: 0 0 8px; padding-left: 4px; list-style: none; }} .told small {{ color: #666; }}
.fixed {{ fill: #2a78d626; stroke: #2a78d6; stroke-width: 1.6; }} .doubt {{ fill: none; stroke: #b7791f; stroke-width: 1.6; stroke-dasharray: 3 2; }}
.cut line {{ stroke: #111; stroke-width: 2; }} .cut text {{ font: 700 10px system-ui; fill: #111; paint-order: stroke; stroke: #fff; stroke-width: 3px; }}
.wide {{ overflow-x: auto; }} .line .grid {{ stroke: #eee; }} .line .zero {{ stroke: #bbb; }} .line .axis {{ font: 11px system-ui; fill: #666; }}
.line .now {{ fill: none; stroke: #2a78d6; stroke-width: 2; }} .same {{ fill: #9a9a94; }} .read {{ fill: #c0392b; }} .over {{ fill: transparent; }}
.over:hover {{ fill: #0001; }} .keys .k {{ display: inline-block; vertical-align: middle; margin-left: 10px; }}
.keys .k.now {{ width: 18px; height: 2px; background: #2a78d6; }} .keys .dot {{ width: 7px; height: 7px; border-radius: 50%; }}
.keys .dot.same {{ background: #9a9a94; }} .keys .dot.read {{ background: #c0392b; }}
.views label {{ margin-right: 14px; }}
body:has(#v-notes:not(:checked)) .head, body:has(#v-notes:not(:checked)) .symbol, body:has(#v-texts:not(:checked)) .text,
body:has(#v-rules:not(:checked)) :is(.fixed, .doubt), body:has(#v-cuts:not(:checked)) .cut {{ display: none; }}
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
<h2>Lo que corrigen las reglas en toda la partitura</h2>
{_rules(marks, changed, notes)}
{_line_of_keys(_system_keys(before), _system_keys(everything))}
<h2>Páginas</h2>
<p class="views">Ver: <label><input type="checkbox" id="v-rules" checked> correcciones (azul: corregido; ocre punteado: duda)</label>
<label><input type="checkbox" id="v-cuts" checked> posibles cortes (línea negra, con su mejor regla)</label>
<label><input type="checkbox" id="v-notes" checked> notas y símbolos</label><label><input type="checkbox" id="v-texts" checked> textos</label></p>
<nav>Páginas: {nav}</nav>
{''.join(sections)}
</body></html>""", encoding="utf-8")
    (out / "map.json").write_text(json.dumps([pm.to_json() for pm in maps], ensure_ascii=False), encoding="utf-8")
    return out / "report.html"
