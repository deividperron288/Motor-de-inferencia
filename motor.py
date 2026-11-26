"""
motor.py — MOTOR DE INFERENCIA LÓGICO (programa principal).

Une todos los módulos:
    nlp.py              texto en español → fórmulas (tokenizador + parser)
    construccion.py     poblado de la Base de Conocimientos
    arbol_semantico.py  árbol semántico (reglas α/β, cierre ✕, ramas abiertas)
    verificador.py      respaldo rápido para bases enormes
    visual.py           vista HTML del árbol

INFERENCIA
  1) Cierre: al agregar un hecho o regla, la fórmula nueva se escribe debajo
     de cada rama abierta del árbol y se sigue expandiendo. Las ramas que
     ahora contienen p y ¬p se cierran (✕).
  2) Inconsistencia: si TODAS las ramas se cierran, la base es contradictoria.
     Por defecto el hecho se rechaza y la base vuelve a su estado anterior.
  3) Resolución de consultas (por refutación): para saber si la base implica C
     se agrega ¬C a la raíz.
        - Si todas las ramas se cierran → C es VERDADERO (se deduce).
        - Si al agregar C se cierran todas → C es FALSO (se deduce ¬C).
        - Si en ambos casos quedan ramas abiertas → no se puede determinar.

USO
    python motor.py                  consola interactiva
    python motor.py reglas.txt       carga un archivo y abre la consola
    python motor.py reglas.txt --solo-reporte
    python motor.py reglas.txt --animar     abre la animación paso a paso
"""

from __future__ import annotations
import os
import sys
import webbrowser
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from logica import BaseConocimiento, Formula, No, a_texto
from nlp import oracion_a_formula, ErrorSintaxis
from construccion import poblar_base, Informe
from arbol_semantico import Tableau
from verificador import VerificadorRapido


_LETRAS = "pqrstuvwxyzabcdefghijklmno"


def letra_numero(i: int) -> str:
    """0→p, 1→q, … 25→o, 26→p1, 27→q1, …"""
    base = _LETRAS[i % len(_LETRAS)]
    vuelta = i // len(_LETRAS)
    return base if vuelta == 0 else f"{base}{vuelta}"


@dataclass
class Resultado:
    tipo: str                         # 'consistente' | 'inconsistente' | 'sin_cambios' | 'indeterminado'
    arbol: Optional[Tableau] = None
    informe: Optional[Informe] = None
    revertido: bool = False
    mensaje: str = ""


@dataclass
class Consulta:
    tipo: str                         # 'verdadero' | 'falso' | 'indeterminado' | 'error'
    formula: Optional[Formula] = None
    arbol: Optional[Tableau] = None   # árbol que demuestra la respuesta
    mensaje: str = ""


