"""
construccion.py — Poblado de la Base de Conocimientos y árbol semántico inicial.

Flujo completo:

  texto ─► separar oraciones ─► tokenizar + parsear (nlp.py) ─► Formula
                                                                 │
                         ┌───────────────── CLASIFICAR ──────────┘
                         ▼
     ┌─ error de sintaxis ──────────► se reporta (línea + motivo)
     ├─ literal(es) «llueve», «no hay riego»
     │     ├─ contradice un hecho previo ─► CONFLICTO: se guarda como regla
     │     │                                para que el árbol la detecte (✕)
     │     └─ si no ─────────────────────► HECHO
     ├─ tautología (siempre V) ─────────► se descarta (no aporta información)
     ├─ duplicada (misma fórmula) ──────► se descarta
     ├─ contradicción (siempre F) ──────► se agrega, pero se avisa
     └─ contingente ────────────────────► REGLA (se indexa por átomo)

El árbol semántico y la inferencia están en arbol_semantico.py y motor.py.
"""

from __future__ import annotations
import sys
from dataclasses import dataclass, field
from itertools import product
from typing import List, Optional, Tuple

from logica import BaseConocimiento, Formula, No
from nlp import separar_oraciones, oracion_a_formula, literales, ErrorSintaxis


# ════════════════════════════════════════════════════════════════
#  CLASIFICACIÓN DE UNA FÓRMULA
# ════════════════════════════════════════════════════════════════
def clasificar(f: Formula, max_atomos: int = 12) -> str:
    """'tautologia' | 'contradiccion' | 'contingente'.
    Revisa la tabla de verdad de la regla SOLA (pocas variables, es barato)."""
    ats = sorted(f.atomos())
    if len(ats) > max_atomos:
        return "contingente"           # demasiado grande para revisarla aparte
    valores = {f.evaluar(dict(zip(ats, combo)))
               for combo in product((True, False), repeat=len(ats))}
    if valores == {True}:
        return "tautologia"
    if valores == {False}:
        return "contradiccion"
    return "contingente"


# ════════════════════════════════════════════════════════════════
#  INFORME DE POBLADO
# ════════════════════════════════════════════════════════════════
@dataclass
class Informe:
    oraciones: int = 0
    reglas: int = 0
    hechos: int = 0
    errores: List[Tuple[int, str, str]] = field(default_factory=list)
    conflictos: List[Tuple[int, str, str]] = field(default_factory=list)
    tautologias: List[Tuple[int, str]] = field(default_factory=list)
    duplicadas: List[Tuple[int, str]] = field(default_factory=list)
    contradicciones: List[Tuple[int, str]] = field(default_factory=list)

    def __str__(self):
        l = [f"Oraciones leídas: {self.oraciones}",
             f"  reglas agregadas : {self.reglas}",
             f"  hechos           : {self.hechos}",
             f"  duplicadas       : {len(self.duplicadas)}",
             f"  tautologías      : {len(self.tautologias)} (descartadas)",
             f"  contradicciones  : {len(self.contradicciones)}",
             f"  conflictos hecho : {len(self.conflictos)}",
             f"  errores          : {len(self.errores)}"]
        for n, o, m in self.errores[:15]:
            l.append(f"    [línea {n}] {m}: «{o}»")
        for n, a, o in self.conflictos[:15]:
            l.append(f"    [línea {n}] contradice un hecho previo sobre '{a}': «{o}»")
        for n, o in self.contradicciones[:15]:
            l.append(f"    [línea {n}] regla imposible de cumplir: «{o}»")
        return "\n".join(l)


# ════════════════════════════════════════════════════════════════
#  POBLADO
# ════════════════════════════════════════════════════════════════
def poblar_base(texto: str, bc: Optional[BaseConocimiento] = None
                ) -> Tuple[BaseConocimiento, Informe]:
    """Lee el texto en español y llena la Base de Conocimientos."""
    bc = bc if bc is not None else BaseConocimiento()
    vistas = {r.formula for r in bc.reglas}        # para detectar duplicados
    inf = Informe()

    for linea, oracion in separar_oraciones(texto):
        inf.oraciones += 1

        # 1) Lenguaje natural → árbol de la fórmula
        try:
            f = oracion_a_formula(oracion, bc)
        except ErrorSintaxis as e:
            inf.errores.append((linea, oracion, str(e)))
            continue

        # 2) ¿Es un hecho (literal o conjunción de literales)?
        lits = literales(f)
        if lits is not None:
            for nombre, valor in lits:
                previo = bc.hechos.get(nombre)
                if previo is not None and previo != valor:
                    inf.conflictos.append((linea, nombre, oracion))
                    lit = bc.atomos[nombre] if valor else No(bc.atomos[nombre])
                    bc.agregar_regla(lit, oracion, linea)      # el árbol la cerrará
                    inf.reglas += 1
                else:
                    bc.afirmar(nombre, valor)
            inf.hechos += 1
            continue

        # 3) Es una regla: clasificarla
        tipo = clasificar(f)
        if tipo == "tautologia":
            inf.tautologias.append((linea, oracion))
            continue
        if f in vistas:
            inf.duplicadas.append((linea, oracion))
            continue
        if tipo == "contradiccion":
            inf.contradicciones.append((linea, oracion))

        # 4) Agregar e indexar
        vistas.add(f)
        bc.agregar_regla(f, oracion, linea)
        inf.reglas += 1

    return bc, inf


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python construccion.py reglas.txt")
        sys.exit()
    with open(sys.argv[1], encoding="utf-8") as fh:
        bc, informe = poblar_base(fh.read())
    print(informe, "\n")
    print(bc)
