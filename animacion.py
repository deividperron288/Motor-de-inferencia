"""
animacion.py — Animación paso a paso del árbol semántico (HTML interactivo).

Reproduce, en el orden real en que el motor lo hizo:
  1. la raíz con todas las reglas y hechos (se suponen verdaderos),
  2. cada aplicación de una regla de expansión (α o β), resaltando la
     fórmula que se aplica y la regla usada,
  3. el cierre de ramas (✕) y las ramas que quedan abiertas (○),
  4. el veredicto final; luego vuelve a empezar (bucle).

Controles: reproducir/pausa, paso anterior/siguiente, velocidad, barra de
progreso, bucle, seguir el paso actual, ajustar a pantalla, zoom y arrastre.
Teclado: espacio = reproducir/pausa · ← → = paso · F = ajustar.
"""

from __future__ import annotations
import json
from typing import Dict, List, Optional

from logica import a_texto
from arbol_semantico import Tableau

MAX_NODOS_ANIMACION = 3000
MAX_PASOS = 4000
MAX_LINEAS_RAIZ = 40          # la raíz muestra estas fórmulas; el resto, en el panel


def _es_raiz(origen: str) -> bool:
    return origen.startswith(("R", "H", "C", "¬C", "U"))


def datos_animacion(motor, arbol: Tableau, titulo: str, detalle: str = "",
                    max_nodos: int = MAX_NODOS_ANIMACION) -> dict:
    nombrar = arbol.nombrar
    alguna_vez_abiertos = {p["nodo"] for p in arbol.pasos if p["t"] == "abrir"}
    nodos, pila = [], [arbol.raiz]
    while pila:
        n = pila.pop()
        if n.id > max_nodos:
            continue
        entradas, ocultas = [], 0
        lista = n.entradas
        if n.padre is None and len(lista) > MAX_LINEAS_RAIZ:
            lista, ocultas = lista[:MAX_LINEAS_RAIZ], len(lista) - MAX_LINEAS_RAIZ
        for e in lista:
            f = a_texto(e.formula, nombrar)
            raiz = _es_raiz(e.origen)
            entradas.append({
                "num": e.num, "f": f, "origen": e.origen, "raiz": raiz,
                "txt": f"[{e.num}] {e.origen}: {f}" if raiz else f"[{e.num}] {f}   ({e.origen})",
            })
        estado = n.estado if n.estado in ("cerrado", "abierto", "sin_expandir") else ""
        estado_txt = arbol.texto_estado(n) if estado else ""
        if not estado and n.id in alguna_vez_abiertos:     # abierta antes de un hecho nuevo
            estado_txt = "○ ABIERTA → " + arbol.asignacion_texto(n.literales)
        corto = ""
        if n.estado == "cerrado":
            corto = f"✕ {nombrar(n.cierre)}, ¬{nombrar(n.cierre)}" if n.cierre else "✕"
        elif estado_txt.startswith("○"):
            corto = "○ abierta"
        elif n.estado == "sin_expandir":
            corto = "…"
        nodos.append({"id": n.id, "padre": n.padre.id if n.padre else None,
                      "entradas": entradas, "ocultas": ocultas,
                      "estado": estado, "estado_txt": estado_txt,
                      "estado_corto": corto})
        pila.extend(reversed(n.hijos))

    pasos, recortado = [], arbol.truncado
    fuente = arbol.pasos
    if len(fuente) > MAX_PASOS:                 # base grande: omitir los pasos «⊨»
        fuente = [p for p in fuente if p["t"] != "satisfecha"]
    if len(fuente) > MAX_PASOS:
        fuente, recortado = fuente[:MAX_PASOS], True
    for p in fuente:
        ids = p.get("nuevos", []) + p.get("nodos", []) + [p.get("nodo", 0), p.get("en", 0)]
        if any(i > max_nodos for i in ids):
            recortado = True
            break
        pasos.append(p)

    # Lo que va en el panel lateral: reglas, hechos y consulta (entradas de la raíz)
    reglas_txt = {f"R{r.id}": r.texto for r in motor.bc.reglas}
    panel = [{"num": e.num, "origen": e.origen, "f": a_texto(e.formula, nombrar),
              "texto": reglas_txt.get(e.origen, "respuesta tuya" if e.origen.startswith("U") else "")} for e in arbol.raiz.entradas]

    c = arbol.consistente()
    veredicto = {True: f"Base CONSISTENTE: {len(arbol.abiertas)} rama(s) abierta(s)",
                 False: "Base INCONSISTENTE: todas las ramas se cerraron",
                 None: "Sin veredicto (árbol truncado)"}[c]
    ramas = [arbol.asignacion_texto(a) for a in arbol.asignaciones()[:30]]

    atomos = [[l, motor.bc.atomos[n].descripcion]
              for n, l in motor._letra_de.items() if n in motor.bc.atomos]

    return {"titulo": titulo, "detalle": detalle, "nodos": nodos, "pasos": pasos,
            "panel": panel, "atomos": atomos, "veredicto": veredicto,
            "consistente": c, "ramas": ramas, "recortado": recortado,
            "resumen": arbol.resumen()}


