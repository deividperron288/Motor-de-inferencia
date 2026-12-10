"""
encadenamiento.py — ENCADENAMIENTO HACIA ADELANTE.

A partir de los hechos (y de las respuestas del usuario) deduce todo lo que
las reglas permiten concluir y muestra el ORDEN en que se dispara cada regla:

    R1 [p → q] se dispara porque p es V → q = V

Método: propagación unitaria sobre cláusulas.
  1) Cada regla se convierte a cláusulas (p → q  ==  ¬p ∨ q).
     Así también se pueden disparar reglas con ↔, ¬(a ∧ b), a ∨ b, etc.
  2) Una cláusula se dispara cuando todos sus literales menos uno ya son
     falsos: el que queda debe ser verdadero.
  3) Se repite hasta que no se pueda deducir nada más.
  4) Si una cláusula queda con todos sus literales falsos → CONTRADICCIÓN.

Limitación: la propagación no razona por casos (con «p ∨ q» y «¬p ∨ q»
no deduce q). Lo que queda sin determinar se reporta y se puede preguntar
al usuario; para decidir con certeza sigue estando la Consulta (árbol).

Solo depende de logica.py. No modifica la base de conocimiento.
"""

from __future__ import annotations
from collections import deque
from itertools import product
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from logica import Atomo, No, Y, O, Implica, SiiSolo, Formula

Literal = Tuple[str, bool]            # (nombre_atomo, signo)   signo True = «p», False = «¬p»

LIMITE_CLAUSULAS = 256                # por regla; si se pasa, la regla se omite


# ════════════════════════════════════════════════════════════════
#  FÓRMULA → CLÁUSULAS
# ════════════════════════════════════════════════════════════════
class _Grande(Exception):
    pass


def _nnf(f: Formula, pos: bool = True):
    """Forma normal de negación como árbol de tuplas:
    ('l', nombre, signo) | ('y', (a, b)) | ('o', (a, b))."""
    if isinstance(f, Atomo):
        return ("l", f.nombre, pos)
    if isinstance(f, No):
        return _nnf(f.hijo, not pos)
    if isinstance(f, Y):
        return ("y" if pos else "o", (_nnf(f.izq, pos), _nnf(f.der, pos)))
    if isinstance(f, O):
        return ("o" if pos else "y", (_nnf(f.izq, pos), _nnf(f.der, pos)))
    if isinstance(f, Implica):
        if pos:
            return ("o", (_nnf(f.izq, False), _nnf(f.der, True)))
        return ("y", (_nnf(f.izq, True), _nnf(f.der, False)))
    if isinstance(f, SiiSolo):
        a, b = f.izq, f.der
        if pos:     # (¬a ∨ b) ∧ (a ∨ ¬b)
            return ("y", (("o", (_nnf(a, False), _nnf(b, True))),
                          ("o", (_nnf(a, True), _nnf(b, False)))))
        return ("y", (("o", (_nnf(a, True), _nnf(b, True))),     # (a ∨ b) ∧ (¬a ∨ ¬b)
                      ("o", (_nnf(a, False), _nnf(b, False)))))
    raise TypeError(f"Conectivo no soportado: {type(f).__name__}")


def _cnf(t) -> List[Tuple[Literal, ...]]:
    if t[0] == "l":
        return [((t[1], t[2]),)]
    partes = [_cnf(x) for x in t[1]]
    if t[0] == "y":
        res = [c for p in partes for c in p]
        if len(res) > LIMITE_CLAUSULAS:
            raise _Grande
        return res
    res: List[Tuple[Literal, ...]] = [()]
    for p in partes:
        res = [a + b for a in res for b in p]
        if len(res) > LIMITE_CLAUSULAS:
            raise _Grande
    return res


