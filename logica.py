"""
logica.py — Núcleo del motor de inferencia lógico.

Modelo: cada fórmula es un ÁRBOL (árbol semántico).
  - Las hojas son Átomos (proposiciones simples: verdaderas o falsas).
  - Los nodos internos son Conectivos: ¬, ∧, ∨, →, ↔.
  - Una Regla es una fórmula compuesta + el texto original en español.
  - La BaseConocimiento guarda átomos, reglas y hechos conocidos.

Se eligió orientación a objetos porque cada conectivo "sabe" evaluarse
a sí mismo (polimorfismo) y el árbol se recorre de forma natural.
"""

from __future__ import annotations
from itertools import product
from typing import Dict, Iterator, List, Optional


# ════════════════════════════════════════════════════════════════
#  FÓRMULA (clase base abstracta)
# ════════════════════════════════════════════════════════════════
class Formula:
    """Nodo de un árbol lógico. Todas las fórmulas heredan de aquí."""
    __slots__ = ()

    def evaluar(self, modelo: Dict[str, bool]) -> bool:
        """Devuelve el valor de verdad bajo un modelo {nombre_atomo: bool}."""
        raise NotImplementedError

    def evaluar_parcial(self, modelo: Dict[str, bool]) -> Optional[bool]:
        """Evaluación con lógica de 3 valores: True, False o None (aún no se sabe).
        Permite saber si una regla ya se cumple o ya falla aunque falten átomos.
        Es la base del árbol semántico."""
        raise NotImplementedError

    def atomos(self) -> frozenset:
        """Conjunto de nombres de átomos que aparecen en la fórmula."""
        raise NotImplementedError

    def hijos(self) -> tuple:
        return ()

    # --- Sobrecarga de operadores para construir fórmulas cómodamente ---
    #   ~p      → ¬p
    #   p & q   → p ∧ q
    #   p | q   → p ∨ q
    #   p >> q  → p → q
    #   p.sii(q)→ p ↔ q
    def __invert__(self):        return No(self)
    def __and__(self, otra):     return Y(self, otra)
    def __or__(self, otra):      return O(self, otra)
    def __rshift__(self, otra):  return Implica(self, otra)
    def sii(self, otra):         return SiiSolo(self, otra)

    # --- Visualización del árbol semántico ---
    def arbol(self, prefijo: str = "", ultimo: bool = True) -> str:
        rama = "└── " if ultimo else "├── "
        lineas = [prefijo + rama + self.etiqueta()]
        hijos = self.hijos()
        nuevo_prefijo = prefijo + ("    " if ultimo else "│   ")
        for i, h in enumerate(hijos):
            lineas.append(h.arbol(nuevo_prefijo, i == len(hijos) - 1))
        return "\n".join(lineas)

    def etiqueta(self) -> str:
        raise NotImplementedError


# ════════════════════════════════════════════════════════════════
#  ÁTOMO (proposición simple)
# ════════════════════════════════════════════════════════════════
class Atomo(Formula):
    """Proposición simple, p. ej. 'llueve'. Su valor viene del modelo."""
    __slots__ = ("nombre", "descripcion", "_atomos")

    def __init__(self, nombre: str, descripcion: str = ""):
        self.nombre = nombre
        self.descripcion = descripcion or nombre   # texto en español
        self._atomos = frozenset((nombre,))

    def evaluar(self, modelo):
        if self.nombre not in modelo:
            raise KeyError(f"El modelo no asigna valor al átomo '{self.nombre}'")
        return modelo[self.nombre]

    def evaluar_parcial(self, modelo):
        return modelo.get(self.nombre)          # None si no está asignado

    def atomos(self):
        return self._atomos

    def etiqueta(self):
        return self.nombre

    def __str__(self):  return self.nombre
    def __repr__(self): return f"Atomo({self.nombre!r})"
    def __eq__(self, o): return isinstance(o, Atomo) and o.nombre == self.nombre
    def __hash__(self):  return hash(("Atomo", self.nombre))


# ════════════════════════════════════════════════════════════════
#  CONECTIVOS
# ════════════════════════════════════════════════════════════════
class No(Formula):
    """Negación ¬A  («no»)."""
    __slots__ = ("hijo", "_atomos")
    SIMBOLO, TEXTO = "¬", "no"

    def __init__(self, hijo: Formula):
        self.hijo = hijo
        self._atomos = hijo.atomos()

    def evaluar(self, modelo):  return not self.hijo.evaluar(modelo)
    def evaluar_parcial(self, modelo):
        v = self.hijo.evaluar_parcial(modelo)
        return None if v is None else not v
    def atomos(self):           return self._atomos
    def hijos(self):            return (self.hijo,)
    def etiqueta(self):         return self.SIMBOLO
    def __str__(self):          return f"¬{_paren(self.hijo)}"
    def __eq__(self, o):        return type(o) is No and o.hijo == self.hijo
    def __hash__(self):         return hash(("No", self.hijo))


