"""A page that shows how a piece was understood: its tree, where each part is, the reasons that there were at each bar, and the
piece compared with itself. One HTML file, in data/analysis/<score>/form.html (not in git)."""

from __future__ import annotations

import base64
import html
import io
from pathlib import Path

import numpy as np
from PIL import Image

from caesura_analysis.form import evidence
from caesura_analysis.form.analyse import Node
from caesura_analysis.form.reader import Piece
from caesura_analysis.form.similarity import Likeness

KINDS = {
    "opera": "ópera", "work": "obra", "act": "acto", "number": "número", "movement": "movimiento", "section": "sección",
    "sonata form": "forma sonata", "exposition": "exposición", "development": "desarrollo", "recapitulation": "recapitulación",
    "introduction": "introducción", "theme": "tema", "variation": "variación", "variations": "tema y variaciones", "minuet": "minueto",
    "ternary": "forma ternaria", "rondo": "rondó", "part": "parte", "recitativo": "recitativo",
}
REASONS = {
    "act": "empieza un acto", "number": "número impreso", "repeat": "signo de repetición", "tempo": "tempo nuevo",
    "thins": "cambia de golpe la cantidad de notas", "singer": "entra otro cantante", "new_time": "compás nuevo", "new_key": "armadura nueva",
    "double": "doble barra", "from_secco": "termina un recitativo secco", "breath": "todos respiran antes", "cadence": "la armonía acaba de cerrar",
    "novelty": "lo que sigue no se parece a lo anterior", "heading": "título impreso", "fermata": "calderón antes", "back": "vuelve algo ya oído",
    "forces": "tocan otros instrumentos", "to_secco": "empieza un recitativo secco", "printed": "está impreso",
}
PHRASES = {
    "the opening comes back, and a second theme comes back in the main key": "el principio vuelve, y un segundo tema vuelve en la tonalidad principal",
    "the opening comes back": "el principio vuelve",
    "the repeat sign ends the exposition": "el signo de repetición cierra la exposición",
    "a double barline ends the exposition": "una doble barra cierra la exposición",
    "the closing bars of the exposition are over, and the music changes": "terminan los compases de cierre y la música cambia",
    "now in the main key": "ahora en la tonalidad principal", "a trio is announced": "anuncia un trío", "it says so": "lo dice la partitura",
    "the variations are announced": "las variaciones están anunciadas",
    "parts as long as the first one, with its harmony": "partes tan largas como la primera, con su armonía",
    "a new tempo or time comes soon after": "poco después cambia el tempo o el compás",
}
NAMES = {"First theme and bridge": "Primer tema y puente", "Second theme": "Segundo tema", "Theme": "Tema", "B (Trio)": "B (trío)"}
LARGEST = 700  # pixels of the picture of the likeness
WIDE = 1100


def _said(reason: str) -> str:
    name, _, points = reason.partition(" +")
    if name in REASONS:
        return REASONS[name] + (f" (+{points.replace('.', ',')})" if points else "")
    return PHRASES.get(reason, reason.replace("its parts are", "sus partes son").replace("the opening comes back in its key (likeness",
                       "el principio vuelve en su tonalidad (parecido").replace("usual", "lo normal")
                       .replace("it comes back", "vuelve").replace("semitones away at bar", "semitonos más arriba en el compás"))


def _name(node: Node) -> str:
    if node.name.lower() == node.kind:
        return ""
    return NAMES.get(node.name, node.name.replace("Variation ", "Variación "))


def _tree(node: Node, deep: int = 0) -> str:
    if node.kind == "singer":
        return ""
    singers = [c.name for c in node.children if c.kind == "singer"]
    inside = "".join(_tree(c, deep + 1) for c in node.children)
    why = f'<div class="why">{html.escape(" · ".join(map(_said, node.why)))}</div>' if node.why else ""
    head = (f'<b>{html.escape(KINDS.get(node.kind, node.kind))}</b> {html.escape(_name(node))} <small>compases {node.first}–{node.last}'
            f'{" · " + html.escape(", ".join(singers)) if singers else ""}</small>')
    if not inside:
        return f'<li>{head}{why}</li>'
    return f'<li><details {"open" if deep < 3 else ""}><summary>{head}</summary>{why}<ul>{inside}</ul></details></li>'


def _levels(node: Node, level: int = 0, out: list | None = None) -> list[list[Node]]:
    out = [] if out is None else out
    if node.kind == "singer":
        return out
    while len(out) <= level:
        out.append([])
    out[level].append(node)
    for c in node.children:
        _levels(c, level + 1, out)
    return out


def _strip(root: Node, count: int) -> str:
    """Every level of the tree as a line of boxes over the bars."""
    rows = [r for r in _levels(root) if len(r) > 1 or r[0] is root]
    high, parts = 26, []
    for y, row in enumerate(rows):
        for k, n in enumerate(row):
            x, w = WIDE * (n.first - 1) / count, WIDE * (n.last - n.first + 1) / count
            label = _name(n) or KINDS.get(n.kind, n.kind)
            text = label if len(label) * 6 < w else label[:max(0, int(w / 7) - 1)] + "…" if w > 24 else ""
            parts.append(f'<g><rect x="{x + 1:.1f}" y="{y * high + 1}" width="{max(1, w - 2):.1f}" height="{high - 3}" rx="3" class="box{k % 2}"/>'
                         f'<text x="{x + 5:.1f}" y="{y * high + 17}">{html.escape(text)}</text>'
                         f'<title>{html.escape(KINDS.get(n.kind, n.kind))}: {html.escape(_name(n))}\ncompases {n.first}–{n.last}</title></g>')
    return f'<svg width="{WIDE}" height="{len(rows) * high}">{"".join(parts)}</svg>'


