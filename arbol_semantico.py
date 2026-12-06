"""
arbol_semantico.py — Árbol semántico (tableau) por expansión de fórmulas.

IDEA
  Se SUPONE que todas las reglas y hechos son verdaderos: van en la raíz.
  Luego cada fórmula compuesta se descompone con su regla de expansión
  hasta que en cada rama solo quedan letras o letras negadas (literales).

  REGLAS α (no ramifican: se agregan una debajo de otra en la misma rama)
      A ∧ B      →  A, B
      ¬(A ∨ B)   →  ¬A, ¬B
      ¬(A → B)   →  A, ¬B
      ¬¬A        →  A

  REGLAS β (ramifican: abren dos ramas)
      A ∨ B      →  A  |  B
      A → B      →  ¬A |  B
      A ↔ B      →  A, B  |  ¬A, ¬B
      ¬(A ∧ B)   →  ¬A |  ¬B
      ¬(A ↔ B)   →  A, ¬B |  ¬A, B

  - Al aplicar una fórmula, su resultado se escribe debajo de CADA rama
    abierta que pasa por ella, y la fórmula se marca con ✓.
  - Una rama se CIERRA (✕) si contiene una letra y su negación (p y ¬p).
  - Las ramas que terminan sin cerrarse son ABIERTAS: cada una da una
    asignación de valores (p = V, q = F, …) que hace verdaderas todas las reglas.
  - Si TODAS las ramas se cierran, la base es INCONSISTENTE.

ESTRATEGIA
  Primero se aplican las α (no ramifican) y después las β, para que el
  árbol quede lo más pequeño posible. El recorrido es en profundidad con
  una pila explícita (sin recursión), así soporta bases grandes.

  simplificar=True (para bases grandes): una fórmula que ya es verdadera con
  las letras de la rama no se expande (se marca «⊨»), y si ya es falsa la rama
  se cierra de inmediato. El resultado lógico es el mismo; el árbol es más chico.

  guia (para bases grandes): una asignación conocida que cumple la base.
  En cada bifurcación β se explora PRIMERO la rama compatible con la guía,
  así el recorrido llega directo a una rama abierta. Solo cambia el ORDEN
  de exploración, nunca qué ramas se cierran.
"""

from __future__ import annotations
from typing import Callable, Dict, List, Optional, Tuple

from logica import (BaseConocimiento, Formula, Atomo, No, Y, O, Implica,
                    SiiSolo, a_texto)


# ════════════════════════════════════════════════════════════════
#  REGLAS DE EXPANSIÓN
# ════════════════════════════════════════════════════════════════
def es_literal(f: Formula) -> bool:
    return isinstance(f, Atomo) or (isinstance(f, No) and isinstance(f.hijo, Atomo))


def literal(f: Formula) -> Tuple[str, bool]:
    """p → ('p', True) · ¬p → ('p', False)"""
    return (f.nombre, True) if isinstance(f, Atomo) else (f.hijo.nombre, False)


def regla_expansion(f: Formula):
    """Devuelve (tipo, nombre_regla, ramas). tipo es 'α' o 'β'.
    ramas es una lista de listas de fórmulas (α tiene una sola rama)."""
    if isinstance(f, Y):
        return "α", "∧", [[f.izq, f.der]]
    if isinstance(f, O):
        return "β", "∨", [[f.izq], [f.der]]
    if isinstance(f, Implica):
        return "β", "→", [[No(f.izq)], [f.der]]
    if isinstance(f, SiiSolo):
        return "β", "↔", [[f.izq, f.der], [No(f.izq), No(f.der)]]
    if isinstance(f, No):
        g = f.hijo
        if isinstance(g, No):
            return "α", "¬¬", [[g.hijo]]
        if isinstance(g, O):
            return "α", "¬∨", [[No(g.izq), No(g.der)]]
        if isinstance(g, Implica):
            return "α", "¬→", [[g.izq, No(g.der)]]
        if isinstance(g, Y):
            return "β", "¬∧", [[No(g.izq)], [No(g.der)]]
        if isinstance(g, SiiSolo):
            return "β", "¬↔", [[g.izq, No(g.der)], [No(g.izq), g.der]]
    raise ValueError(f"No hay regla de expansión para {f}")


