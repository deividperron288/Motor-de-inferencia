"""
verificador.py — Verificador rápido (árbol de asignaciones con propagación).
  Respaldo para bases MUY grandes donde el árbol semántico por expansión
  (arbol_semantico.py) se vuelve demasiado grande para dibujarlo.

IDEA
  Un árbol semántico explora sistemáticamente las asignaciones V/F de los
  átomos. Cada nivel decide el valor de un átomo y cada nodo representa una
  INTERPRETACIÓN PARCIAL (el camino desde la raíz).

        raíz  (hechos ya fijados)
        ├── p = V
        │   ├── q = V  ✓ modelo
        │   └── q = F  ✗ cerrado: falla R3
        └── p = F ...

  Tipos de nodo:
    ✗ CERRADO : la interpretación parcial ya hace FALSA alguna regla.
                No hace falta seguir esa rama (poda).
    ✓ MODELO  : TODAS las reglas ya son verdaderas. Los átomos que falten
                pueden valer V o F (átomos libres).
    abierto   : todavía hay reglas indeterminadas → se ramifica.

  Gracias a evaluar_parcial() se detecta un fallo en cuanto aparece, sin
  esperar a asignar todos los átomos. Por eso es mucho más eficiente que la
  tabla de verdad completa (2^n filas).

MEJORAS PARA BASES GRANDES (~8000 reglas)
  1. Orden de ramificación: primero los átomos que aparecen en más reglas.
  2. Índice átomo → reglas: tras asignar un átomo solo se revisan SUS reglas.
  3. Propagación de valores forzados (opcional): si en una regla indeterminada
     queda UN solo átomo libre y uno de sus valores la haría falsa, el átomo
     queda forzado al otro valor sin ramificar (se marca «⇐ R#»).
  4. Las reglas ya satisfechas se recuerdan y no se vuelven a evaluar.

RESULTADOS
  - modelos encontrados (interpretaciones que cumplen toda la base)
  - consistencia de la base (¿existe al menos un modelo?)
  - consecuencias: átomos con el MISMO valor en todos los modelos
"""

from __future__ import annotations
import sys
from typing import Dict, List, Optional, Tuple

from logica import BaseConocimiento, Regla


# ════════════════════════════════════════════════════════════════
#  NODO
# ════════════════════════════════════════════════════════════════
class Nodo:
    """Un nodo del árbol = asignar un valor a un átomo."""
    __slots__ = ("id", "atomo", "valor", "motivo", "regla_motivo",
                 "padre", "hijos", "estado", "regla_cierre", "libres")

    def __init__(self, id: int, atomo: Optional[str] = None,
                 valor: Optional[bool] = None, motivo: str = "decision",
                 regla_motivo: Optional[Regla] = None,
                 padre: Optional["Nodo"] = None):
        self.id = id
        self.atomo = atomo
        self.valor = valor
        self.motivo = motivo              # 'raiz' | 'hecho' | 'decision' | 'forzado'
        self.regla_motivo = regla_motivo  # regla que forzó el valor
        self.padre = padre
        self.hijos: List[Nodo] = []
        self.estado = "abierto"           # 'abierto' | 'cerrado' | 'modelo' | 'sin_explorar'
        self.regla_cierre: Optional[Regla] = None
        self.libres = 0                   # átomos sin asignar en un nodo modelo

    def etiqueta(self) -> str:
        if self.atomo is None:
            return "● raíz"
        v = "V" if self.valor else "F"
        if self.motivo == "hecho":
            return f"hecho: {self.atomo} = {v}"
        if self.motivo == "forzado":
            return f"{self.atomo} = {v}  ⇐ R{self.regla_motivo.id}"
        return f"{self.atomo} = {v}"

    def estado_texto(self) -> str:
        if self.estado == "cerrado":
            return f"✗ cerrado: falla R{self.regla_cierre.id}  ({self.regla_cierre.formula})"
        if self.estado == "modelo":
            extra = f"  ({self.libres} átomos libres)" if self.libres else ""
            return f"✓ MODELO{extra}"
        if self.estado == "sin_explorar":
            return "… sin explorar (límite alcanzado)"
        return ""

    def camino(self) -> List["Nodo"]:
        """Nodos desde la raíz hasta este."""
        nodos, n = [], self
        while n is not None:
            nodos.append(n)
            n = n.padre
        return nodos[::-1]