# ════════════════════════════════════════════════════════════════
#  MOTOR
# ════════════════════════════════════════════════════════════════
class MotorInferencia:
    REGLAS_PARA_SIMPLIFICAR = 60      # a partir de aquí el árbol se poda

    def __init__(self, max_nodos: int = 50_000, simplificar: Optional[bool] = None):
        self.bc = BaseConocimiento()
        self.max_nodos = max_nodos
        self._simplificar = simplificar
        self._letra_de: Dict[str, str] = {}
        self.arbol: Tableau = self._nuevo_arbol()     # árbol vacío: una rama abierta

    # ---------------- letras ----------------
    @property
    def simplificar(self) -> bool:
        if self._simplificar is not None:
            return self._simplificar
        return len(self.bc.reglas) > self.REGLAS_PARA_SIMPLIFICAR

    def _atomos_usados(self) -> set:
        usados = set(self.bc.hechos)
        for r in self.bc.reglas:
            usados |= r.atomos()
        return usados

    def _asignar_letras(self):
        """Cada átomo usado recibe una letra la primera vez que aparece
        y la conserva siempre."""
        usados = self._atomos_usados()
        for nombre in self.bc.atomos:                 # orden de aparición en el texto
            if nombre in usados and nombre not in self._letra_de:
                self._letra_de[nombre] = letra_numero(len(self._letra_de))

    def nombrar(self, nombre: str) -> str:
        return self._letra_de.get(nombre, nombre)

    def formula_texto(self, f: Formula) -> str:
        return a_texto(f, self.nombrar)

    # ---------------- árbol ----------------
    def _nuevo_arbol(self, extra=()) -> Tableau:
        guia = None
        if self.simplificar:              # base grande: buscar antes un modelo como guía
            guia = self._modelo_rapido([f for f, _ in extra])
        return Tableau(self.bc, extra, self.nombrar, self.simplificar,
                       self.max_nodos, guia).construir()

    def _modelo_rapido(self, extras: List[Formula] = ()) -> Optional[Dict[str, bool]]:
        """Un modelo de la base (+ fórmulas extra) con el verificador rápido, o None."""
        n_reglas, atomos_antes = len(self.bc.reglas), set(self.bc.atomos)
        for f in extras:
            self.bc.agregar_regla(f)
        try:
            v = VerificadorRapido(self.bc, max_modelos=1, max_nodos=2_000_000).construir()
            return v.modelos()[0] if v.modelos() else None
        finally:
            self._quitar_reglas_desde(n_reglas)
            for n in [n for n in self.bc.atomos if n not in atomos_antes]:
                del self.bc.atomos[n]

    def _consistencia(self, arbol: Tableau, extra: Optional[Formula] = None) -> Optional[bool]:
        """Veredicto del árbol; si se truncó, usa el verificador rápido."""
        c = arbol.consistente()
        if c is not None:
            return c
        n_reglas, atomos_antes = len(self.bc.reglas), set(self.bc.atomos)
        if extra is not None:
            self.bc.agregar_regla(extra)
        try:
            return VerificadorRapido(self.bc, max_modelos=1,
                                     max_nodos=2_000_000).construir().consistente()
        finally:
            self._quitar_reglas_desde(n_reglas)
            for n in [n for n in self.bc.atomos if n not in atomos_antes]:
                del self.bc.atomos[n]

    def _quitar_reglas_desde(self, n: int):
        quitadas = self.bc.reglas[n:]
        del self.bc.reglas[n:]
        for r in quitadas:
            for a in r.atomos():
                lista = self.bc.indice.get(a, [])
                lista[:] = [x for x in lista if x is not r]

    # ---------------- agregar conocimiento ----------------
    def agregar(self, texto: str, conservar_si_inconsistente: bool = False) -> Resultado:
        """Agrega reglas y/o hechos escritos en español y CIERRA el árbol:
        las fórmulas nuevas se desarrollan bajo cada rama abierta."""
        n_reglas = len(self.bc.reglas)
        hechos_antes = dict(self.bc.hechos)
        letras_antes = dict(self._letra_de)
        simplificaba = self.simplificar

        _, informe = poblar_base(texto, self.bc)
        self._asignar_letras()

        nuevas = [(r.formula, f"R{r.id}") for r in self.bc.reglas[n_reglas:]]
        k = len(hechos_antes)
        for nombre, valor in self.bc.hechos.items():
            if nombre not in hechos_antes:
                k += 1
                a = self.bc.atomos[nombre]
                nuevas.append((a if valor else No(a), f"H{k}"))

        if not nuevas:
            return Resultado("sin_cambios", self.arbol, informe,
                             mensaje="No se agregó nada nuevo (duplicado, tautología o error).")

        base_vacia = n_reglas == 0 and not hechos_antes
        if (base_vacia or self.arbol is None or self.arbol.truncado or self.simplificar
                or self.simplificar != simplificaba):
            self.arbol = self._nuevo_arbol()
        else:
            self.arbol.extender(nuevas)               # ← el árbol existente se cierra o no

        arbol = self.arbol
        c = self._consistencia(arbol)
        if c is False:
            msg = "TODAS las ramas se cerraron: la base de conocimiento se volvió INCONSISTENTE."
            if conservar_si_inconsistente:
                return Resultado("inconsistente", arbol, informe, mensaje=msg)
            # Rechazar lo nuevo y volver al estado anterior
            self._quitar_reglas_desde(n_reglas)
            self.bc.hechos = hechos_antes
            self._letra_de = letras_antes
            self.arbol = self._nuevo_arbol()
            return Resultado("inconsistente", arbol, informe, revertido=True,
                             mensaje=msg + " Se rechazó lo agregado; la base volvió a su estado anterior.")
        if c is None:
            return Resultado("indeterminado", arbol, informe,
                             mensaje="No se pudo decidir dentro del límite de nodos.")
        return Resultado("consistente", arbol, informe,
                         mensaje=f"La base sigue siendo CONSISTENTE: "
                                 f"{len(arbol.abiertas)} rama(s) abierta(s).")

    def cargar_archivo(self, ruta: str) -> Resultado:
        with open(ruta, encoding="utf-8") as fh:
            return self.agregar(fh.read(), conservar_si_inconsistente=True)

    def reiniciar(self):
        self.__init__(self.max_nodos, self._simplificar)

    # ---------------- consultas ----------------
    def consultar(self, texto: str) -> Consulta:
        """¿La base implica la oración? Se resuelve por refutación."""
        atomos_antes = set(self.bc.atomos)
        try:
            f = oracion_a_formula(texto.strip(" ¿?.\t"), self.bc)
        except ErrorSintaxis as e:
            return Consulta("error", mensaje=str(e))
        desconocidos = [n for n in self.bc.atomos if n not in atomos_antes]
        for n in desconocidos:                       # la consulta no modifica la base
            del self.bc.atomos[n]

        if self.arbol is not None and self._consistencia(self.arbol) is False:
            return Consulta("verdadero", f, self.arbol,
                            "La base es inconsistente: de una contradicción se deduce cualquier cosa.")

        t_neg = self._nuevo_arbol([(No(f), "¬C")])
        if not desconocidos and self._consistencia(t_neg, No(f)) is False:
            return Consulta("verdadero", f, t_neg,
                            "Al suponer ¬C todas las ramas se cierran: C se DEDUCE de la base.")
        t_pos = self._nuevo_arbol([(f, "C")])
        if not desconocidos and self._consistencia(t_pos, f) is False:
            return Consulta("falso", f, t_pos,
                            "Al suponer C todas las ramas se cierran: se DEDUCE ¬C (C es falso).")
        extra = (f" (no aparecen en la base: {', '.join(desconocidos)})" if desconocidos else "")
        return Consulta("indeterminado", f, t_pos,
                        "Hay ramas abiertas tanto con C como con ¬C: "
                        "con lo que se sabe no se puede determinar" + extra + ".")

    # ---------------- reportes ----------------
    def tabla_atomos(self) -> str:
        if not self._letra_de:
            return "(sin átomos)"
        filas = ["Letra  Significado", "─────  " + "─" * 40]
        for nombre, letra in self._letra_de.items():
            if nombre in self.bc.atomos:
                filas.append(f"{letra:<6} {self.bc.atomos[nombre].descripcion}")
        return "\n".join(filas)

    def reglas_texto(self) -> str:
        filas = [f"R{r.id}: {self.formula_texto(r.formula):<28} «{r.texto}»" for r in self.bc.reglas]
        for k, (nombre, valor) in enumerate(self.bc.hechos.items(), start=1):
            l = self.nombrar(nombre)
            desc = self.bc.atomos[nombre].descripcion
            filas.append(f"H{k}: {(l if valor else '¬' + l):<28} «{'' if valor else 'no '}{desc}»")
        return "\n".join(filas) or "(base vacía)"

    def ramas_texto(self, arbol: Optional[Tableau] = None) -> str:
        arbol = arbol or self.arbol
        if arbol is None:
            return "(sin árbol)"
        asign = arbol.asignaciones()
        if not asign:
            return ("Todas las ramas están cerradas: la base de conocimiento es INCONSISTENTE."
                    if arbol.consistente() is False else "No se encontraron ramas abiertas.")
        usados = [n for n in self._letra_de if n in self._atomos_usados()]
        filas = ["Condiciones en las que TODAS las reglas se cumplen (ramas abiertas):"]
        if arbol.truncado:
            filas.append("  (árbol recortado por tamaño: se listan las ramas abiertas encontradas)")
        for i, a in enumerate(asign[:50], start=1):
            libres = [self.nombrar(n) for n in usados if n not in a]
            txt = arbol.asignacion_texto(a)
            if libres:
                txt += f"   ({', '.join(libres)}: cualquier valor)"
            filas.append(f"  Rama {i}: {txt}")
        if len(asign) > 50:
            filas.append(f"  … y {len(asign) - 50} más")
        return "\n".join(filas)

    def reporte(self, max_lineas_arbol: int = 200) -> str:
        sep = "═" * 64
        partes = [sep, "TABLA DE ÁTOMOS", sep, self.tabla_atomos(), "",
                  sep, "BASE DE CONOCIMIENTO (se supone que todo es verdadero)", sep,
                  self.reglas_texto(), "",
                  sep, "ÁRBOL SEMÁNTICO", sep]
        if self.arbol:
            partes += [self.arbol.imprimir(max_lineas_arbol), "", self.arbol.resumen()]
        partes += ["", sep, "RESULTADO", sep, self.ramas_texto()]
        return "\n".join(partes)


