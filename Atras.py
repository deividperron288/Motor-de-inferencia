"""
atras.py — ENCADENAMIENTO HACIA ATRÁS.

El usuario da una META y el sistema dice si se puede DEMOSTRAR (o REFUTAR),
mostrando la cadena de reglas y submetas que lo justifican. Si le falta un
dato, pregunta (Sí / No / No sé) de una en una.

Método: submetas sobre cláusulas (es el encadenamiento hacia adelante al revés).
  - Cada regla se convierte a cláusulas:  p → q  ==  ¬p ∨ q.
  - Para demostrar un literal L se busca una cláusula que lo contenga; sus demás
    literales deben ser falsos, es decir, hay que demostrar sus negaciones
    (las SUBMETAS). Con  R1: p → q  para demostrar q la submeta es p.
  - Una submeta se resuelve así, en este orden:
        1. ya se sabe (hecho o respuesta del usuario)
        2. se demuestra con otra regla (se sigue bajando)
        3. el árbol semántico la deduce razonando por casos
        4. se le pregunta al usuario
  - Un ciclo (una meta que ya se está intentando más arriba) cuenta como fallo.
  - Se intenta demostrar la meta; si no se puede, su contraria (REFUTAR).

Metas compuestas («voy a trabajar o voy al gym») se descomponen en ∧ / ∨.

Como en hacia adelante, no razona por casos por sí solo: cuando no encuentra
una cadena, el árbol semántico (completo) dice si aun así se deduce.
Solo depende de logica.py y encadenamiento.py. No modifica la base.
"""

from __future__ import annotations
import sys
from dataclasses import dataclass, field, replace
from typing import Callable, Dict, List, Optional, Tuple

from logica import Formula, Implica, SiiSolo
from Encadenamiento import clausulas_de, _nnf, Literal, _Grande, negar_frase

OK, NO, ABIERTO = "ok", "no", "abierto"
LIMITE_NODOS = 20_000
MAX_LINEAS_ARBOL = 90


# ════════════════════════════════════════════════════════════════
#  ESTRUCTURAS
# ════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class Hoja:
    """Dato que falta (átomo) y por qué se necesita."""
    atomo: str
    regla_id: Optional[int] = None          # regla que lo necesita
    para: Optional[Literal] = None          # literal que esa regla intentaba concluir


@dataclass
class Intento:
    """Una regla (cláusula) probada para concluir un literal."""
    regla_id: int
    clausula: Tuple[Literal, ...]
    concluye: Literal
    subs: List["Nodo"] = field(default_factory=list)
    estado: str = OK


@dataclass
class Nodo:
    tipo: str                               # 'lit' | 'y' | 'o'
    lit: Optional[Literal] = None
    estado: str = NO
    via: str = ""                           # hecho respuesta regla arbol arbol_falso falso_conocido
                                            # ciclo omitida sin_regla pregunta limite
    etiqueta: str = ""                      # H1 / U2 para hechos y respuestas
    intentos: List[Intento] = field(default_factory=list)
    ganador: Optional[Intento] = None
    hijos: List["Nodo"] = field(default_factory=list)       # para ∧ / ∨
    alts: List[List[Hoja]] = field(default_factory=list)    # si está abierto: qué datos faltan


@dataclass
class ResultadoAtras:
    veredicto: str                          # 'probado' | 'refutado' | 'pregunta' | 'no_demostrable'
    g: Nodo                                 # intento de demostrar la meta
    ng: Optional[Nodo]                      # intento de demostrar su contraria
    hoja: Optional[Hoja] = None             # pregunta pendiente
    truncado: bool = False
    grandes: List[int] = field(default_factory=list)
    contrapositivas: bool = False           # True: hizo falta usar las reglas «al revés»


def _mejor(n: Nodo) -> List[Hoja]:
    return n.alts[0] if n.alts else []


# ════════════════════════════════════════════════════════════════
#  DEMOSTRADOR
# ════════════════════════════════════════════════════════════════
def _hojas_nnf(t, salida: set) -> set:
    if t[0] == "l":
        salida.add((t[1], t[2]))
    else:
        for x in t[1]:
            _hojas_nnf(x, salida)
    return salida


def _cabezas(f: Formula) -> set:
    """Literales que la regla CONCLUYE (su lado derecho). En «A → B» son los de B;
    en un «sii» valen los dos lados; en cualquier otra fórmula, todos."""
    if isinstance(f, Implica):
        return _hojas_nnf(_nnf(f.der), set())
    if isinstance(f, SiiSolo):
        s: set = set()
        for x in (f.izq, f.der):
            _hojas_nnf(_nnf(x, True), s)
            _hojas_nnf(_nnf(x, False), s)
        return s
    return _hojas_nnf(_nnf(f), set())