def clausulas_de(f: Formula) -> List[Tuple[Literal, ...]]:
    """Cláusulas de una fórmula (sin tautologías ni literales repetidos)."""
    salida, vistas = [], set()
    for c in _cnf(_nnf(f)):
        lits = tuple(dict.fromkeys(c))                    # quita repetidos, conserva el orden
        if any((n, not s) in lits for n, s in lits):      # p ∨ ¬p: tautología
            continue
        clave = frozenset(lits)
        if clave not in vistas:
            vistas.add(clave)
            salida.append(lits)
    return salida


# ════════════════════════════════════════════════════════════════
#  RESULTADOS
# ════════════════════════════════════════════════════════════════
@dataclass
class Paso:
    n: int                                   # número de orden (1, 2, 3…)
    regla_id: int
    causas: List[Tuple[str, bool]]           # átomos ya conocidos que lo provocan
    atomo: str                               # átomo deducido
    valor: bool


@dataclass
class Conflicto:
    regla_id: int
    causas: List[Tuple[str, bool]]           # valores que dejan la regla falsa


@dataclass
class ResultadoAdelante:
    valores: Dict[str, bool] = field(default_factory=dict)
    origen: Dict[str, str] = field(default_factory=dict)    # átomo → 'H1' | 'U1' | 'R3'
    iniciales: List[Tuple[str, str, bool]] = field(default_factory=list)  # (etiqueta, átomo, valor)
    pasos: List[Paso] = field(default_factory=list)
    conflicto: Optional[Conflicto] = None
    pendientes: List[str] = field(default_factory=list)     # sin valor y aún relevantes (más útiles primero)
    libres: List[str] = field(default_factory=list)         # sin valor y sin ninguna restricción pendiente
    reglas_pendientes: List[int] = field(default_factory=list)
    omitidas: List[int] = field(default_factory=list)       # reglas demasiado grandes para convertir


# ════════════════════════════════════════════════════════════════
#  MOTOR
# ════════════════════════════════════════════════════════════════
def encadenar_adelante(bc, respuestas: Optional[Dict[str, bool]] = None) -> ResultadoAdelante:
    """Propaga hechos (bc.hechos) y respuestas del usuario a través de las reglas."""
    res = ResultadoAdelante()
    valores = res.valores

    # 1) cláusulas
    clausulas: List[Tuple[int, Tuple[Literal, ...]]] = []   # (id de regla, literales)
    for r in bc.reglas:
        try:
            for lits in clausulas_de(r.formula):
                clausulas.append((r.id, lits))
        except (_Grande, TypeError):
            res.omitidas.append(r.id)
    ocurrencias: Dict[str, List[int]] = {}
    for i, (_, lits) in enumerate(clausulas):
        for n, _s in lits:
            ocurrencias.setdefault(n, []).append(i)

    # 2) punto de partida: hechos y respuestas
    for k, (n, v) in enumerate(bc.hechos.items(), start=1):
        valores[n] = v
        res.origen[n] = f"H{k}"
        res.iniciales.append((f"H{k}", n, v))
    k = 0
    for n, v in (respuestas or {}).items():
        if n in valores:                                    # ya lo sabe la base: gana la base
            continue
        k += 1
        valores[n] = v
        res.origen[n] = f"U{k}"
        res.iniciales.append((f"U{k}", n, v))

    # 3) propagación (cola: se revisan primero las reglas en orden y luego las afectadas)
    cola = deque(range(len(clausulas)))
    en_cola = set(cola)
    while cola:
        i = cola.popleft()
        en_cola.discard(i)
        rid, lits = clausulas[i]
        libre: Optional[Literal] = None
        satisfecha, dos_libres = False, False
        for n, s in lits:
            v = valores.get(n)
            if v is None:
                if libre is not None:
                    dos_libres = True
                    break
                libre = (n, s)
            elif v == s:
                satisfecha = True
                break
        if satisfecha or dos_libres:
            continue
        causas = [(n, valores[n]) for n, _ in lits if n in valores]
        if libre is None:                                   # todos falsos
            res.conflicto = Conflicto(rid, causas)
            break
        n, s = libre
        valores[n] = s
        paso = Paso(len(res.pasos) + 1, rid, causas, n, s)
        res.pasos.append(paso)
        res.origen[n] = f"R{rid}"
        for j in ocurrencias.get(n, []):
            if j not in en_cola:
                cola.append(j)
                en_cola.add(j)

    # 4) qué quedó sin resolver
    if res.conflicto is None:
        cuenta: Dict[str, int] = {}
        pend_reglas = []
        for rid, lits in clausulas:
            if any(valores.get(n) == s for n, s in lits):
                continue
            if rid not in pend_reglas:
                pend_reglas.append(rid)
            for n, _s in lits:
                if n not in valores:
                    cuenta[n] = cuenta.get(n, 0) + 1
        res.reglas_pendientes = pend_reglas
        orden = {n: i for i, n in enumerate(bc.atomos)}
        res.pendientes = sorted(cuenta, key=lambda n: (-cuenta[n], orden.get(n, 0)))
        res.libres = [n for n in bc.atomos
                      if n not in valores and n not in cuenta and bc.indice.get(n)]
    return res