# ════════════════════════════════════════════════════════════════
#  CONSOLA INTERACTIVA
# ════════════════════════════════════════════════════════════════
AYUDA = """
Escribe reglas o hechos en español (puedes poner varios separados por punto):
    Si es de día entonces voy a trabajar.
    Es de día.
Comandos:
    ? <oración>      consulta: ¿se deduce?          ej.  ? voy a trabajar
    :atomos          tabla de átomos (letra y significado)
    :reglas          reglas y hechos con su fórmula
    :arbol           árbol semántico actual
    :ramas           ramas abiertas (asignaciones)
    :reporte         todo lo anterior
    :html            abre el árbol completo en el navegador
    :animar          animación paso a paso del árbol (en bucle)
    :cargar <archivo>   carga reglas desde un .txt
    :reiniciar       vacía la base
    :ayuda   :salir
"""


def _abrir_html(motor: MotorInferencia, arbol: Optional[Tableau] = None,
                titulo: str = "Árbol semántico", detalle: str = ""):
    from visual import guardar_html
    ruta = os.path.abspath("arbol_semantico.html")
    guardar_html(motor, arbol or motor.arbol, ruta, titulo, detalle)
    print(f"Vista guardada en {ruta}")
    try:
        webbrowser.open("file://" + ruta)
    except Exception:
        pass