class Demostrador:
    def __init__(self, bc, conocidos: Dict[str, bool], origen: Dict[str, str],
                 forzados: Optional[Dict[str, bool]] = None, omitidas=(), directo: bool = False):
        self.conocidos = conocidos                 # hechos y respuestas {átomo: bool}
        self.origen = origen                       # {átomo: 'H1' | 'U2'}
        self.forzados = {n: v for n, v in (forzados or {}).items() if n not in conocidos}
        self.omitidas = set(omitidas)
        self.por_lit: Dict[Literal, List[Tuple[int, Tuple[Literal, ...]]]] = {}
        self.grandes: List[int] = []
        for r in bc.reglas:
            try:
                clausulas = clausulas_de(r.formula)
            except (_Grande, TypeError):
                self.grandes.append(r.id)
                continue
            cabezas = _cabezas(r.formula) if directo else None
            for lits in clausulas:
                for l in lits:
                    if cabezas is not None and l not in cabezas:
                        continue        # modo directo: una regla solo sirve para lo que concluye
                    self.por_lit.setdefault(l, []).append((r.id, lits))
        self.cuenta = 0
        self.truncado = False
        self.exitos: Dict[Literal, Nodo] = {}      # lo demostrado vale siempre: se reutiliza
        sys.setrecursionlimit(max(sys.getrecursionlimit(), 20_000))

    # ---------------- metas compuestas ----------------
    def formula(self, f: Formula, positiva: bool = True) -> Nodo:
        return self._arbol(_nnf(f, positiva))

    def _arbol(self, t) -> Nodo:
        if t[0] == "l":
            return self.probar((t[1], t[2]), frozenset(), 0)
        hijos = [self._arbol(x) for x in t[1]]
        nodo = Nodo("y" if t[0] == "y" else "o", hijos=hijos)
        if t[0] == "y":
            if any(h.estado == NO for h in hijos):
                nodo.estado = NO
            elif all(h.estado == OK for h in hijos):
                nodo.estado = OK
            else:
                nodo.estado = ABIERTO
                nodo.alts = [[h2 for h in hijos if h.estado == ABIERTO for h2 in _mejor(h)]]
        else:
            if any(h.estado == OK for h in hijos):
                nodo.estado = OK
            elif all(h.estado == NO for h in hijos):
                nodo.estado = NO
            else:
                nodo.estado = ABIERTO
                nodo.alts = sorted((a for h in hijos if h.estado == ABIERTO for a in h.alts), key=len)
        return nodo

    # ---------------- un literal ----------------
    def probar(self, lit: Literal, camino: frozenset, nivel: int) -> Nodo:
        n, s = lit
        nodo = Nodo("lit", lit)
        self.cuenta += 1
        if self.cuenta > LIMITE_NODOS:
            self.truncado = True
            nodo.via = "limite"
            return nodo
        v = self.conocidos.get(n)
        if v is not None:                                   # 1) ya se sabe
            nodo.estado = OK if v == s else NO
            nodo.via = ("hecho" if self.origen[n].startswith("H") else "respuesta") \
                if v == s else "falso_conocido"
            nodo.etiqueta = self.origen[n]
            return nodo
        if lit in self.exitos:
            return self.exitos[lit]
        if lit in camino:                                   # ciclo
            nodo.via = "ciclo"
            return nodo

        camino2 = camino | {lit}
        vivas: List[List[Hoja]] = []
        for rid, lits in self.por_lit.get(lit, []):         # 2) con reglas
            intento = Intento(rid, lits, lit)
            estado, hojas = OK, []
            for m, t in lits:
                if (m, t) == lit:
                    continue
                sub = self.probar((m, not t), camino2, nivel + 1)
                intento.subs.append(sub)
                if sub.estado == NO:
                    estado = NO
                    break
                if sub.estado == ABIERTO:
                    estado = ABIERTO
                    hojas += [h if h.regla_id is not None else Hoja(h.atomo, rid, lit)
                              for h in _mejor(sub)]
            intento.estado = estado
            nodo.intentos.append(intento)
            if estado == OK:
                nodo.estado, nodo.via, nodo.ganador = OK, "regla", intento
                self.exitos[lit] = nodo
                return nodo
            if estado == ABIERTO:
                vivas.append(list(dict.fromkeys(hojas)))

        if n in self.forzados:                              # 3) el árbol lo deduce
            ok = self.forzados[n] == s
            nodo.estado = OK if ok else NO
            nodo.via = "arbol" if ok else "arbol_falso"
            if ok:
                self.exitos[lit] = nodo
            return nodo
        if vivas:                                           # faltan datos más abajo
            nodo.estado = ABIERTO
            nodo.via = "reglas"
            nodo.alts = sorted(vivas, key=len)
            return nodo
        if nivel == 0:                                      # la meta misma no se pregunta
            nodo.via = "" if nodo.intentos else "sin_regla"
            return nodo
        if n in self.omitidas:
            nodo.via = "omitida"
            return nodo
        nodo.estado, nodo.via = ABIERTO, "pregunta"         # 4) se le pregunta al usuario
        nodo.alts = [[Hoja(n)]]
        return nodo