# ════════════════════════════════════════════════════════════════
#  ESTRUCTURAS
# ════════════════════════════════════════════════════════════════
class Entrada:
    """Una fórmula escrita en un nodo del árbol."""
    __slots__ = ("num", "formula", "origen", "aplicada", "satisfecha")

    def __init__(self, num: int, formula: Formula, origen: str):
        self.num = num            # número de línea en el árbol: [1], [2] …
        self.formula = formula
        self.origen = origen      # 'R3', 'H1', 'C' o '→ [3]' (regla aplicada y de dónde)
        self.aplicada = False     # ✓ ya se expandió
        self.satisfecha = False   # ⊨ no hizo falta expandirla (modo simplificar)

    def marca(self) -> str:
        if self.aplicada:
            return " ✓"
        if self.satisfecha:
            return " ⊨"
        return ""

    def texto(self, nombrar) -> str:
        f = a_texto(self.formula, nombrar)
        if self.origen.startswith(("R", "H", "C", "¬C", "U")):
            return f"[{self.num}] {self.origen}: {f}{self.marca()}"
        return f"[{self.num}] {f}{self.marca()}   ({self.origen})"


class NodoT:
    """Nodo del árbol: un grupo de fórmulas agregadas en un mismo paso."""
    __slots__ = ("id", "entradas", "hijos", "padre", "estado", "cierre",
                 "nota", "literales")

    def __init__(self, id: int, entradas: List[Entrada], padre: Optional["NodoT"]):
        self.id = id
        self.entradas = entradas
        self.hijos: List[NodoT] = []
        self.padre = padre
        self.estado = "pendiente"   # 'interno' | 'cerrado' | 'abierto' | 'sin_expandir'
        self.cierre: Optional[str] = None      # átomo que causó el cierre (p y ¬p)
        self.nota = ""
        self.literales: Dict[str, bool] = {}   # solo en hojas abiertas


# Pila persistente (lista enlazada inmutable): cada rama comparte lo común
# sin copiar listas enormes.  None = vacía · (elemento, resto) = no vacía
def _push(pila, e):
    return (e, pila)