def _abrir_animacion(motor: MotorInferencia, arbol: Optional[Tableau] = None,
                     titulo: str = "Árbol semántico", detalle: str = ""):
    from animacion import guardar_animacion
    ruta = os.path.abspath("arbol_animado.html")
    guardar_animacion(motor, arbol or motor.arbol, ruta, titulo, detalle)
    print(f"Animación guardada en {ruta}")
    try:
        webbrowser.open("file://" + ruta)
    except Exception:
        pass


def consola(motor: MotorInferencia):
    print(AYUDA)
    ultimo_arbol, ultimo_titulo, ultimo_detalle = None, "Árbol semántico", ""
    while True:
        try:
            linea = input("» ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not linea:
            continue
        cmd, _, arg = linea.partition(" ")
        cmd = cmd.lower()

        if cmd in (":salir", ":q", "salir"):
            break
        elif cmd == ":ayuda":
            print(AYUDA)
        elif cmd == ":atomos":
            print(motor.tabla_atomos())
        elif cmd == ":reglas":
            print(motor.reglas_texto())
        elif cmd == ":arbol":
            print(motor.arbol.imprimir() if motor.arbol else "(vacío)")
            if motor.arbol:
                print(motor.arbol.resumen())
        elif cmd == ":ramas":
            print(motor.ramas_texto())
        elif cmd == ":reporte":
            print(motor.reporte())
        elif cmd == ":html":
            _abrir_html(motor, ultimo_arbol, ultimo_titulo, ultimo_detalle)
        elif cmd == ":animar":
            _abrir_animacion(motor, ultimo_arbol, ultimo_titulo, ultimo_detalle)
        elif cmd == ":cargar":
            try:
                r = motor.cargar_archivo(arg.strip().strip('"'))
                print(r.informe)
                print(motor.reporte())
                print("\n" + r.mensaje)
            except OSError as e:
                print(f"No se pudo abrir el archivo: {e}")
        elif cmd == ":reiniciar":
            motor.reiniciar()
            print("Base vacía.")
        elif linea.startswith("?"):
            c = motor.consultar(linea[1:])
            if c.tipo == "error":
                print("Error:", c.mensaje)
                continue
            print(f"Consulta C: {motor.formula_texto(c.formula)}")
            print(c.arbol.imprimir(120))
            print({"verdadero": "✔ VERDADERO", "falso": "✘ FALSO",
                   "indeterminado": "? INDETERMINADO"}[c.tipo], "—", c.mensaje)
            ultimo_arbol, ultimo_titulo = c.arbol, f"Consulta: {linea[1:].strip()}"
            ultimo_detalle = c.mensaje
        elif linea.startswith(":"):
            print("Comando desconocido. Escribe :ayuda")
        else:
            r = motor.agregar(linea)
            if r.informe and (r.informe.errores or r.informe.duplicadas
                              or r.informe.tautologias or r.informe.conflictos):
                print(r.informe)
            if r.arbol is not None and r.tipo != "sin_cambios":
                print(r.arbol.imprimir(120))
                print(r.arbol.resumen())
                if r.tipo == "consistente":
                    print(motor.ramas_texto())
            print(r.mensaje)
            # :html y :animar muestran el último árbol relevante
            if r.tipo == "inconsistente":
                ultimo_arbol, ultimo_titulo = r.arbol, "Base inconsistente"
                ultimo_detalle = r.mensaje
            elif r.tipo != "sin_cambios":
                ultimo_arbol, ultimo_titulo, ultimo_detalle = None, "Árbol semántico", ""


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")      # símbolos ¬ ∧ → ✓ ✕ en Windows
    except Exception:
        pass
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    motor = MotorInferencia()
    if args:
        r = motor.cargar_archivo(args[0])
        print(r.informe, "\n")
        print(motor.reporte())
        print("\n" + r.mensaje)
        if "--html" in sys.argv:
            _abrir_html(motor)
        if "--animar" in sys.argv:
            _abrir_animacion(motor)
        if "--solo-reporte" in sys.argv:
            return
    consola(motor)


if __name__ == "__main__":
    main()