def resolver(bc, formula: Formula, conocidos: Dict[str, bool], origen: Dict[str, str],
             forzados: Optional[Dict[str, bool]] = None, omitidas=()) -> ResultadoAtras:
    # 1.º solo en el sentido de las reglas (A → B sirve para concluir B). Si así no hay
    # nada más que preguntar ni demostrar, 2.º también «al revés» (contrapositivas).
    res = _resolver(bc, formula, conocidos, origen, forzados, omitidas, True)
    if res.veredicto == "no_demostrable":
        res = _resolver(bc, formula, conocidos, origen, forzados, omitidas, False)
        res.contrapositivas = True
    return res


def _resolver(bc, formula, conocidos, origen, forzados, omitidas, directo) -> ResultadoAtras:
    d = Demostrador(bc, conocidos, origen, forzados, omitidas, directo)
    g = d.formula(formula, True)
    if g.estado == OK:
        return ResultadoAtras("probado", g, None, None, d.truncado, d.grandes)
    ng = d.formula(formula, False)
    if ng.estado == OK:
        return ResultadoAtras("refutado", g, ng, None, d.truncado, d.grandes)
    opciones = [(len(a), 0, i, a) for i, a in enumerate(g.alts)] + \
               [(len(a), 1, i, a) for i, a in enumerate(ng.alts)]
    if opciones:
        hoja = min(opciones, key=lambda o: o[:3])[3][0]
        return ResultadoAtras("pregunta", g, ng, hoja, d.truncado, d.grandes)
    return ResultadoAtras("no_demostrable", g, ng, None, d.truncado, d.grandes)


# ════════════════════════════════════════════════════════════════
#  TEXTO
# ════════════════════════════════════════════════════════════════
def _lit(l: Literal, nombrar) -> str:
    return ("" if l[1] else "¬") + nombrar(l[0])


def _desc(bc, l: Literal) -> str:
    d = bc.atomos[l[0]].descripcion if l[0] in bc.atomos else l[0]
    return d if l[1] else negar_frase(d)


def _necesita(intento: Intento, nombrar) -> List[str]:
    return [_lit((m, not t), nombrar) for m, t in intento.clausula if (m, t) != intento.concluye]


_MARCA = {OK: "✔", NO: "✘", ABIERTO: "?"}