# ════════════════════════════════════════════════════════════════
#  ÁRBOL SEMÁNTICO
# ════════════════════════════════════════════════════════════════
class Tableau:
    def __init__(self, bc: BaseConocimiento,
                 extra: List[Tuple[Formula, str]] = (),
                 nombrar: Optional[Callable[[str], str]] = None,
                 simplificar: bool = False, max_nodos: int = 50_000,
                 guia: Optional[Dict[str, bool]] = None):
        """
        extra       : fórmulas adicionales en la raíz, p. ej. [(¬C, '¬C')]
                      para comprobar una consulta por refutación.
        nombrar     : traduce el nombre del átomo a su letra ('llueve' → 'p').
        simplificar : poda fórmulas ya satisfechas (bases grandes).
        max_nodos   : límite de seguridad.
        """
        self.bc = bc
        self.extra = list(extra)
        self.nombrar = nombrar or (lambda n: n)
        self.simplificar = simplificar
        self.max_nodos = max_nodos
        self.guia = guia

        self.raiz: Optional[NodoT] = None
        self.abiertas: List[NodoT] = []
        self.n_nodos = 0
        self.n_entradas = 0
        self.n_cerradas = 0
        self.truncado = False
        # Bitácora de pasos en el orden en que ocurren (para la animación):
        #   inicio · aplicar · satisfecha · cerrar · abrir · agregar
        self.pasos: List[dict] = []

    # ---------------- construcción ----------------
    def _entrada(self, f: Formula, origen: str) -> Entrada:
        self.n_entradas += 1
        return Entrada(self.n_entradas, f, origen)

    def _nodo(self, entradas: List[Entrada], padre: Optional[NodoT]) -> NodoT:
        self.n_nodos += 1
        n = NodoT(self.n_nodos, entradas, padre)
        if padre is not None:
            padre.hijos.append(n)
        return n

    def construir(self) -> "Tableau":
        entradas = [self._entrada(r.formula, f"R{r.id}") for r in self.bc.reglas]
        for k, (nombre, valor) in enumerate(self.bc.hechos.items(), start=1):
            a = self.bc.atomos[nombre]
            entradas.append(self._entrada(a if valor else No(a), f"H{k}"))
        entradas += [self._entrada(f, o) for f, o in self.extra]
        self.raiz = self._nodo(entradas, None)
        self.pasos.append({"t": "inicio", "nodo": self.raiz.id})
        self._ejecutar([(self.raiz, {}, None, None)])
        return self

    def extender(self, nuevas: List[Tuple[Formula, str]]) -> "Tableau":
        """Agrega fórmulas nuevas (un hecho o una regla) DEBAJO DE CADA RAMA
        ABIERTA y sigue expandiendo. Así el árbol existente se cierra o no."""
        tareas = []
        hojas, self.abiertas = self.abiertas, []
        for hoja in hojas:
            hoja.estado = "interno"
            hijo = self._nodo([self._entrada(f, o) for f, o in nuevas], hoja)
            tareas.append((hijo, dict(hoja.literales), None, None))
        self.pasos.append({"t": "agregar", "nodos": [t[0].id for t in tareas],
                           "origenes": [o for _, o in nuevas]})
        self._ejecutar(tareas[::-1])
        return self

    def _ejecutar(self, tareas):
        """Recorrido en profundidad con pila explícita."""
        while tareas:
            nodo, lits, alfas, betas = tareas.pop()
            if self.n_nodos >= self.max_nodos:
                nodo.estado = "sin_expandir"
                self.truncado = True
                continue
            self._rama(nodo, lits, alfas, betas, tareas)

    def _cerrar(self, nodo: NodoT, atomo: Optional[str], nota: str = ""):
        nodo.estado = "cerrado"
        nodo.cierre = atomo
        nodo.nota = nota
        self.n_cerradas += 1
        self.pasos.append({"t": "cerrar", "nodo": nodo.id})

    def _rama(self, nodo, lits, alfas, betas, tareas):
        """Desarrolla una rama hasta que se cierra, queda abierta o ramifica."""
        while True:
            # 1) Registrar las fórmulas del nodo: literales y pendientes
            pendientes = []
            for e in nodo.entradas:
                if es_literal(e.formula):
                    nombre, valor = literal(e.formula)
                    previo = lits.get(nombre)
                    if previo is not None and previo != valor:
                        self._cerrar(nodo, nombre)            # p y ¬p → ✕
                        return
                    lits[nombre] = valor
                else:
                    pendientes.append(e)
            for e in reversed(pendientes):                    # la primera queda arriba
                if regla_expansion(e.formula)[0] == "α":
                    alfas = _push(alfas, e)
                else:
                    betas = _push(betas, e)

            # 2) Elegir la siguiente fórmula: primero α, luego β
            while True:
                if alfas is not None:
                    e, alfas = alfas
                elif betas is not None:
                    e, betas = betas
                else:                                         # solo quedan literales
                    nodo.estado = "abierto"
                    nodo.literales = lits
                    self.abiertas.append(nodo)
                    self.pasos.append({"t": "abrir", "nodo": nodo.id})
                    return

                if self.simplificar:
                    v = e.formula.evaluar_parcial(lits)
                    if v is True:                             # ya se cumple: no ramificar
                        e.satisfecha = True
                        if len(self.pasos) < 5_000:            # en bases grandes no se anima
                            self.pasos.append({"t": "satisfecha", "e": e.num, "en": nodo.id})
                        continue
                    if v is False:
                        self._cerrar(nodo, None, f"[{e.num}] es falsa en esta rama")
                        return
                break

            # 3) Aplicar la regla de expansión
            tipo, nombre_regla, ramas = regla_expansion(e.formula)
            e.aplicada = True
            origen = f"{nombre_regla} de [{e.num}]"
            if tipo == "α":
                nodo.estado = "interno"
                hijo = self._nodo([self._entrada(f, origen) for f in ramas[0]], nodo)
                self.pasos.append({"t": "aplicar", "e": e.num, "en": nodo.id,
                                   "regla": nombre_regla, "tipo": tipo, "nuevos": [hijo.id]})
                nodo = hijo
                continue                                      # misma rama, sigue
            nodo.estado = "interno"
            if self.guia:                                     # primero la rama compatible
                ramas = sorted(ramas, key=lambda r: any(
                    f.evaluar_parcial(self.guia) is False for f in r))
            hijos = [self._nodo([self._entrada(f, origen) for f in r], nodo) for r in ramas]
            self.pasos.append({"t": "aplicar", "e": e.num, "en": nodo.id, "regla": nombre_regla,
                               "tipo": tipo, "nuevos": [h.id for h in hijos]})
            for h in reversed(hijos):
                tareas.append((h, dict(lits), alfas, betas))
            return

    # ---------------- resultados ----------------
    def consistente(self) -> Optional[bool]:
        """True: hay ramas abiertas · False: todas cerradas · None: árbol truncado sin abiertas."""
        if self.abiertas:
            return True
        return None if self.truncado else False

    def asignaciones(self) -> List[Dict[str, bool]]:
        """Ramas abiertas como asignaciones (sin repetir)."""
        vistas, salida = set(), []
        for hoja in self.abiertas:
            clave = tuple(sorted(hoja.literales.items()))
            if clave not in vistas:
                vistas.add(clave)
                salida.append(dict(hoja.literales))
        return salida

    def resumen(self) -> str:
        c = self.consistente()
        estado = {True: "hay ramas abiertas → la base es CONSISTENTE",
                  False: "TODAS las ramas se cerraron → la base es INCONSISTENTE",
                  None: "límite alcanzado sin ramas abiertas"}[c]
        return (f"{self.n_nodos} nodos · {len(self.abiertas)} ramas abiertas · "
                f"{self.n_cerradas} cerradas · {estado}"
                + ("  [árbol truncado]" if self.truncado else ""))

    # ---------------- texto ----------------
    def texto_estado(self, nodo: NodoT) -> str:
        if nodo.estado == "cerrado":
            if nodo.cierre:
                p = self.nombrar(nodo.cierre)
                return f"✕ CERRADA ({p} y ¬{p})"
            return f"✕ CERRADA ({nodo.nota})"
        if nodo.estado == "abierto":
            return "○ ABIERTA → " + self.asignacion_texto(nodo.literales)
        if nodo.estado == "sin_expandir":
            return "… sin expandir (límite de nodos)"
        return ""

    def asignacion_texto(self, lits: Dict[str, bool]) -> str:
        pares = sorted((self.nombrar(n), v) for n, v in lits.items())
        return ", ".join(f"{l} = {'V' if v else 'F'}" for l, v in pares)

    def imprimir(self, max_lineas: int = 400) -> str:
        lineas: List[str] = []
        if self.raiz:
            self._imprimir(self.raiz, "", "", lineas, max_lineas)
        if len(lineas) >= max_lineas:
            lineas.append(f"... (recortado a {max_lineas} líneas; usa la vista HTML)")
        return "\n".join(lineas)

    def _imprimir(self, nodo, conector, prefijo, lineas, max_lineas):
        if len(lineas) >= max_lineas:
            return
        cont = prefijo + ("    " if conector.startswith("└") else "│   " if conector else "")
        for i, e in enumerate(nodo.entradas):
            lineas.append((prefijo + conector if i == 0 else cont) + e.texto(self.nombrar))
        if not nodo.entradas:
            lineas.append(prefijo + conector + "(sin fórmulas)")
        while len(nodo.hijos) == 1 and len(lineas) < max_lineas:   # α: misma rama
            nodo = nodo.hijos[0]
            for e in nodo.entradas:
                lineas.append(cont + e.texto(self.nombrar))
        est = self.texto_estado(nodo)
        if est:
            lineas.append(cont + est)
        for i, h in enumerate(nodo.hijos):
            self._imprimir(h, "└── " if i == len(nodo.hijos) - 1 else "├── ",
                           cont, lineas, max_lineas)