def generar_animacion(motor, arbol: Tableau, titulo: str = "Árbol semántico",
                      detalle: str = "") -> str:
    datos = datos_animacion(motor, arbol, titulo, detalle)
    js_datos = json.dumps(datos, ensure_ascii=False).replace("</", "<\\/")
    return PLANTILLA.replace("__TITULO__", titulo).replace("__DATOS__", js_datos)


def guardar_animacion(motor, arbol: Tableau, ruta: str, titulo: str = "Árbol semántico",
                      detalle: str = ""):
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(generar_animacion(motor, arbol, titulo, detalle))


# ════════════════════════════════════════════════════════════════
#  PLANTILLA HTML + JS (autocontenida, sin internet)
# ════════════════════════════════════════════════════════════════
PLANTILLA = r"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITULO__</title>
<style>
:root{--bg:#f6f5f1;--card:#fff;--ink:#1d1c19;--muted:#6f6d66;--line:#d8d5cc;
--acc:#2b59c3;--acc-bg:#e6edfb;--hl:#ffe08a;--ok:#1d7a3e;--ok-bg:#e3f3e8;--bad:#b42318;--bad-bg:#fbe6e3;
--mono:ui-monospace,"Cascadia Mono",Consolas,Menlo,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--card:#1e1e1c;--ink:#ecebe5;--muted:#9d9b93;--line:#3b3a36;
--acc:#8eaeff;--acc-bg:#1f2a44;--hl:#6b5a1c;--ok:#74d398;--ok-bg:#15301f;--bad:#ff8f84;--bad-bg:#3b1a17}}
*{box-sizing:border-box}html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;
display:flex;flex-direction:column}
header{padding:10px 16px;border-bottom:1px solid var(--line);display:flex;gap:12px;align-items:center;flex-wrap:wrap}
header h1{font-size:1.1rem;margin:0}
#caption{flex:1 1 320px;min-height:2.6em;padding:6px 12px;border-radius:8px;background:var(--acc-bg);
color:var(--ink);font-size:.95rem}
#caption.fin-ok{background:var(--ok-bg);color:var(--ok);font-weight:600}
#caption.fin-bad{background:var(--bad-bg);color:var(--bad);font-weight:600}
#caption .paso{color:var(--muted);font-variant-numeric:tabular-nums;margin-right:6px}
.layout{flex:1;display:flex;min-height:0}
aside{width:330px;flex:none;overflow:auto;border-right:1px solid var(--line);padding:12px}
aside h2{font-size:.75rem;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);margin:14px 0 6px}
aside h2:first-child{margin-top:0}
.regla{display:flex;gap:8px;padding:5px 8px;border-radius:6px;border:1px solid transparent;margin-bottom:2px}
.regla .o{font-weight:700;color:var(--acc);min-width:30px}
.regla .f{font-family:var(--mono)}
.regla .t{display:block;color:var(--muted);font-size:.8rem}
.regla .m{margin-left:auto;color:var(--ok);font-weight:700}
.regla.actual{background:var(--hl);border-color:var(--ink)}
#aplicando{border:1px solid var(--line);border-radius:8px;padding:8px 10px;background:var(--card);min-height:64px}
#aplicando .grande{font-family:var(--mono);font-size:1.05rem;font-weight:700}
.reglas-exp{display:grid;grid-template-columns:1fr;gap:3px}
.rx{font-family:var(--mono);font-size:.78rem;padding:4px 6px;border:1px solid var(--line);border-radius:6px;background:var(--card)}
.rx b{font-family:system-ui,sans-serif;font-size:.7rem;color:var(--muted);margin-right:4px}
.rx.actual{background:var(--hl);border-color:var(--ink);font-weight:700}
table.at{border-collapse:collapse;width:100%}table.at td{padding:2px 6px;border-bottom:1px solid var(--line)}
table.at td:first-child{font-family:var(--mono);font-weight:700;width:40px}
#lienzo{flex:1;position:relative;min-width:0;overflow:hidden;cursor:grab;touch-action:none}
#lienzo.arrastrando{cursor:grabbing}
svg{width:100%;height:100%;display:block}
.nodo{transition:opacity .25s}
.nodo rect.caja{fill:var(--card);stroke:var(--line);stroke-width:1.2}
.nodo text{font-family:var(--mono);font-size:14px;fill:var(--ink)}
.nodo text .org,.nodo text.org{fill:var(--muted);font-size:12px}
.nodo text.raizlbl{fill:var(--acc);font-weight:700}
.nodo text.marca{fill:var(--ok);font-weight:700}
.nodo text.est{font-weight:700;font-family:system-ui,sans-serif}
.nodo.cerrado rect.caja{fill:var(--bad-bg);stroke:var(--bad);stroke-width:2}
.nodo.cerrado text.est{fill:var(--bad)}
.nodo.abierto rect.caja{fill:var(--ok-bg);stroke:var(--ok);stroke-width:2}
.nodo.abierto text.est{fill:var(--ok)}
.nodo.nuevo rect.caja{stroke:var(--acc);stroke-width:3}
.nodo.foco rect.caja{stroke:var(--ink);stroke-width:3;stroke-dasharray:6 4}
rect.hl{fill:var(--hl)}
.oculto{opacity:0;pointer-events:none}
.fantasma{opacity:.13}
path.arista{fill:none;stroke:var(--line);stroke-width:2;transition:opacity .25s}
path.arista.nueva{stroke:var(--acc);stroke-width:3}
footer{border-top:1px solid var(--line);padding:8px 12px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
button{font:inherit;padding:6px 11px;border-radius:7px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer}
button:hover{border-color:var(--ink)}button.prim{background:var(--acc);color:#fff;border-color:var(--acc);min-width:44px}
label{display:flex;align-items:center;gap:5px;color:var(--muted);font-size:.85rem;white-space:nowrap}
#progreso{flex:1 1 160px}
.aviso{color:var(--bad);font-size:.85rem}
@media (max-width:760px){.layout{flex-direction:column}aside{width:auto;max-height:28vh;border-right:0;border-bottom:1px solid var(--line)}}
</style></head><body>
<header><h1 id="titulo"></h1><div id="caption"></div></header>
<div class="layout">
 <aside>
  <h2>Fórmula que se aplica</h2>
  <div id="aplicando"><span class="muted">—</span></div>
  <h2>Reglas de expansión</h2>
  <div class="reglas-exp" id="rexp"></div>
  <h2>Base de conocimiento (raíz)</h2>
  <div id="panel"></div>
  <h2>Átomos</h2>
  <table class="at" id="atomos"></table>
  <h2>Resultado final</h2>
  <div id="final"></div>
 </aside>
 <div id="lienzo"><svg id="svg"><g id="mundo"><g id="aristas"></g><g id="cajas"></g></g></svg></div>
</div>
<footer>
 <button id="bInicio" title="Inicio">⏮</button>
 <button id="bAtras" title="Paso anterior (←)">◀</button>
 <button id="bPlay" class="prim" title="Reproducir / pausa (espacio)">▶</button>
 <button id="bAdelante" title="Paso siguiente (→)">▶|</button>
 <button id="bFin" title="Árbol completo">⏭</button>
 <input type="range" id="progreso" min="0" value="0">
 <label>Velocidad <input type="range" id="vel" min="1" max="10" value="4"></label>
 <label><input type="checkbox" id="bucle" checked> Bucle</label>
 <label><input type="checkbox" id="seguir" checked> Seguir paso</label>
 <label><input type="checkbox" id="fantasma"> Ver estructura</label>
 <label><input type="checkbox" id="compacto" checked> Compacto</label>
 <button id="bMenos">−</button><button id="bMas">+</button><button id="bAjustar" title="Ajustar (F)">Ajustar</button>
 <span class="aviso" id="aviso"></span>
</footer>
<script>
const D = __DATOS__;
const $ = id => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const LH = 20, PAD = 9, HGAP = 26, VGAP = 34;
const ESQUEMAS = [
 ["∧","α","A ∧ B ⟹ A, B"],["¬∨","α","¬(A ∨ B) ⟹ ¬A, ¬B"],["¬→","α","¬(A → B) ⟹ A, ¬B"],["¬¬","α","¬¬A ⟹ A"],
 ["∨","β","A ∨ B ⟹ A | B"],["→","β","A → B ⟹ ¬A | B"],["↔","β","A ↔ B ⟹ A, B | ¬A, ¬B"],
 ["¬∧","β","¬(A ∧ B) ⟹ ¬A | ¬B"],["¬↔","β","¬(A ↔ B) ⟹ A, ¬B | ¬A, B"]];

$("titulo").textContent = D.titulo;
document.title = D.titulo;
if (D.recortado) $("aviso").textContent = "Árbol grande: la animación muestra solo una parte.";

// ---------- índices ----------
const N = new Map(); D.nodos.forEach(n => { n.hijos = []; N.set(n.id, n); });
D.nodos.forEach(n => { if (n.padre != null && N.has(n.padre)) N.get(n.padre).hijos.push(n); });
D.nodos.forEach(n => n.hijos.sort((a, b) => a.id - b.id));
const ENT = new Map(); D.nodos.forEach(n => n.entradas.forEach((e, i) => ENT.set(e.num, {e, nodo: n, i})));
const raiz = N.get(D.pasos.length ? D.pasos[0].nodo : D.nodos[0].id) || D.nodos[0];
D.panel.forEach(p => { if (!ENT.has(p.num)) ENT.set(p.num, {e: {num: p.num, f: p.f, origen: p.origen, raiz: true}, nodo: raiz, i: -1}); });

function el(tag, attrs, padre) { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (padre) padre.appendChild(e); return e; }
let COMPACTO = true, minX = 0, maxX = 0, maxY = 0;
function construirDibujo() {
// ---------- medir texto ----------
const ctx = document.createElement("canvas").getContext("2d");
const fuente = getComputedStyle(document.body).getPropertyValue("--mono");
ctx.font = "14px " + fuente;
const ancho = t => ctx.measureText(t).width;
ctx.font = "bold 14px system-ui,sans-serif"; const anchoEst = t => ctx.measureText(t).width;
ctx.font = "14px " + fuente;

function textoEntrada(e) {
  if (COMPACTO) return e.raiz ? `${e.origen}: ${e.f}` : e.f;
  return e.txt;
}
D.nodos.forEach(n => {
  let w = COMPACTO ? 40 : 120;
  n.entradas.forEach(e => w = Math.max(w, ancho(textoEntrada(e) + "  ✓")));
  n.est_vis = COMPACTO ? n.estado_corto : n.estado_txt;
  if (n.est_vis) { ctx.font = "bold 14px system-ui,sans-serif"; w = Math.max(w, anchoEst(n.est_vis)); ctx.font = "14px " + fuente; }
  n.w = Math.ceil(w) + PAD * 2;
  n.lineas = n.entradas.length + (n.ocultas ? 1 : 0);
  n.h = (n.lineas + (n.est_vis ? 1 : 0)) * LH + PAD * 2;
});

// ---------- diseño de árbol (de arriba hacia abajo) ----------
function anchoSub(n) {   // iterativo para árboles profundos
  const orden = []; const pila = [n];
  while (pila.length) { const x = pila.pop(); orden.push(x); x.hijos.forEach(h => pila.push(h)); }
  for (let i = orden.length - 1; i >= 0; i--) {
    const x = orden[i];
    const s = x.hijos.reduce((a, h) => a + h.sw, 0) + Math.max(0, x.hijos.length - 1) * HGAP;
    x.sw = Math.max(x.w, s);
  }
}
anchoSub(raiz);
D.nodos.forEach(n => { delete n.x; delete n.y; });
(function colocar() {
  raiz.x = 0; raiz.y = 0;
  const pila = [raiz];
  while (pila.length) {
    const n = pila.pop();
    const total = n.hijos.reduce((a, h) => a + h.sw, 0) + Math.max(0, n.hijos.length - 1) * HGAP;
    let cx = n.x - total / 2;
    n.hijos.forEach(h => { h.x = cx + h.sw / 2; h.y = n.y + n.h + VGAP; cx += h.sw + HGAP; pila.push(h); });
  }
})();
minX = Infinity; maxX = -Infinity; maxY = 0;
D.nodos.forEach(n => { if (n.x === undefined) return; minX = Math.min(minX, n.x - n.w / 2); maxX = Math.max(maxX, n.x + n.w / 2); maxY = Math.max(maxY, n.y + n.h); });

// ---------- dibujar (una sola vez) ----------
$("cajas").innerHTML = ""; $("aristas").innerHTML = "";
D.nodos.forEach(n => {
  n.g = null; n.arista = null; n.est = null;
  if (n.x === undefined) return;
  const g = el("g", {class: "nodo oculto", transform: `translate(${n.x - n.w / 2},${n.y})`}, $("cajas"));
  n.g = g;
  el("rect", {class: "caja", width: n.w, height: n.h, rx: 7}, g);
  n.hl = el("rect", {class: "hl", x: 3, width: n.w - 6, height: LH, rx: 4, visibility: "hidden"}, g);
  n.marcas = [];
  n.entradas.forEach((e, i) => {
    const y = PAD + i * LH + 15;
    const t = el("text", {x: PAD, y}, g);
    if (COMPACTO) {
      if (e.raiz) { const b = el("tspan", {class: "raizlbl"}, t); b.textContent = e.origen + ": "; }
      const c = el("tspan", {}, t); c.textContent = e.f;
    } else if (e.raiz) {
      const a = el("tspan", {class: "org"}, t); a.textContent = `[${e.num}] `;
      const b = el("tspan", {class: "raizlbl"}, t); b.textContent = e.origen + ": ";
      const c = el("tspan", {}, t); c.textContent = e.f;
    } else {
      const a = el("tspan", {class: "org"}, t); a.textContent = `[${e.num}] `;
      const c = el("tspan", {}, t); c.textContent = e.f;
      const o = el("tspan", {class: "org", dx: 8}, t); o.textContent = `(${e.origen})`;
    }
    const m = el("tspan", {class: "marca", dx: 6}, t); n.marcas.push(m);
  });
  if (n.ocultas) {
    const t = el("text", {class: "org", x: PAD, y: PAD + n.entradas.length * LH + 15}, g);
    t.textContent = `… y ${n.ocultas} fórmulas más (ver panel)`;
  }
  if (n.est_vis) {
    n.est = el("text", {class: "est", x: PAD, y: PAD + n.lineas * LH + 15, visibility: "hidden"}, g);
    n.est.textContent = n.est_vis;
  }
  if (n.padre != null && N.has(n.padre)) {
    const p = N.get(n.padre), y1 = p.y + p.h, y2 = n.y, my = (y1 + y2) / 2;
    n.arista = el("path", {class: "arista oculto", d: `M${p.x},${y1} C${p.x},${my} ${n.x},${my} ${n.x},${y2}`}, $("aristas"));
  }
});

}
construirDibujo();

// ---------- paneles ----------
ESQUEMAS.forEach(([r, t, s]) => { const d = document.createElement("div"); d.className = "rx"; d.dataset.r = r; d.innerHTML = `<b>${t}</b>`; d.append(s); $("rexp").appendChild(d); });
D.panel.forEach(p => {
  const d = document.createElement("div"); d.className = "regla"; d.dataset.num = p.num;
  d.innerHTML = `<span class="o"></span><span><span class="f"></span><span class="t"></span></span><span class="m"></span>`;
  d.querySelector(".o").textContent = p.origen; d.querySelector(".f").textContent = p.f;
  d.querySelector(".t").textContent = p.texto; $("panel").appendChild(d); p.div = d;
});
D.atomos.forEach(([l, s]) => { const tr = document.createElement("tr"); tr.innerHTML = "<td></td><td></td>"; tr.cells[0].textContent = l; tr.cells[1].textContent = s; $("atomos").appendChild(tr); });
{ const f = $("final"); const p = document.createElement("p"); p.style.fontWeight = 600;
  p.style.color = D.consistente === false ? "var(--bad)" : D.consistente ? "var(--ok)" : "var(--muted)";
  p.textContent = D.veredicto; f.appendChild(p);
  D.ramas.forEach((r, i) => { const d = document.createElement("div"); d.style.fontFamily = "var(--mono)"; d.style.fontSize = ".85rem"; d.textContent = `Rama ${i + 1}: ${r}`; f.appendChild(d); }); }

// ---------- estado en el paso k ----------
const TOTAL = D.pasos.length;            // pasos 0..TOTAL-1, más el cuadro final (TOTAL)
$("progreso").max = TOTAL;
let k = 0;

function estado(hasta) {
  const vis = new Set(), aplic = new Set(), sat = new Set(), cerr = new Set(), abie = new Set();
  for (let i = 0; i <= Math.min(hasta, TOTAL - 1); i++) {
    const p = D.pasos[i];
    if (p.t === "inicio") vis.add(p.nodo);
    else if (p.t === "aplicar") { aplic.add(p.e); p.nuevos.forEach(x => vis.add(x)); }
    else if (p.t === "satisfecha") sat.add(p.e);
    else if (p.t === "cerrar") cerr.add(p.nodo);
    else if (p.t === "abrir") abie.add(p.nodo);
    else if (p.t === "agregar") p.nodos.forEach(x => { vis.add(x); const n = N.get(x); if (n) abie.delete(n.padre); });
  }
  return {vis, aplic, sat, cerr, abie};
}

function describir(p) {
  if (!p) {
    return D.veredicto + (D.consistente === false ? ". No queda ninguna rama abierta."
      : D.ramas.length ? ". Condiciones: " + D.ramas.slice(0, 3).join("  ·  ") + (D.ramas.length > 3 ? " …" : "") : "");
  }
  const E = num => ENT.get(num);
  if (p.t === "inicio") return "Se supone que todas las reglas y hechos son VERDADEROS: se escriben en la raíz.";
  if (p.t === "aplicar") {
    const e = E(p.e).e;
    const nuevos = p.nuevos.map(id => N.get(id).entradas.map(x => x.f).join(", "));
    return p.tipo === "β"
      ? `Se aplica [${e.num}] ${e.f} con la regla ${p.regla} (β): la rama se divide en  ${nuevos.join("  |  ")}`
      : `Se aplica [${e.num}] ${e.f} con la regla ${p.regla} (α): se agrega ${nuevos[0]} en la misma rama`;
  }
  if (p.t === "satisfecha") { const e = E(p.e).e; return `[${e.num}] ${e.f} ya se cumple en esta rama (⊨): no hace falta expandirla.`; }
  if (p.t === "cerrar") return "La rama se cierra: " + (N.get(p.nodo).estado_txt.replace("✕ CERRADA ", "") || "contradicción") + " ✕";
  if (p.t === "abrir") return "Ya solo quedan letras: la rama queda ABIERTA → " + N.get(p.nodo).estado_txt.replace("○ ABIERTA → ", "");
  if (p.t === "agregar") return `Se agrega ${p.origenes.join(", ")} debajo de cada rama abierta (${p.nodos.length}) y se sigue cerrando el árbol.`;
  return "";
}

function pintar() {
  const S = estado(k);
  const p = k < TOTAL ? D.pasos[k] : null;
  const fant = $("fantasma").checked;
  const nuevos = new Set(p && p.t === "aplicar" ? p.nuevos : p && p.t === "agregar" ? p.nodos : []);
  const foco = p ? (p.t === "aplicar" || p.t === "satisfecha" ? p.en : p.nodo ?? null) : null;
  const eAct = p && (p.t === "aplicar" || p.t === "satisfecha") ? p.e : null;

  D.nodos.forEach(n => {
    if (!n.g) return;
    const v = S.vis.has(n.id);
    n.g.setAttribute("class", "nodo " + (v ? "" : fant ? "fantasma" : "oculto")
      + (S.cerr.has(n.id) ? " cerrado" : "") + (S.abie.has(n.id) ? " abierto" : "")
      + (nuevos.has(n.id) ? " nuevo" : "") + (foco === n.id ? " foco" : ""));
    if (n.arista) n.arista.setAttribute("class", "arista " + (v ? "" : fant ? "fantasma" : "oculto") + (nuevos.has(n.id) ? " nueva" : ""));
    n.entradas.forEach((e, i) => n.marcas[i].textContent = S.aplic.has(e.num) ? "✓" : S.sat.has(e.num) ? "⊨" : "");
    if (n.est) n.est.setAttribute("visibility", (S.cerr.has(n.id) || S.abie.has(n.id)) ? "visible" : "hidden");
    n.hl.setAttribute("visibility", "hidden");
  });
  if (eAct != null) { const x = ENT.get(eAct); if (x && x.nodo.hl && x.i >= 0) { x.nodo.hl.setAttribute("y", PAD + x.i * LH); x.nodo.hl.setAttribute("visibility", "visible"); } }

  // panel lateral
  D.panel.forEach(q => {
    const act = q.num === eAct;
    q.div.classList.toggle("actual", act);
    q.div.querySelector(".m").textContent = S.aplic.has(q.num) ? "✓" : S.sat.has(q.num) ? "⊨" : "";
    if (act) { const a = q.div.parentElement.closest("aside"), r = q.div.getBoundingClientRect(), ra = a.getBoundingClientRect();
      if (r.top < ra.top || r.bottom > ra.bottom) a.scrollTop += r.top - ra.top - ra.height / 2; }
  });
  document.querySelectorAll(".rx").forEach(d => d.classList.toggle("actual", !!(p && p.t === "aplicar" && d.dataset.r === p.regla)));
  const ap = $("aplicando");
  if (p && p.t === "aplicar") {
    const e = ENT.get(p.e).e;
    ap.innerHTML = `<div class="grande"></div><div class="muted"></div>`;
    ap.firstChild.textContent = `[${e.num}] ${e.f}`;
    ap.lastChild.textContent = `Regla ${p.regla} · ${p.tipo === "β" ? "β: ramifica" : "α: no ramifica"}` + (e.raiz ? ` · ${e.origen}` : ` · viene de ${e.origen}`);
  } else ap.innerHTML = '<span style="color:var(--muted)">—</span>';

  // texto del paso
  const cap = $("caption");
  cap.className = p ? "" : (D.consistente === false ? "fin-bad" : "fin-ok");
  cap.innerHTML = `<span class="paso"></span><span></span>`;
  cap.firstChild.textContent = p ? `Paso ${k + 1}/${TOTAL}` : "Final";
  cap.lastChild.textContent = describir(p);
  $("progreso").value = k;

  if ($("seguir").checked) {
    // encuadrar juntos: el nodo donde se aplica + las ramas nuevas
    const grupo = [...nuevos].map(id => N.get(id));
    if (foco != null) grupo.push(N.get(foco));
    if (p && p.t === "aplicar" && ENT.get(p.e)) grupo.push(ENT.get(p.e).nodo);   // la fórmula resaltada
    const g2 = grupo.filter(n => n && n.g);
    // si no cabe a un tamaño legible, priorizar: ramas nuevas + nodo actual → solo ramas nuevas
    const nuevosN = [...nuevos].map(id => N.get(id)).filter(n => n && n.g);
    const fN = foco != null && N.get(foco) && N.get(foco).g ? [N.get(foco)] : [];
    const opciones = [g2, [...nuevosN, ...fN], [...nuevosN.slice(0, 1), ...fN], nuevosN.slice(0, 1).length ? nuevosN.slice(0, 1) : fN];
    const elegido = opciones.find(l => l.length && escalaPara(l) >= .45) || opciones[3];
    if (p && elegido.length) encuadrar(elegido);
    else if (!p) ajustar(true);
  }
}

// ---------- cámara: zoom y arrastre ----------
const cam = {x: 0, y: 0, s: 1}, meta = {x: 0, y: 0, s: 1};
function aplicarCam() { $("mundo").setAttribute("transform", `translate(${cam.x},${cam.y}) scale(${cam.s})`); }
function animarCam() {
  cam.x += (meta.x - cam.x) * .2; cam.y += (meta.y - cam.y) * .2; cam.s += (meta.s - cam.s) * .2;
  aplicarCam(); if (Math.abs(meta.x - cam.x) + Math.abs(meta.y - cam.y) + Math.abs(meta.s - cam.s) * 100 > .5) requestAnimationFrame(animarCam);
}
function irA(x, y, s) { meta.x = x; meta.y = y; meta.s = s; requestAnimationFrame(animarCam); }
function tam() { const r = $("lienzo").getBoundingClientRect(); return [r.width, r.height]; }
function ajustar(suave) {
  const [W, H] = tam(), w = maxX - minX + 40, h = maxY + 40;
  const s = Math.min(W / w, H / h, 1.2);
  const x = (W - (maxX + minX) * s) / 2, y = 20 * s + Math.max(0, (H - h * s) / 2);
  if (suave) irA(x, y, s); else { Object.assign(cam, {x, y, s}); Object.assign(meta, {x, y, s}); aplicarCam(); }
}
function caja(lista) {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  lista.forEach(n => { x0 = Math.min(x0, n.x - n.w / 2); x1 = Math.max(x1, n.x + n.w / 2); y0 = Math.min(y0, n.y); y1 = Math.max(y1, n.y + n.h); });
  return [x0, x1, y0, y1];
}
function escalaPara(lista) {
  const [W, H] = tam(), [x0, x1, y0, y1] = caja(lista);
  return Math.min(1, (W - 50) / (x1 - x0), (H - 50) / (y1 - y0));
}
function encuadrar(lista) {
  const [W, H] = tam(), M = 50;
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  lista.forEach(n => { x0 = Math.min(x0, n.x - n.w / 2); x1 = Math.max(x1, n.x + n.w / 2); y0 = Math.min(y0, n.y); y1 = Math.max(y1, n.y + n.h); });
  // la fórmula aplicada puede estar en un nodo lejano (arriba): limitar la altura del encuadre
  if (y1 - y0 > H * 2.5) y0 = y1 - H * 2.5;
  const dentro = x0 * meta.s + meta.x > M / 2 && x1 * meta.s + meta.x < W - M / 2 &&
                 y0 * meta.s + meta.y > M / 2 && y1 * meta.s + meta.y < H - M / 2;
  if (dentro && meta.s >= .55) return;
  const s = Math.max(.3, Math.min(1, (W - M) / (x1 - x0), (H - M) / (y1 - y0)));
  irA(W / 2 - (x0 + x1) / 2 * s, H / 2 - (y0 + y1) / 2 * s, s);
}
function centrar(n) {
  const [W, H] = tam(); const s = Math.max(meta.s, Math.min(1, W / 900));
  const visible = (n.x * meta.s + meta.x > 40 && n.x * meta.s + meta.x < W - 40 && (n.y + n.h) * meta.s + meta.y < H - 30 && n.y * meta.s + meta.y > 10);
  if (visible && s === meta.s) return;
  irA(W / 2 - n.x * s, H * .4 - (n.y + n.h / 2) * s, s);
}
function zoom(f, cx, cy) {
  const [W, H] = tam(); cx ??= W / 2; cy ??= H / 2;
  const s = Math.min(4, Math.max(.05, meta.s * f));
  irA(cx - (cx - meta.x) * s / meta.s, cy - (cy - meta.y) * s / meta.s, s);
}
$("lienzo").addEventListener("wheel", ev => { ev.preventDefault(); const r = $("lienzo").getBoundingClientRect(); zoom(ev.deltaY < 0 ? 1.15 : 1 / 1.15, ev.clientX - r.left, ev.clientY - r.top); $("seguir").checked = false; }, {passive: false});
let arr = null;
$("lienzo").addEventListener("pointerdown", ev => { arr = {x: ev.clientX, y: ev.clientY, cx: meta.x, cy: meta.y}; $("lienzo").classList.add("arrastrando"); $("lienzo").setPointerCapture(ev.pointerId); });
$("lienzo").addEventListener("pointermove", ev => { if (!arr) return; meta.x = cam.x = arr.cx + ev.clientX - arr.x; meta.y = cam.y = arr.cy + ev.clientY - arr.y; aplicarCam(); if (Math.abs(ev.clientX - arr.x) > 4) $("seguir").checked = false; });
$("lienzo").addEventListener("pointerup", () => { arr = null; $("lienzo").classList.remove("arrastrando"); });

// ---------- reproducción en bucle ----------
let jugando = false, timer = null;
const espera = () => 2600 / Number($("vel").value);
function ir(n) { k = Math.max(0, Math.min(TOTAL, n)); pintar(); }
function tic() {
  if (!jugando) return;
  if (k >= TOTAL) {
    if (!$("bucle").checked) { pausa(); return; }
    timer = setTimeout(() => { ir(0); timer = setTimeout(tic, espera()); }, 3000);   // pausa en el final y reinicia
    return;
  }
  ir(k + 1);
  timer = setTimeout(tic, k >= TOTAL ? 0 : espera());
}
function play() { jugando = true; $("bPlay").textContent = "⏸"; clearTimeout(timer); if (k >= TOTAL) ir(0); timer = setTimeout(tic, espera()); }
function pausa() { jugando = false; $("bPlay").textContent = "▶"; clearTimeout(timer); }
$("bPlay").onclick = () => jugando ? pausa() : play();
$("bInicio").onclick = () => { pausa(); ir(0); };
$("bFin").onclick = () => { pausa(); ir(TOTAL); ajustar(true); };
$("bAtras").onclick = () => { pausa(); ir(k - 1); };
$("bAdelante").onclick = () => { pausa(); ir(k + 1); };
$("progreso").oninput = e => { pausa(); ir(Number(e.target.value)); };
$("fantasma").onchange = pintar;
$("compacto").onchange = e => { COMPACTO = e.target.checked; construirDibujo(); pintar(); ajustar(true); };
$("bMas").onclick = () => { $("seguir").checked = false; zoom(1.25); };
$("bMenos").onclick = () => { $("seguir").checked = false; zoom(1 / 1.25); };
$("bAjustar").onclick = () => { $("seguir").checked = false; ajustar(true); };
document.addEventListener("keydown", ev => {
  if (ev.target.tagName === "INPUT" && ev.target.type === "range") return;
  if (ev.key === " ") { ev.preventDefault(); jugando ? pausa() : play(); }
  else if (ev.key === "ArrowRight") { pausa(); ir(k + 1); }
  else if (ev.key === "ArrowLeft") { pausa(); ir(k - 1); }
  else if (ev.key.toLowerCase() === "f") ajustar(true);
});
window.addEventListener("resize", () => ajustar(false));

ajustar(false);
ir(0);
play();
</script></body></html>
"""