# ════════════════════════════════════════════════════════════════
#  TEXTO
# ════════════════════════════════════════════════════════════════
def _vf(v: bool) -> str:
    return "V" if v else "F"


def negar_frase(d: str) -> str:
    """«voy al gym» → «no voy al gym»; «el auto tiene gasolina» → «no es cierto que el auto tiene gasolina»."""
    from nlp import ARTICULOS
    primera = d.split()[0].lower() if d.split() else ""
    return f"no es cierto que {d}" if primera in ARTICULOS else f"no {d}"


def _desc(bc, n: str, v: bool) -> str:
    a = bc.atomos.get(n)
    d = a.descripcion if a else n
    return d if v else negar_frase(d)


def formatear(res: ResultadoAdelante, bc, nombrar: Callable[[str], str],
              formula_texto: Callable[[Formula], str],
              forzados: Optional[Dict[str, bool]] = None) -> str:
    """forzados: átomos que valen lo mismo en TODAS las ramas abiertas del árbol
    (se deducen razonando por casos, algo que el encadenamiento solo no hace)."""
    sep = "═" * 64
    forzados = forzados or {}
    reglas = {r.id: r for r in bc.reglas}
    L = [sep, "ENCADENAMIENTO HACIA ADELANTE", sep, ""]

    L.append("PUNTO DE PARTIDA")
    if res.iniciales:
        for et, n, v in res.iniciales:
            quien = "respuesta tuya" if et.startswith("U") else "hecho"
            L.append(f"  {et:<4} {nombrar(n)} = {_vf(v)}   «{_desc(bc, n, v)}»   ({quien})")
    else:
        L.append("  (no hay hechos: solo se pueden disparar reglas que afirman algo por sí solas)")

    L += ["", "REGLAS DISPARADAS (en orden)"]
    if res.pasos:
        for p in res.pasos:
            r = reglas[p.regla_id]
            porque = (" y ".join(f"{nombrar(n)} es {_vf(v)}" for n, v in p.causas)
                      if p.causas else "")
            motivo = f"se dispara porque {porque}" if porque else "afirma directamente"
            L.append(f"  {p.n:>3}. R{p.regla_id} [{formula_texto(r.formula)}] {motivo}"
                     f" → {nombrar(p.atomo)} = {_vf(p.valor)}   «{_desc(bc, p.atomo, p.valor)}»")
    else:
        L.append("  (ninguna regla se pudo disparar)")

    if res.conflicto:
        c = res.conflicto
        r = reglas[c.regla_id]
        L += ["", sep, "✕ CONTRADICCIÓN", sep,
              f"R{c.regla_id} [{formula_texto(r.formula)}] queda FALSA con "
              + (" y ".join(f"{nombrar(n)} = {_vf(v)}" for n, v in c.causas) or "los valores actuales")
              + ".",
              "Los hechos y respuestas dados no son compatibles con las reglas."]
        return "\n".join(L)

    L += ["", sep, "RESULTADO", sep]
    usados = [n for n in bc.atomos if n in res.valores or n in res.pendientes or n in res.libres]
    if usados:
        L.append(f"{'Letra':<6} {'Valor':<14} {'Cómo se obtuvo':<19} Significado")
        L.append(f"{'─' * 5}  {'─' * 13}  {'─' * 18}  {'─' * 30}")
        for n in usados:
            v = res.valores.get(n)
            if v is not None:
                val, como = _vf(v), res.origen[n]
                if res.origen[n].startswith("R"):
                    como += f" (paso {next(p.n for p in res.pasos if p.atomo == n)})"
                elif res.origen[n].startswith("H"):
                    como += " (hecho)"
                else:
                    como += " (respuesta)"
            elif n in forzados:
                val, como = _vf(forzados[n]), "árbol (por casos)"
            elif n in res.pendientes:
                val, como = "sin determinar", "—"
            else:
                val, como = "V o F", "sin restricción"
            L.append(f"{nombrar(n):<6} {val:<14} {como:<19} {bc.atomos[n].descripcion}")

    pend = [n for n in res.pendientes if n not in forzados]
    por_arbol = [n for n in usados if n not in res.valores and n in forzados]
    total = len(usados)
    conocidos = sum(1 for n in usados if n in res.valores or n in forzados)
    L.append("")
    if not pend:
        L.append(f"✔ Quedó determinado todo lo que las reglas permiten concluir ({conocidos} átomos). "
                 "Todas las reglas quedan satisfechas.")
        if res.libres:
            L.append("Sin restricción (pueden valer V o F): "
                     + ", ".join(nombrar(n) for n in res.libres) + ".")
    else:
        L.append(f"Se determinaron {conocidos} de {total} átomos.")
        L.append("Sin determinar: " + ", ".join(nombrar(n) for n in pend) + ".")
        pr = [i for i in res.reglas_pendientes
              if any(n in pend for n in reglas[i].atomos())]
        if pr:
            L.append("Reglas que siguen esperando información: "
                     + ", ".join(f"R{i}" for i in pr) + ".")
    if por_arbol:
        L.append("Razonando por casos (árbol) además se deduce: "
                 + ", ".join(f"{nombrar(n)} = {_vf(forzados[n])}" for n in por_arbol)
                 + ". El encadenamiento solo no llega a eso.")
    if res.omitidas:
        L.append("Reglas omitidas por ser demasiado grandes: "
                 + ", ".join(f"R{i}" for i in res.omitidas) + ".")
    return "\n".join(L)


