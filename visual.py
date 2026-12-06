"""
visual.py — Vista HTML del árbol semántico (se abre en el navegador).

Muestra: veredicto, tabla de átomos, reglas con su fórmula, el árbol
(ramas abiertas en verde, cerradas en rojo con ✕, fórmulas aplicadas con ✓)
y la lista de ramas abiertas como asignaciones.
"""

from __future__ import annotations
import html
import sys
from typing import List, Optional

from arbol_semantico import Tableau, NodoT

MAX_NODOS_HTML = 1500

CSS = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--muted:#6b6b66;--line:#d9d8d2;
--ok:#1f7a3f;--ok-bg:#e5f4ea;--bad:#b3261e;--bad-bg:#fbe7e5;--acc:#2f5bd3;--mono:ui-monospace,Consolas,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1d;--ink:#ecebe6;--muted:#9c9b94;
--line:#3a3936;--ok:#6fd395;--ok-bg:#16301f;--bad:#ff8a80;--bad-bg:#3a1a18;--acc:#8fb0ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1100px;margin:0 auto;padding:20px 16px 60px}
h1{font-size:1.5rem;margin:.2em 0}h2{font-size:1.05rem;margin:28px 0 10px;
text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.veredicto{border-radius:10px;padding:14px 16px;font-weight:600;margin-top:12px}
.veredicto.ok{background:var(--ok-bg);color:var(--ok)}.veredicto.bad{background:var(--bad-bg);color:var(--bad)}
.veredicto.neutro{background:var(--card);border:1px solid var(--line)}
table{border-collapse:collapse;width:100%}td,th{padding:6px 8px;border-bottom:1px solid var(--line);
text-align:left;vertical-align:top}th{color:var(--muted);font-weight:600;font-size:.85rem}
.f{font-family:var(--mono);white-space:nowrap}.muted{color:var(--muted)}
.scroll{overflow-x:auto}
/* árbol */
.tree,.tree ul{list-style:none;margin:0;padding:0}
.tree ul{margin-left:22px;padding-left:16px;border-left:2px solid var(--line)}
.tree li{position:relative;margin:10px 0}
.tree ul>li::before{content:"";position:absolute;left:-16px;top:18px;width:14px;border-top:2px solid var(--line)}
.nodo{display:inline-block;background:var(--card);border:1px solid var(--line);border-radius:8px;
padding:6px 10px;min-width:160px}
.nodo.cerrado{border-color:var(--bad);background:var(--bad-bg)}
.nodo.abierto{border-color:var(--ok);background:var(--ok-bg)}
.e{font-family:var(--mono);white-space:nowrap;font-size:.92rem}
.e .n{color:var(--muted)}.e .o{color:var(--muted);font-size:.8rem;margin-left:8px}
.e .ap{color:var(--ok);font-weight:700;margin-left:6px}
.e.raiz .o{color:var(--acc);font-weight:600;margin:0 6px 0 0}
.estado{margin-top:4px;font-weight:700;font-size:.9rem}
.cerrado .estado{color:var(--bad)}.abierto .estado{color:var(--ok)}
.leyenda span{display:inline-block;margin-right:14px}
h3{font-size:1rem;margin:18px 0 6px;color:var(--ok)}
td.v{color:var(--ok)}td.fa{color:var(--bad)}
"""


def _esc(s: str) -> str:
    return html.escape(s, quote=True)


def _entrada_html(e, nombrar) -> str:
    from logica import a_texto
    f = _esc(a_texto(e.formula, nombrar))
    marca = '<span class="ap">✓</span>' if e.aplicada else ('<span class="ap">⊨</span>' if e.satisfecha else "")
    if e.origen.startswith(("R", "H", "C", "¬C", "U")):
        return f'<div class="e raiz"><span class="n">[{e.num}]</span> <span class="o">{_esc(e.origen)}:</span>{f}{marca}</div>'
    return f'<div class="e"><span class="n">[{e.num}]</span> {f}{marca}<span class="o">{_esc(e.origen)}</span></div>'


def _arbol_html(arbol: Tableau, nodo: NodoT, salida: List[str], cuenta: List[int]):
    if cuenta[0] >= MAX_NODOS_HTML:
        salida.append('<li><div class="nodo"><span class="muted">… recortado</span></div></li>')
        return
    partes = [_entrada_html(e, arbol.nombrar) for e in nodo.entradas]
    while len(nodo.hijos) == 1:                       # cadena α: misma caja
        nodo = nodo.hijos[0]
        cuenta[0] += 1
        partes += [_entrada_html(e, arbol.nombrar) for e in nodo.entradas]
    cuenta[0] += 1
    clase = nodo.estado if nodo.estado in ("cerrado", "abierto") else ""
    est = arbol.texto_estado(nodo)
    est_html = f'<div class="estado">{_esc(est)}</div>' if est else ""
    salida.append(f'<li><div class="nodo {clase}">{"".join(partes)}{est_html}</div>')
    if nodo.hijos:
        salida.append("<ul>")
        for h in nodo.hijos:
            _arbol_html(arbol, h, salida, cuenta)
        salida.append("</ul>")
    salida.append("</li>")


def generar_html(motor, arbol: Optional[Tableau], titulo: str = "Árbol semántico",
                 detalle: str = "") -> str:
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 20_000))
    arbol = arbol or motor.arbol
    c = arbol.consistente() if arbol else None
    if c is True:
        clase, ver = "ok", f"Base CONSISTENTE — {len(arbol.abiertas)} rama(s) abierta(s)"
    elif c is False:
        clase, ver = "bad", "Base INCONSISTENTE — todas las ramas se cerraron"
    else:
        clase, ver = "neutro", "Sin veredicto (árbol vacío o truncado)"
    if detalle:
        ver += f"<br><span style='font-weight:400'>{_esc(detalle)}</span>"

    filas_at = "".join(
        f'<tr><td class="f"><b>{_esc(l)}</b></td><td>{_esc(motor.bc.atomos[n].descripcion)}</td></tr>'
        for n, l in motor._letra_de.items() if n in motor.bc.atomos)

    filas_r = "".join(
        f'<tr><td class="f"><b>R{r.id}</b></td><td class="f">{_esc(motor.formula_texto(r.formula))}</td>'
        f'<td>{_esc(r.texto)}</td></tr>' for r in motor.bc.reglas)
    for k, (n, v) in enumerate(motor.bc.hechos.items(), start=1):
        l = motor.nombrar(n)
        filas_r += (f'<tr><td class="f"><b>H{k}</b></td><td class="f">{_esc(l if v else "¬" + l)}</td>'
                    f'<td>{"" if v else "no "}{_esc(motor.bc.atomos[n].descripcion)}</td></tr>')

    for et, n, v in getattr(motor, "respuestas_activas", []):
        l = motor.nombrar(n)
        filas_r += (f'<tr><td class="f"><b>{et}</b></td><td class="f">{_esc(l if v else "¬" + l)}</td>'
                    f'<td>{"" if v else "no "}{_esc(motor.bc.atomos[n].descripcion)} '
                    f'<span class="muted">(respuesta tuya)</span></td></tr>')

    arbol_html: List[str] = []
    if arbol and arbol.raiz:
        _arbol_html(arbol, arbol.raiz, arbol_html, [0])

    ramas = ""
    if arbol:
        asign = arbol.asignaciones()
        if asign:
            usados = motor._atomos_usados()
            tablas = []
            for i, a in enumerate(asign[:200], start=1):
                filas = ""
                for n, l in motor._letra_de.items():
                    if n not in usados or n not in motor.bc.atomos:
                        continue
                    desc = motor.bc.atomos[n].descripcion
                    if n not in a:
                        valor, literal, cond, clase_v = "V o F", "—", "cualquier valor", "muted"
                    elif a[n]:
                        valor, literal, cond, clase_v = "V", l, desc, "v"
                    else:
                        valor, literal, cond, clase_v = "F", "¬" + l, "no " + desc, "fa"
                    filas += (f'<tr><td class="f"><b>{_esc(l)}</b></td><td>{_esc(desc)}</td>'
                              f'<td class="{clase_v}"><b>{valor}</b></td>'
                              f'<td class="f">{_esc(literal)}</td><td>{_esc(cond)}</td></tr>')
                tablas.append(
                    f'<h3>Rama {i} (abierta)</h3>'
                    f'<p class="f">{_esc(arbol.asignacion_texto(a))}</p>'
                    f'<table><tr><th>Letra</th><th>Proposición</th><th>Valor</th>'
                    f'<th>Literal</th><th>Condición</th></tr>{filas}</table>')
            ramas = "".join(tablas)
            if len(asign) > 200:
                ramas += f"<p class='muted'>… y {len(asign) - 200} ramas más.</p>"
        elif c is False:
            ramas = "<p><b>Ninguna.</b> Todas las ramas se cerraron: la base de conocimiento es inconsistente.</p>"

    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(titulo)}</title><style>{CSS}</style></head><body><main>
<h1>{_esc(titulo)}</h1>
<div class="veredicto {clase}">{ver}</div>
<h2>Tabla de átomos</h2><div class="card scroll"><table><tr><th>Letra</th><th>Significado</th></tr>{filas_at}</table></div>
<h2>Base de conocimiento</h2><div class="card scroll"><table><tr><th></th><th>Fórmula</th><th>Texto</th></tr>{filas_r}</table></div>
<h2>Árbol semántico</h2>
<div class="card leyenda muted"><span>✓ fórmula aplicada</span><span>⊨ ya se cumplía</span>
<span style="color:var(--bad)">✕ rama cerrada</span><span style="color:var(--ok)">○ rama abierta</span></div>
<div class="card scroll" style="margin-top:10px"><ul class="tree">{"".join(arbol_html)}</ul></div>
<p class="muted">{_esc(arbol.resumen() if arbol else "")}</p>
<h2>Condiciones en las que todas las reglas se cumplen</h2><div class="card scroll">{ramas}</div>
</main></body></html>"""


def guardar_html(motor, arbol, ruta: str, titulo: str = "Árbol semántico", detalle: str = ""):
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(generar_html(motor, arbol, titulo, detalle))