# ════════════════════════════════════════════════════════════════
#  ÁRBOL SEMÁNTICO
# ════════════════════════════════════════════════════════════════
class VerificadorRapido:
    def __init__(self, bc: BaseConocimiento, propagar: bool = True,
                 max_nodos: int = 200_000, max_modelos: Optional[int] = None):
        """
        propagar    : usa valores forzados (recomendado con muchas reglas).
                      Con False se obtiene el árbol semántico «clásico».
        max_nodos   : límite de seguridad para no explotar la memoria.
        max_modelos : detenerse al hallar N modelos (1 = solo ver consistencia).
        """
        self.bc = bc
        self.propagar = propagar
        self.max_nodos = max_nodos
        self.max_modelos = max_modelos

        self.modelo: Dict[str, bool] = {}       # interpretación parcial actual
        self.satisfechas: set = set()            # ids de reglas ya verdaderas
        self.raiz: Optional[Nodo] = None
        self.n_nodos = 0
        self.n_cerrados = 0
        self.hojas_modelo: List[Tuple[Nodo, Dict[str, bool]]] = []
        self.truncado = False

        # Heurística: ramificar primero por los átomos más usados
        self.orden = sorted(bc.atomos, key=lambda n: -len(bc.reglas_con(n)))

    # ---------------- construcción ----------------
    def construir(self) -> "VerificadorRapido":
        sys.setrecursionlimit(max(sys.getrecursionlimit(), 4 * len(self.bc.atomos) + 1000))
        self.raiz = self._nuevo_nodo(motivo="raiz")
        nodo, iniciales = self.raiz, []
        for nombre, valor in self.bc.hechos.items():      # los hechos van primero
            nodo = self._nuevo_nodo(nombre, valor, "hecho", padre=nodo)
            self.modelo[nombre] = valor
            iniciales.append(nombre)
        self._explorar(nodo, iniciales)
        return self

    def _nuevo_nodo(self, atomo=None, valor=None, motivo="decision",
                    regla=None, padre=None) -> Nodo:
        self.n_nodos += 1
        n = Nodo(self.n_nodos, atomo, valor, motivo, regla, padre)
        if padre is not None:
            padre.hijos.append(n)
        return n

    def _limite(self) -> bool:
        if self.n_nodos >= self.max_nodos:
            return True
        return self.max_modelos is not None and len(self.hojas_modelo) >= self.max_modelos

    def _valor_forzado(self, regla: Regla):
        """Si a la regla le queda 1 átomo libre y un valor la hace falsa,
        devuelve (atomo, valor_obligado). Si ambos la hacen falsa: (atomo, None)."""
        libres = [a for a in regla.atomos() if a not in self.modelo]
        if len(libres) != 1:
            return None
        a = libres[0]
        self.modelo[a] = True
        con_v = regla.formula.evaluar_parcial(self.modelo)
        self.modelo[a] = False
        con_f = regla.formula.evaluar_parcial(self.modelo)
        del self.modelo[a]
        if con_v is False and con_f is False:
            return (a, None)
        if con_v is False:
            return (a, False)
        if con_f is False:
            return (a, True)
        return None

    def _explorar(self, nodo: Nodo, nuevos: List[str]):
        """Revisa las reglas afectadas por los átomos recién asignados,
        propaga valores forzados y, si hace falta, ramifica."""
        if self._limite():
            nodo.estado = "sin_explorar"
            self.truncado = True
            return

        deshacer: List[Tuple[str, object]] = []   # para restaurar al regresar
        try:
            pendientes = list(nuevos)
            while pendientes:
                atomo = pendientes.pop()
                for r in self.bc.reglas_con(atomo):
                    if r.id in self.satisfechas:
                        continue
                    v = r.formula.evaluar_parcial(self.modelo)
                    if v is True:
                        self.satisfechas.add(r.id)
                        deshacer.append(("regla", r.id))
                    elif v is False:
                        self._cerrar(nodo, r)
                        return
                    elif self.propagar:
                        forzado = self._valor_forzado(r)
                        if forzado is None:
                            continue
                        a, val = forzado
                        if val is None:                 # ningún valor la salva
                            self._cerrar(nodo, r)
                            return
                        nodo = self._nuevo_nodo(a, val, "forzado", r, padre=nodo)
                        self.modelo[a] = val
                        deshacer.append(("atomo", a))
                        pendientes.append(a)

            # ¿Ya se cumplen todas las reglas?
            if len(self.satisfechas) == len(self.bc.reglas):
                nodo.estado = "modelo"
                nodo.libres = len(self.bc.atomos) - len(self.modelo)
                self.hojas_modelo.append((nodo, dict(self.modelo)))
                return

            # Ramificar con el siguiente átomo útil
            siguiente = self._siguiente_atomo()
            for valor in (True, False):
                if self._limite():
                    self.truncado = True
                    break
                hijo = self._nuevo_nodo(siguiente, valor, "decision", padre=nodo)
                self.modelo[siguiente] = valor
                self._explorar(hijo, [siguiente])
                del self.modelo[siguiente]
        finally:
            for tipo, x in reversed(deshacer):
                if tipo == "atomo":
                    del self.modelo[x]
                else:
                    self.satisfechas.discard(x)

    def _cerrar(self, nodo: Nodo, regla: Regla):
        nodo.estado = "cerrado"
        nodo.regla_cierre = regla
        self.n_cerrados += 1

    def _siguiente_atomo(self) -> str:
        """Primer átomo (por frecuencia) sin asignar que aparezca en alguna
        regla todavía no satisfecha."""
        for a in self.orden:
            if a not in self.modelo and any(r.id not in self.satisfechas
                                            for r in self.bc.reglas_con(a)):
                return a
        raise RuntimeError("No quedan átomos por asignar")   # no debería ocurrir

    # ---------------- resultados ----------------
    @property
    def completo(self) -> bool:
        return not self.truncado and self.max_modelos is None

    def modelos(self) -> List[Dict[str, bool]]:
        """Modelos encontrados (los átomos ausentes son libres: V o F)."""
        return [m for _, m in self.hojas_modelo]

    def consistente(self) -> Optional[bool]:
        """True: hay modelo · False: no hay (base contradictoria) ·
        None: no se sabe (se alcanzó el límite sin hallar modelos)."""
        if self.hojas_modelo:
            return True
        return None if self.truncado else False

    def consecuencias(self) -> Dict[str, bool]:
        """Átomos que valen lo mismo en TODOS los modelos = consecuencias
        lógicas de la base. Solo es válido si el árbol está completo."""
        ms = self.modelos()
        if not ms:
            return {}
        comunes = {}
        for a in self.bc.atomos:
            vals = {m.get(a) for m in ms}
            if len(vals) == 1 and None not in vals:
                comunes[a] = vals.pop()
        return comunes

    def resumen(self) -> str:
        c = self.consistente()
        txt = {True: "CONSISTENTE", False: "INCONSISTENTE (sin modelos)",
               None: "indeterminada (límite alcanzado)"}[c]
        return (f"Árbol semántico: {self.n_nodos} nodos · {self.n_cerrados} ramas cerradas · "
                f"{len(self.hojas_modelo)} modelos · base {txt}"
                + ("  [árbol truncado]" if self.truncado else ""))

    # ---------------- visualización ----------------
    def imprimir(self, max_lineas: int = 300) -> str:
        """Árbol en texto. Las cadenas sin ramificación (hechos y valores
        forzados) se dibujan en línea recta con «│»."""
        lineas: List[str] = []
        if self.raiz is not None:
            self._imprimir(self.raiz, "", "", lineas, max_lineas)
        if len(lineas) >= max_lineas:
            lineas.append(f"... (salida recortada a {max_lineas} líneas)")
        return "\n".join(lineas)

    def _imprimir(self, nodo, conector, prefijo, lineas, max_lineas):
        if len(lineas) >= max_lineas:
            return
        lineas.append(prefijo + conector + nodo.etiqueta())
        cont = prefijo + ("    " if conector.startswith("└") else
                          "│   " if conector else "")
        while len(nodo.hijos) == 1 and len(lineas) < max_lineas:   # cadena recta
            nodo = nodo.hijos[0]
            lineas.append(cont + "│ " + nodo.etiqueta())
        if nodo.estado_texto():
            lineas.append(cont + "└ " + nodo.estado_texto())
        for i, h in enumerate(nodo.hijos):
            ultimo = i == len(nodo.hijos) - 1
            self._imprimir(h, "└── " if ultimo else "├── ", cont, lineas, max_lineas)

    def a_dot(self, max_nodos: int = 2000) -> str:
        """Exporta a Graphviz (pegar en https://dreampuf.github.io/GraphvizOnline)."""
        lineas = ["digraph ArbolSemantico {", '  node [shape=box, fontname="Arial"];']
        pila, n = [self.raiz], 0
        while pila and n < max_nodos:
            nodo = pila.pop()
            n += 1
            color = {"cerrado": "#f4b6b6", "modelo": "#b9e8b9",
                     "sin_explorar": "#dddddd"}.get(nodo.estado, "white")
            etiqueta = nodo.etiqueta().replace('"', "'")
            if nodo.estado in ("cerrado", "modelo"):
                etiqueta += "\\n" + nodo.estado_texto().replace('"', "'")
            lineas.append(f'  n{nodo.id} [label="{etiqueta}", style=filled, fillcolor="{color}"];')
            for h in nodo.hijos:
                lineas.append(f"  n{nodo.id} -> n{h.id};")
                pila.append(h)
        lineas.append("}")
        return "\n".join(lineas)