class Binario(Formula):
    """Base para los conectivos de dos operandos."""
    __slots__ = ("izq", "der", "_atomos")
    SIMBOLO = TEXTO = "?"

    def __init__(self, izq: Formula, der: Formula):
        self.izq, self.der = izq, der
        self._atomos = izq.atomos() | der.atomos()

    def operar(self, a: bool, b: bool) -> bool:
        raise NotImplementedError

    def evaluar(self, modelo):
        return self.operar(self.izq.evaluar(modelo), self.der.evaluar(modelo))

    def operar_parcial(self, a: Optional[bool], b: Optional[bool]) -> Optional[bool]:
        raise NotImplementedError

    def evaluar_parcial(self, modelo):
        return self.operar_parcial(self.izq.evaluar_parcial(modelo),
                                   self.der.evaluar_parcial(modelo))

    def atomos(self):   return self._atomos
    def hijos(self):    return (self.izq, self.der)
    def etiqueta(self): return self.SIMBOLO
    def __str__(self):  return f"{_paren(self.izq)} {self.SIMBOLO} {_paren(self.der)}"
    def __eq__(self, o):
        return type(o) is type(self) and o.izq == self.izq and o.der == self.der
    def __hash__(self): return hash((type(self).__name__, self.izq, self.der))


class Y(Binario):
    """Conjunción A ∧ B  («y»)."""
    __slots__ = ()
    SIMBOLO, TEXTO = "∧", "y"
    def operar(self, a, b): return a and b
    def operar_parcial(self, a, b):
        if a is False or b is False: return False      # basta un falso
        if a is True and b is True:  return True
        return None


class O(Binario):
    """Disyunción A ∨ B  («o»)."""
    __slots__ = ()
    SIMBOLO, TEXTO = "∨", "o"
    def operar(self, a, b): return a or b
    def operar_parcial(self, a, b):
        if a is True or b is True:   return True       # basta un verdadero
        if a is False and b is False: return False
        return None


class Implica(Binario):
    """Condicional A → B  («si… entonces»). Falsa solo si A=V y B=F."""
    __slots__ = ()
    SIMBOLO, TEXTO = "→", "si… entonces"
    def operar(self, a, b): return (not a) or b
    def operar_parcial(self, a, b):
        if a is False or b is True:  return True       # antecedente F o consecuente V
        if a is True and b is False: return False
        return None


class SiiSolo(Binario):
    """Bicondicional A ↔ B  («sí y solo si»). Verdadera si A y B coinciden."""
    __slots__ = ()
    SIMBOLO, TEXTO = "↔", "sí y solo si"
    def operar(self, a, b): return a == b
    def operar_parcial(self, a, b):
        return None if a is None or b is None else a == b


# Tabla de conectivos: útil para el parser de lenguaje natural
CONECTIVOS = {
    "no": No,
    "y": Y,
    "o": O,
    "si… entonces": Implica,
    "sí y solo si": SiiSolo,
}


def _paren(f: Formula) -> str:
    """Pone paréntesis solo a sub-fórmulas binarias."""
    return f"({f})" if isinstance(f, Binario) else str(f)


def a_texto(f: Formula, nombrar=None) -> str:
    """Fórmula bien formada como texto, usando un traductor de nombres
    (p. ej. 'llueve' → 'p'). Pone paréntesis en toda sub-fórmula binaria."""
    nombrar = nombrar or (lambda n: n)
    if isinstance(f, Atomo):
        return nombrar(f.nombre)

    def sub(g):
        t = a_texto(g, nombrar)
        return f"({t})" if isinstance(g, Binario) else t

    if isinstance(f, No):
        return "¬" + sub(f.hijo)
    return f"{sub(f.izq)} {f.SIMBOLO} {sub(f.der)}"


# ════════════════════════════════════════════════════════════════
#  REGLA
# ════════════════════════════════════════════════════════════════
class Regla:
    """Una regla de la base: fórmula lógica + su texto original en español."""
    __slots__ = ("id", "formula", "texto", "linea")

    def __init__(self, formula: Formula, texto: str = "", id: Optional[int] = None,
                 linea: Optional[int] = None):
        self.id = id
        self.formula = formula
        self.texto = texto
        self.linea = linea          # línea del archivo de origen (trazabilidad)

    # Si la regla es A → B, estos atajos sirven para encadenamiento
    @property
    def es_condicional(self) -> bool:
        return isinstance(self.formula, Implica)

    @property
    def antecedente(self) -> Optional[Formula]:
        return self.formula.izq if self.es_condicional else None

    @property
    def consecuente(self) -> Optional[Formula]:
        return self.formula.der if self.es_condicional else None

    def atomos(self):              return self.formula.atomos()
    def evaluar(self, modelo):     return self.formula.evaluar(modelo)
    def arbol(self) -> str:        return f"R{self.id}: {self.formula}\n{self.formula.arbol()}"

    def __str__(self):
        t = f'  «{self.texto}»' if self.texto else ""
        return f"R{self.id}: {self.formula}{t}"