class _Dibujo:
    def __init__(self, bc, nombrar, formula_texto, solo_vivos: bool = False):
        self.bc, self.nombrar, self.ft = bc, nombrar, formula_texto
        self.solo_vivos = solo_vivos          # True: ocultar las reglas ya descartadas
        self.reglas = {r.id: r for r in bc.reglas}
        self.lineas: List[str] = []
        self.vistos: set = set()

    def _texto_nodo(self, n: Nodo) -> str:
        m = _MARCA[n.estado]
        if n.tipo == "y":
            return f"{m} deben cumplirse todas:"
        if n.tipo == "o":
            return f"{m} basta con que se cumpla una:"
        base = f"{m} {_lit(n.lit, self.nombrar)}   «{_desc(self.bc, n.lit)}»"
        sufijo = {
            "hecho": f"   ← {n.etiqueta} (hecho)",
            "respuesta": f"   ← {n.etiqueta} (respuesta tuya)",
            "arbol": "   ← lo deduce el árbol razonando por casos",
            "arbol_falso": "   — el árbol deduce lo contrario",
            "falso_conocido": f"   — se sabe lo contrario ({n.etiqueta})",
            "ciclo": "   — ciclo: ya se intenta demostrar más arriba",
            "omitida": "   — dijiste «No sé»",
            "sin_regla": "   — ninguna regla puede concluirlo",
            "pregunta": "   — dato que falta (se te preguntará)",
            "limite": "   — búsqueda recortada por tamaño",
            "regla": "",
        }.get(n.via, "")
        if n.via == "reglas" and n.estado == ABIERTO:
            sufijo = "   — faltan datos en las reglas de abajo"
        if n.estado == NO and not n.via and n.intentos:
            sufijo = "   — ninguna regla lo demuestra"
        return base + sufijo

    def _texto_intento(self, it: Intento) -> str:
        r = self.reglas[it.regla_id]
        nec = _necesita(it, self.nombrar)
        cond = (f"{_lit(it.concluye, self.nombrar)} se concluye si " + " y ".join(nec)
                if nec else f"afirma directamente {_lit(it.concluye, self.nombrar)}")
        return f"{_MARCA[it.estado]} por R{it.regla_id} [{self.ft(r.formula)}]: {cond}"

    def _hijos(self, n: Nodo):
        if n.tipo != "lit":
            return [("n", h) for h in n.hijos]
        if n.estado == OK:                               # lo demostrado: solo la regla usada
            return [("i", n.ganador)] if n.via == "regla" else []
        vis, ocultos = [], 0
        for it in n.intentos:
            circular = it.estado == NO and it.subs and it.subs[-1].via == "ciclo"
            if circular or (self.solo_vivos and it.estado == NO):
                ocultos += 1
            else:
                vis.append(("i", it))
        extra = 0
        if self.solo_vivos and len(vis) > 1:          # al preguntar: solo la primera alternativa
            extra, vis = len(vis) - 1, vis[:1]
        vis = vis[:6]
        if extra:
            vis.append(("t", f"(+{extra} alternativa(s) más por explorar con otras reglas)"))
        if ocultos:
            vis.append(("t", f"(+{ocultos} regla(s) descartada(s): círculos o condiciones imposibles)"))
        return vis

    def emitir(self, n: Nodo, pref: str, cont: str):
        if len(self.lineas) >= MAX_LINEAS_ARBOL:
            return
        self.lineas.append(pref + self._texto_nodo(n))
        if n.tipo == "lit" and n.via == "regla":
            if id(n) in self.vistos:
                self.lineas[-1] += "   (ya demostrado más arriba)"
                return
            self.vistos.add(id(n))
        self._niveles(self._hijos(n), cont)

    def _emitir_intento(self, it: Intento, pref: str, cont: str):
        if len(self.lineas) >= MAX_LINEAS_ARBOL:
            return
        self.lineas.append(pref + self._texto_intento(it))
        self._niveles([("n", s) for s in it.subs], cont)

    def _niveles(self, hijos, cont: str):
        for i, (tipo, h) in enumerate(hijos):
            ultimo = i == len(hijos) - 1
            pref, sig = cont + ("└─ " if ultimo else "├─ "), cont + ("   " if ultimo else "│  ")
            if tipo == "n":
                self.emitir(h, pref, sig)
            elif tipo == "t":
                self.lineas.append(pref + h)
            else:
                self._emitir_intento(h, pref, sig)

    def arbol(self, raiz: Nodo) -> List[str]:
        self.lineas, self.vistos = [], set()
        self.emitir(raiz, "", "")
        if len(self.lineas) >= MAX_LINEAS_ARBOL:
            self.lineas.append(f"… (recortado a {MAX_LINEAS_ARBOL} líneas)")
        return self.lineas


def _cadena(n: Nodo, nombrar, partida: list, pasos: list, vistos: set):
    """Pasos de la demostración en orden de los hechos hacia la meta."""
    if n.tipo != "lit":
        for h in n.hijos:
            if h.estado == OK:
                _cadena(h, nombrar, partida, pasos, vistos)
        return
    if id(n) in vistos:
        return
    vistos.add(id(n))
    if n.via == "regla":
        for s in n.ganador.subs:
            _cadena(s, nombrar, partida, pasos, vistos)
        pasos.append((n.ganador, n.lit))
    elif n.via in ("hecho", "respuesta"):
        partida.append(f"{n.etiqueta} {_lit(n.lit, nombrar)}")
    elif n.via == "arbol":
        partida.append(f"árbol {_lit(n.lit, nombrar)}")