def preguntas(res: ResultadoAdelante, bc, nombrar: Callable[[str], str],
              maximo: int = 1, forzados: Optional[Dict[str, bool]] = None,
              omitidas=()) -> List[dict]:
    """Átomos sin valor que aún importan, el más útil primero (de uno en uno).
    No se pregunta lo que el árbol ya deduce (forzados) ni lo que el usuario dejó en «No sé»."""
    forz = forzados or {}
    return [{"nombre": n, "letra": nombrar(n), "omitir": True,
             "texto": f"¿Es verdad que {bc.atomos[n].descripcion}?"}
            for n in res.pendientes if n not in forz and n not in omitidas][:maximo]


# ════════════════════════════════════════════════════════════════
#  ESCENARIOS PARA LOS «NO SÉ»
# ════════════════════════════════════════════════════════════════
MAX_PENDIENTES = 3          # más de 3 «No sé» (más de 8 escenarios): demasiadas ramas abiertas


def escenarios(bc, respuestas: Optional[Dict[str, bool]], omitidas, nombrar,
               forzados: Optional[Dict[str, bool]] = None, comprobar=None,
               maximo: int = MAX_PENDIENTES) -> str:
    """Tabla «si el dato que dijiste No sé fuera V / F, entonces se concluye…».
    Un «No sé» no cierra ramas ni se toma como Sí o No: cada combinación es un escenario.
    comprobar(dict) -> True (consistente) / False (todas las ramas se cierran) / None (no se sabe)."""
    forz = forzados or {}
    respuestas = dict(respuestas or {})
    base = encadenar_adelante(bc, respuestas)
    if base.conflicto is not None:
        return ""
    ya = [n for n in bc.atomos if n in omitidas and (n in base.valores or n in forz)]
    pend = [n for n in bc.atomos if n in omitidas and n not in base.valores and n not in forz]
    sep = "═" * 64
    L = ["", sep, "DATOS QUE DIJISTE «NO SÉ»", sep]
    if ya:
        L.append("Ya no hace falta responderlos, las reglas los deducen: "
                 + ", ".join(f"{nombrar(n)} = {_vf(base.valores.get(n, forz.get(n)))}" for n in ya) + ".")
    if not pend:
        return "\n".join(L) if ya else ""
    L.append("Sin responder: " + ", ".join(f"{nombrar(n)} «{bc.atomos[n].descripcion}»" for n in pend) + ".")
    if len(pend) > maximo:
        L += [f"Son {len(pend)} datos abiertos ({2 ** len(pend)} combinaciones): demasiadas ramas "
              f"abiertas, no se puede concluir.",
              "Responde algunos (botón «Volver a preguntar los No sé») para poder concluir."]
        return "\n".join(L)

    filas = []                                              # (etiqueta, [conclusiones] | None si imposible)
    for combo in product((True, False), repeat=len(pend)):
        asign = dict(zip(pend, combo))
        etiqueta = " y ".join(f"{nombrar(n)} = {_vf(v)}" for n, v in asign.items())
        r = encadenar_adelante(bc, {**respuestas, **asign})
        imposible = r.conflicto is not None
        if not imposible and comprobar is not None and comprobar({**respuestas, **asign}) is False:
            imposible = True
        if imposible:
            filas.append((etiqueta, asign, None))
            continue
        nuevas = [f"{nombrar(n)} = {_vf(v)} «{_desc(bc, n, v)}»" for n, v in r.valores.items()
                  if n not in base.valores and n not in asign]
        filas.append((etiqueta, asign, nuevas))

    ancho = max(len(f[0]) for f in filas)
    L += ["", f"  {'Si…':<{ancho}}  Entonces se concluye", f"  {'─' * ancho}  {'─' * 40}"]
    for etiqueta, _a, nuevas in filas:
        if nuevas is None:
            L.append(f"  {etiqueta:<{ancho}}  ✕ imposible: contradice las reglas")
        elif not nuevas:
            L.append(f"  {etiqueta:<{ancho}}  (nada nuevo)")
        else:
            L.append(f"  {etiqueta:<{ancho}}  {nuevas[0]}")
            L += [f"  {'':<{ancho}}  {x}" for x in nuevas[1:]]
    posibles = [f for f in filas if f[2] is not None]
    if len(posibles) == 1 and len(filas) > 1:
        L += ["", "Solo es posible: " + posibles[0][0] + ". Las reglas ya lo fuerzan, aunque no lo supieras."]
    elif not posibles:
        L += ["", "Ningún escenario es compatible con las reglas: revisa la base."]
    L += ["", "(Las conclusiones salen de encadenar hacia adelante en cada escenario.)"]
    return "\n".join(L)


def reporte_adelante(motor, respuestas: Optional[Dict[str, bool]] = None,
                     forzados: Optional[Dict[str, bool]] = None,
                     omitidas=(), comprobar=None):
    """Para la interfaz: (texto, preguntas). `motor` es un MotorInferencia."""
    res = encadenar_adelante(motor.bc, respuestas)
    texto = formatear(res, motor.bc, motor.nombrar, motor.formula_texto, forzados)
    if omitidas and res.conflicto is None:
        texto += escenarios(motor.bc, respuestas, set(omitidas), motor.nombrar, forzados, comprobar)
    return texto, preguntas(res, motor.bc, motor.nombrar, forzados=forzados, omitidas=set(omitidas))