# ════════════════════════════════════════════════════════════════
#  BASE DE CONOCIMIENTOS
# ════════════════════════════════════════════════════════════════
class BaseConocimiento:
    """
    Guarda:
      - atomos: diccionario nombre → Atomo (un único objeto por nombre)
      - reglas: lista de Regla
      - hechos: valores conocidos {nombre_atomo: bool}
      - indice: nombre_atomo → reglas donde aparece (búsqueda rápida
                con miles de reglas)
    """

    def __init__(self):
        self.atomos: Dict[str, Atomo] = {}
        self.reglas: List[Regla] = []
        self.hechos: Dict[str, bool] = {}
        self.indice: Dict[str, List[Regla]] = {}

    # --- Átomos ---
    def atomo(self, nombre: str, descripcion: str = "") -> Atomo:
        """Devuelve el átomo con ese nombre; lo crea si no existe."""
        a = self.atomos.get(nombre)
        if a is None:
            a = Atomo(nombre, descripcion)
            self.atomos[nombre] = a
        return a

    # --- Reglas ---
    def agregar_regla(self, formula: Formula, texto: str = "",
                      linea: Optional[int] = None) -> Regla:
        for nombre in formula.atomos():          # registra átomos nuevos
            self.atomo(nombre)
        r = Regla(formula, texto, id=len(self.reglas) + 1, linea=linea)
        self.reglas.append(r)
        for nombre in formula.atomos():          # actualiza el índice
            self.indice.setdefault(nombre, []).append(r)
        return r

    def reglas_con(self, nombre_atomo: str) -> List[Regla]:
        return self.indice.get(nombre_atomo, [])

    # --- Hechos ---
    def afirmar(self, nombre: str, valor: bool = True):
        self.atomo(nombre)
        self.hechos[nombre] = valor

    # --- Evaluación ---
    def satisface(self, modelo: Dict[str, bool]) -> bool:
        """¿El modelo hace verdaderas TODAS las reglas y respeta los hechos?"""
        if any(modelo.get(k) != v for k, v in self.hechos.items()):
            return False
        return all(r.evaluar(modelo) for r in self.reglas)

    def modelos(self, limite_atomos: int = 22) -> Iterator[Dict[str, bool]]:
        """
        Enumera los modelos (tabla de verdad) que satisfacen la base.
        Es exponencial (2^n): solo para bases pequeñas.
        """
        libres = [n for n in self.atomos if n not in self.hechos]
        if len(libres) > limite_atomos:
            raise ValueError(f"{len(libres)} átomos libres: 2^{len(libres)} "
                             f"combinaciones, demasiadas para tabla de verdad.")
        for valores in product((True, False), repeat=len(libres)):
            modelo = dict(self.hechos)
            modelo.update(zip(libres, valores))
            if self.satisface(modelo):
                yield modelo

    def __len__(self):  return len(self.reglas)

    def __str__(self):
        lineas = [f"Base de conocimientos: {len(self.atomos)} átomos, "
                  f"{len(self.reglas)} reglas, {len(self.hechos)} hechos"]
        lineas += [str(r) for r in self.reglas[:20]]
        if len(self.reglas) > 20:
            lineas.append(f"... ({len(self.reglas) - 20} más)")
        return "\n".join(lineas)


# ════════════════════════════════════════════════════════════════
#  DEMO
# ════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    bc = BaseConocimiento()
    llueve  = bc.atomo("llueve")
    nublado = bc.atomo("nublado")
    mojado  = bc.atomo("suelo_mojado")
    riego   = bc.atomo("riego")

    bc.agregar_regla(llueve >> mojado, "si llueve entonces el suelo está mojado")
    bc.agregar_regla(llueve >> nublado, "si llueve entonces está nublado")
    bc.agregar_regla(mojado.sii(llueve | riego),
                     "el suelo está mojado sí y solo si llueve o hay riego")
    bc.agregar_regla(~(llueve & riego), "no (llueve y hay riego)")

    print(bc, "\n")
    print(bc.reglas[2].arbol(), "\n")

    bc.afirmar("suelo_mojado", True)
    bc.afirmar("nublado", False)
    print("Modelos con suelo mojado y sin nubes:")
    for m in bc.modelos():
        print("  ", m)