def _bloque_demostracion(titulo: str, nodo: Nodo, dib: _Dibujo, con_cadena: bool) -> List[str]:
    L = ["", titulo] + ["  " + l for l in dib.arbol(nodo)]
    if con_cadena:
        partida, pasos = [], []
        _cadena(nodo, dib.nombrar, partida, pasos, set())
        if not pasos:                                   # nada que encadenar: ya se sabía o lo deduce el árbol
            return L
        L += ["", "CADENA (de los hechos a la meta)"]
        L.append("  Se parte de: " + (", ".join(dict.fromkeys(partida)) if partida else "(nada: las reglas bastan)"))
        for i, (it, lit) in enumerate(pasos, start=1):
            r = dib.reglas[it.regla_id]
            nec = _necesita(it, dib.nombrar)
            como = f"como {' y '.join(nec)}, se concluye " if nec else "afirma directamente "
            L.append(f"  {i:>2}. R{it.regla_id} [{dib.ft(r.formula)}]: {como}{_lit(lit, dib.nombrar)}")
    return L


def reporte_atras(res: ResultadoAtras, bc, nombrar: Callable[[str], str],
                  formula_texto: Callable[[Formula], str], meta_texto: str,
                  formula: Formula, n_respuestas: int = 0, n_omitidas: int = 0,
                  veredicto_arbol: Optional[str] = None):
    """→ (texto, preguntas). veredicto_arbol: lo que dice el árbol semántico
    ('verdadero' | 'falso' | 'indeterminado' | None) cuando no hay cadena."""
    sep = "═" * 64
    dib = _Dibujo(bc, nombrar, formula_texto, solo_vivos=res.veredicto == "pregunta")
    L = [sep, f"META: ¿{meta_texto}?   [{formula_texto(formula)}]", sep]
    preguntas: List[dict] = []
    usando = ("" if not n_respuestas else
              " (con tu respuesta)" if n_respuestas == 1 else f" (con tus {n_respuestas} respuestas)")

    if res.veredicto == "probado":
        L.append(f"✔ SE DEMUESTRA: la meta es VERDADERA{usando}.")
        L += _bloque_demostracion("DEMOSTRACIÓN (de la meta hacia los hechos)", res.g, dib, True)
    elif res.veredicto == "refutado":
        L.append(f"✘ NO SE PUEDE DEMOSTRAR la meta, pero SÍ SU CONTRARIO: la meta es FALSA{usando}.")
        L += _bloque_demostracion("DEMOSTRACIÓN DE LO CONTRARIO (de la meta hacia los hechos)",
                                  res.ng, dib, True)
    elif res.veredicto == "pregunta":
        h = res.hoja
        L += ["? TODAVÍA NO SE PUEDE DEMOSTRAR NI REFUTAR: falta información.", ""]
        L.append(f"PREGUNTA: ¿Es verdad que {bc.atomos[h.atomo].descripcion}?")
        if h.regla_id is not None:
            r = dib.reglas[h.regla_id]
            L.append(f"  Lo necesita R{h.regla_id} [{formula_texto(r.formula)}] para concluir "
                     f"{_lit(h.para, nombrar)}.")
        preguntas = [{"nombre": h.atomo, "letra": nombrar(h.atomo),
                      "texto": f"¿Es verdad que {bc.atomos[h.atomo].descripcion}?", "omitir": True}]
        L += _bloque_demostracion("LO QUE SE HA INTENTADO PARA DEMOSTRAR LA META", res.g, dib, False)
        L += _bloque_demostracion("LO QUE SE HA INTENTADO PARA DEMOSTRAR SU CONTRARIO", res.ng, dib, False)
    else:                                                    # no_demostrable
        L.append("✘ NO SE PUEDE DEMOSTRAR NI REFUTAR con las reglas y lo que sabes.")
        if veredicto_arbol in ("verdadero", "falso"):
            L.append(f"Aun así, el árbol semántico demuestra razonando por casos que la meta es "
                     f"{'VERDADERA' if veredicto_arbol == 'verdadero' else 'FALSA'}: no existe una "
                     "cadena simple de reglas que lo justifique («Árbol visual» muestra la demostración).")
        elif veredicto_arbol == "indeterminado":
            L.append("El árbol confirma que, con lo que se sabe, la meta puede ser V o F.")
        if n_omitidas:
            L.append(f"Dijiste «No sé» en {n_omitidas} dato(s); si puedes responderlos, "
                     "borra tus respuestas y vuelve a empezar.")
        L += _bloque_demostracion("LO QUE SE INTENTÓ PARA DEMOSTRAR LA META", res.g, dib, False)
        L += _bloque_demostracion("LO QUE SE INTENTÓ PARA DEMOSTRAR SU CONTRARIO", res.ng, dib, False)
    if res.truncado:
        L += ["", "(Búsqueda recortada por tamaño: el resultado puede estar incompleto.)"]
    if res.grandes:
        L += ["", "Reglas omitidas por ser demasiado grandes: " + ", ".join(f"R{i}" for i in res.grandes) + "."]
    return "\n".join(L), preguntas