def _curve(table: np.ndarray, starts: set[int]) -> str:
    """The points of each bar, the line that makes a division, and the divisions that were made."""
    worth, enough = evidence.worth(table), evidence.weights()[1]
    count, high, top = len(worth), 130, max(float(worth.max()), enough * 1.2)
    y = lambda v: high - 18 - (high - 26) * v / top  # noqa: E731
    parts = [f'<line x1="0" x2="{WIDE}" y1="{y(enough):.1f}" y2="{y(enough):.1f}" class="enough"/>'
             f'<text x="4" y="{y(enough) - 4:.1f}">basta para dividir ({str(enough).replace(".", ",")})</text>']
    wide = max(1.0, WIDE / count * 0.8)
    for k, v in enumerate(worth):
        if v >= 1.5 or k in starts:
            said = "\n".join(_said(f"{n} +{p}") for n, p in evidence.why(table, k))
            parts.append(f'<rect x="{WIDE * k / count:.1f}" y="{y(v):.1f}" width="{wide:.1f}" height="{max(1.0, high - 18 - y(v)):.1f}" '
                         f'class="{"cut" if k in starts else "bar"}"><title>compás {k + 1}: {v:.1f} puntos\n{html.escape(said)}</title></rect>')
    step = max(1, int(np.ceil(count / 12 / 10)) * 10)
    parts += [f'<text x="{WIDE * k / count:.1f}" y="{high - 4}">{k or 1}</text>' for k in range(0, count, step)]
    return f'<svg width="{WIDE}" height="{high}">{"".join(parts)}</svg>'


def _picture(piece: Piece) -> str:
    """The likeness of every bar with every other, darker where they are more alike."""
    like = Likeness(piece.bars)
    count = len(piece.bars)
    size = min(LARGEST, max(count, 350))
    out = np.zeros((size, size), np.float32)
    columns = (np.arange(size) * count / size).astype(int)
    for a in range(0, size, 200):
        out[a:a + 200] = like.block(columns[a:a + 200], columns)
    shade = np.clip((out - 0.35) / 0.6, 0, 1)[..., None]
    colour = (1 - shade) * np.array([252, 252, 251]) + shade * np.array([13, 54, 107])
    held = io.BytesIO()
    Image.fromarray(colour.astype(np.uint8)).save(held, "PNG")
    return base64.b64encode(held.getvalue()).decode()


def write(piece: Piece, root: Node, path: Path) -> Path:
    table = evidence.of(piece)
    leaves: set[int] = set()

    def gather(n: Node) -> None:
        if n.kind != "singer":
            leaves.add(n.first - 1)
            for c in n.children:
                gather(c)
    gather(root)
    rules = "".join(f'<tr><td>{REASONS[r]}</td><td class="n">{str(p).replace(".", ",")}</td><td class="n">{int((table[:, evidence.NAMES.index(r)] >= 0.5).sum())}</td></tr>'
                    for r, p in evidence.weights()[0].items())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>La forma: {html.escape(piece.title)}</title>
<style>
body {{ font: 14px/1.45 system-ui, sans-serif; margin: 20px; color: #222; max-width: 1160px; }}
h1 {{ font-size: 20px; }} h2 {{ font-size: 16px; margin: 28px 0 6px; }} p {{ color: #555; margin: 4px 0 10px; }}
.wide {{ overflow-x: auto; }} svg text {{ font: 11px system-ui; fill: #333; pointer-events: none; }}
.box0 {{ fill: #cde2fb; }} .box1 {{ fill: #e8eef5; }} .bar {{ fill: #b9b8b2; }} .cut {{ fill: #2a78d6; }} .enough {{ stroke: #555; stroke-dasharray: 4 3; }}
ul {{ list-style: none; padding-left: 20px; margin: 2px 0; border-left: 1px solid #e4e4e0; }} .tree > ul {{ padding-left: 0; border: 0; }}
li {{ margin: 3px 0; }} .why {{ color: #666; font-size: 12px; margin-left: 2px; }} summary {{ cursor: pointer; }} small {{ color: #777; }}
table {{ border-collapse: collapse; font-size: 13px; }} td, th {{ border-bottom: 1px solid #eee; padding: 2px 10px 2px 0; text-align: left; }}
td.n {{ text-align: right; font-variant-numeric: tabular-nums; }} .key span {{ display: inline-block; width: 10px; height: 10px; margin: 0 4px 0 12px; }}
</style></head><body>
<h1>Cómo entiende la app la forma de «{html.escape(piece.title)}»</h1>
<p>{len(piece.bars)} compases, leídos de un MusicXML. No se usa ninguna grabación.</p>
<h2>De un vistazo</h2><div class="wide">{_strip(root, len(piece.bars))}</div>
<h2>Razones para dividir, compás a compás</h2>
<p>Cada barra suma los puntos de las razones de ese compás. Pasa el ratón por encima para verlas.
<span class="key"><span class="cut" style="background:#2a78d6"></span>empieza una parte <span style="background:#b9b8b2"></span>no basta, o está muy cerca de otra</span></p>
<div class="wide">{_curve(table, leaves)}</div>
<h2>El árbol</h2><div class="tree"><ul>{_tree(root)}</ul></div>
<h2>La obra comparada consigo misma</h2>
<p>De izquierda a derecha y de arriba abajo, los compases. Más oscuro = más parecidos. Una línea paralela a la diagonal es música que vuelve;
un cuadro oscuro, una parte con ideas propias.</p>
<img src="data:image/png;base64,{_picture(piece)}" width="{LARGEST}" alt="Parecido de cada compás con los demás">
<h2>Las razones y su peso</h2>
<table><tr><th>razón</th><th>puntos</th><th>compases que la tienen</th></tr>{rules}</table>
</body></html>""", encoding="utf-8")
    return path
