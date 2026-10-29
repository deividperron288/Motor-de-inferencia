"""
nlp.py — Procesamiento de lenguaje natural (español) → lógica proposicional.

Flujo:
    texto ──► separar oraciones ──► TOKENIZADOR ──► PARSER ──► Formula ──► BaseConocimiento
                                     (léxico)        (sintaxis)  (árbol)

1) TOKENIZADOR: parte la oración en tokens y reconoce los conectivos,
   incluidos los de varias palabras («sí y solo si», «no es cierto que»).
2) PARSER (descenso recursivo): arma el árbol respetando la precedencia
   (de menor a mayor fuerza):   ↔   <   →   <   ∨   <   ∧   <   ¬
   Las palabras que quedan entre conectivos forman un ÁTOMO.
3) Oraciones sin reglas (solo literales: «llueve», «no hay riego»,
   «llueve y hace frío») se guardan como HECHOS.

Formas que reconoce:
    si A entonces B   |  si A, B   |  cuando A, B   |  A entonces B
    B si A            |  B siempre que A             →  A → B
    A solo si B                                       →  A → B
    A sí y solo si B                                  →  A ↔ B
    A y B, A e B, A pero B                            →  A ∧ B
    A o B, A u B, A o bien B                          →  A ∨ B
    no A                                              →  ¬A
    no es cierto que A y B / es falso que A o B       →  ¬(A ∧ B) / ¬(A ∨ B)
    «el suelo no está mojado»                         →  ¬suelo_esta_mojado
    listas: «A, B y C»  /  «A, B o C»   ·   paréntesis: «no (A y B)»
"""

from __future__ import annotations
import re
import sys
import unicodedata
from dataclasses import dataclass
from typing import List, Optional, Tuple

from logica import BaseConocimiento, Formula, Atomo, No, Y, O, Implica, SiiSolo


# ════════════════════════════════════════════════════════════════
#  UTILIDADES
# ════════════════════════════════════════════════════════════════
def normalizar(palabra: str) -> str:
    """Minúsculas y sin acentos (conserva la ñ). 'Sí'→'si', 'Está'→'esta'."""
    salida = []
    for ch in palabra.lower():
        if ch == "ñ":
            salida.append(ch)
            continue
        for c in unicodedata.normalize("NFD", ch):
            if unicodedata.category(c) != "Mn":
                salida.append(c)
    return "".join(salida)


class ErrorSintaxis(Exception):
    pass


# ════════════════════════════════════════════════════════════════
#  1. TOKENIZADOR
# ════════════════════════════════════════════════════════════════
@dataclass
class Token:
    tipo: str     # SI, ENTONCES, SII, SOLO_SI, Y, O, NO, NO_TODO, COMA, LPAREN, RPAREN, PALABRA
    texto: str    # texto original (con acentos)
    norm: str     # texto normalizado

    def __repr__(self):
        return f"{self.tipo}({self.texto})" if self.tipo == "PALABRA" else self.tipo


# Conectivos en forma normalizada. Se prueban de la frase MÁS LARGA a la más
# corta para que «si y solo si» no se confunda con «si».
_FRASES = [
    (("si", "y", "solo", "si"), "SII"),
    (("si", "y", "solamente", "si"), "SII"),
    (("no", "es", "cierto", "que"), "NO_TODO"),
    (("no", "es", "verdad", "que"), "NO_TODO"),
    (("es", "falso", "que"), "NO_TODO"),
    (("siempre", "que"), "SI"),
    (("solo", "si"), "SOLO_SI"),
    (("o", "bien"), "O"),
    (("si",), "SI"),
    (("cuando",), "SI"),
    (("entonces",), "ENTONCES"),
    (("y",), "Y"), (("e",), "Y"), (("pero",), "Y"),
    (("o",), "O"), (("u",), "O"),
    (("no",), "NO"),
]
_FRASES.sort(key=lambda par: -len(par[0]))

_PUNTUACION = {",": "COMA", "(": "LPAREN", ")": "RPAREN"}
_RE_PALABRAS = re.compile(r"[(),]|[^\s(),]+")
_RE_BASURA = re.compile(r"[¿?¡!\"«»“”:]")


def tokenizar(oracion: str) -> List[Token]:
    """Convierte una oración en una lista de tokens."""
    crudas = _RE_PALABRAS.findall(_RE_BASURA.sub(" ", oracion))
    norms = [normalizar(w) for w in crudas]
    tokens: List[Token] = []
    i = 0
    while i < len(crudas):
        if norms[i] in _PUNTUACION:
            tokens.append(Token(_PUNTUACION[norms[i]], crudas[i], norms[i]))
            i += 1
            continue
        for frase, tipo in _FRASES:
            n = len(frase)
            if tuple(norms[i:i + n]) == frase:
                tokens.append(Token(tipo, " ".join(crudas[i:i + n]), " ".join(frase)))
                i += n
                break
        else:
            tokens.append(Token("PALABRA", crudas[i], norms[i]))
            i += 1
    # «si A, entonces B»: la coma antes de «entonces» sobra
    return [t for k, t in enumerate(tokens)
            if not (t.tipo == "COMA" and k + 1 < len(tokens)
                    and tokens[k + 1].tipo == "ENTONCES")]


# ════════════════════════════════════════════════════════════════
#  2. ÁTOMOS: de una frase a un nombre único
# ════════════════════════════════════════════════════════════════
ARTICULOS = {"el", "la", "los", "las", "lo", "un", "una", "unos", "unas"}


def nombre_atomo(palabras: List[Token]) -> str:
    """'El suelo está mojado' → 'suelo_esta_mojado' (sin artículos ni acentos)."""
    utiles = [t.norm for t in palabras if t.norm not in ARTICULOS] or [t.norm for t in palabras]
    limpias = [re.sub(r"[^\wñ]", "", w) for w in utiles]
    return "_".join(w for w in limpias if w)


# ════════════════════════════════════════════════════════════════
#  3. PARSER (descenso recursivo)
#
#   bicond   := cond ( SII cond )*
#   cond     := SI disy (ENTONCES|COMA) cond
#             | disy ENTONCES cond            (A entonces B)
#             | disy SI disy                  (B si A)
#             | disy SOLO_SI disy             (A solo si B)
#             | disy
#   disy     := conj ( (O | COMA-de-lista) conj )*
#   conj     := neg  ( (Y | COMA-de-lista) neg )*
#   neg      := NO neg | NO_TODO disy | primario
#               («no es cierto que A y B» niega TODO: ¬(A ∧ B))
#   primario := ( bicond ) | palabras        → Átomo (o ¬Átomo si hay «no» dentro)
# ════════════════════════════════════════════════════════════════
class Parser:
    def __init__(self, tokens: List[Token], bc: BaseConocimiento):
        self.t = tokens
        self.i = 0
        self.bc = bc
        self.en_antecedente = 0   # >0 mientras se lee la parte «si A …»

    # --- utilidades ---
    def ver(self, k: int = 0) -> str:
        j = self.i + k
        return self.t[j].tipo if j < len(self.t) else "FIN"

    def tomar(self, tipo: Optional[str] = None) -> Token:
        if tipo and self.ver() != tipo:
            encontrado = self.t[self.i].texto if self.i < len(self.t) else "fin de oración"
            raise ErrorSintaxis(f"se esperaba {tipo} y se encontró «{encontrado}»")
        tok = self.t[self.i]
        self.i += 1
        return tok

    def _coma_de_lista(self, conectivo: str) -> bool:
        """¿La coma actual separa elementos de una lista «A, B y C»?
        Lo es si más adelante (mismo nivel de paréntesis) aparece el
        conectivo antes de que termine la cláusula."""
        if self.ver() != "COMA":
            return False
        profundidad, hay_entonces_despues, vio_conectivo = 0, False, False
        for tok in self.t[self.i + 1:]:
            if tok.tipo == "LPAREN":
                profundidad += 1
            elif tok.tipo == "RPAREN":
                if profundidad == 0:
                    break
                profundidad -= 1
            elif profundidad == 0:
                if tok.tipo == "ENTONCES":
                    hay_entonces_despues = True
                    break
                if tok.tipo in ("SI", "SII", "SOLO_SI"):
                    break
                if conectivo == "Y" and tok.tipo == "O":
                    break
                if tok.tipo == conectivo:
                    vio_conectivo = True
        if not vio_conectivo:
            return False
        # En «si A, B y C» (sin entonces) la coma separa antecedente y consecuente
        return hay_entonces_despues if self.en_antecedente else True

    # --- reglas de la gramática ---
    def parsear(self) -> Formula:
        if not self.t:
            raise ErrorSintaxis("oración vacía")
        f = self.bicond()
        if self.ver() != "FIN":
            raise ErrorSintaxis(f"sobra texto desde «{self.t[self.i].texto}»")
        return f

    def bicond(self) -> Formula:
        f = self.cond()
        while self.ver() == "SII":
            self.tomar()
            f = SiiSolo(f, self.cond())
        return f

    def cond(self) -> Formula:
        if self.ver() == "SI":                       # si A entonces B
            self.tomar()
            self.en_antecedente += 1
            antecedente = self.disy()
            self.en_antecedente -= 1
            if self.ver() in ("ENTONCES", "COMA"):
                self.tomar()
            else:
                raise ErrorSintaxis("falta «entonces» o coma después de la condición")
            return Implica(antecedente, self.cond())

        f = self.disy()
        siguiente = self.ver()
        if siguiente == "ENTONCES":                  # A entonces B
            self.tomar()
            return Implica(f, self.cond())
        if siguiente == "SI":                        # B si A
            self.tomar()
            return Implica(self.disy(), f)
        if siguiente == "SOLO_SI":                   # A solo si B
            self.tomar()
            return Implica(f, self.disy())
        return f

    def disy(self) -> Formula:
        f = self.conj()
        while self.ver() == "O" or self._coma_de_lista("O"):
            self.tomar()
            f = O(f, self.conj())
        return f

    def conj(self) -> Formula:
        f = self.neg()
        while self.ver() == "Y" or self._coma_de_lista("Y"):
            self.tomar()
            f = Y(f, self.neg())
        return f

    def neg(self) -> Formula:
        if self.ver() == "NO_TODO":                  # «no es cierto que …»
            self.tomar()
            return No(self.disy())
        if self.ver() == "NO":
            self.tomar()
            return No(self.neg())
        return self.primario()

    def primario(self) -> Formula:
        if self.ver() == "LPAREN":
            self.tomar()
            f = self.bicond()
            self.tomar("RPAREN")
            return f
        palabras, negaciones = [], 0
        while self.ver() in ("PALABRA", "NO"):
            tok = self.tomar()
            if tok.tipo == "NO":
                negaciones += 1                      # «el suelo NO está mojado»
            else:
                palabras.append(tok)
        if not palabras:
            encontrado = self.t[self.i].texto if self.i < len(self.t) else "fin de oración"
            raise ErrorSintaxis(f"se esperaba una proposición y se encontró «{encontrado}»")
        nombre = nombre_atomo(palabras)
        descripcion = " ".join(t.texto for t in palabras)
        if palabras[0] is self.t[0]:                 # mayúscula de inicio de oración
            descripcion = descripcion[:1].lower() + descripcion[1:]
        atomo = self.bc.atomo(nombre, descripcion)
        return No(atomo) if negaciones % 2 else atomo


# ════════════════════════════════════════════════════════════════
#  4. HECHOS vs REGLAS
# ════════════════════════════════════════════════════════════════
def literales(f: Formula) -> Optional[List[Tuple[str, bool]]]:
    """Si f es un literal o una conjunción de literales, devuelve
    [(átomo, valor), ...]; si no, None (entonces es una regla)."""
    if isinstance(f, Atomo):
        return [(f.nombre, True)]
    if isinstance(f, No) and isinstance(f.hijo, Atomo):
        return [(f.hijo.nombre, False)]
    if isinstance(f, Y):
        a, b = literales(f.izq), literales(f.der)
        return a + b if a is not None and b is not None else None
    return None


# ════════════════════════════════════════════════════════════════
#  5. FUNCIONES PRINCIPALES
# ════════════════════════════════════════════════════════════════
@dataclass
class Resultado:
    linea: int
    oracion: str
    tipo: str                         # 'regla' | 'hecho' | 'error'
    formula: Optional[Formula] = None
    mensaje: str = ""

    def __str__(self):
        if self.tipo == "error":
            return f"[línea {self.linea}] ERROR: {self.mensaje}  «{self.oracion}»"
        return f"[línea {self.linea}] {self.tipo.upper()}: {self.formula}"


_RE_ORACIONES = re.compile(r"[.;]+")


def separar_oraciones(texto: str) -> List[Tuple[int, str]]:
    """Divide en oraciones (por punto, punto y coma o salto de línea)."""
    salida = []
    for n, linea in enumerate(texto.splitlines(), start=1):
        for o in _RE_ORACIONES.split(linea):
            o = o.strip()
            if o:
                salida.append((n, o))
    return salida


def oracion_a_formula(oracion: str, bc: BaseConocimiento) -> Formula:
    """Una oración → un árbol lógico (registra los átomos en la base)."""
    return Parser(tokenizar(oracion), bc).parsear()


def procesar_texto(texto: str, bc: Optional[BaseConocimiento] = None,
                   hechos_automaticos: bool = True
                   ) -> Tuple[BaseConocimiento, List[Resultado]]:
    """
    Procesa un texto completo en español y llena la Base de Conocimientos.
      - Las oraciones con conectivos de regla se guardan como Regla.
      - Las oraciones que solo afirman/niegan átomos se guardan como hechos
        (si hechos_automaticos=False, también se guardan como reglas).
      - Las oraciones con error NO detienen el proceso: se reportan.
    """
    bc = bc if bc is not None else BaseConocimiento()
    reporte: List[Resultado] = []
    for linea, oracion in separar_oraciones(texto):
        try:
            f = oracion_a_formula(oracion, bc)
        except ErrorSintaxis as e:
            reporte.append(Resultado(linea, oracion, "error", mensaje=str(e)))
            continue
        lits = literales(f) if hechos_automaticos else None
        if lits is not None:
            for nombre, valor in lits:
                bc.afirmar(nombre, valor)
            reporte.append(Resultado(linea, oracion, "hecho", f))
        else:
            bc.agregar_regla(f, oracion)
            reporte.append(Resultado(linea, oracion, "regla", f))
    return bc, reporte


def cargar_archivo(ruta: str, bc: Optional[BaseConocimiento] = None):
    with open(ruta, encoding="utf-8") as fh:
        return procesar_texto(fh.read(), bc)


# ════════════════════════════════════════════════════════════════
#  DEMO / USO DESDE CONSOLA:   python nlp.py reglas.txt
# ════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    if len(sys.argv) > 1:
        bc, rep = cargar_archivo(sys.argv[1])
        errores = [r for r in rep if r.tipo == "error"]
        print(bc)
        print(f"\n{len(rep)} oraciones · {len(bc.reglas)} reglas · "
              f"{len(bc.hechos)} hechos · {len(errores)} errores")
        for r in errores[:30]:
            print(r)
        sys.exit()

    texto = """
    Si llueve entonces el suelo está mojado.
    Si llueve, está nublado.
    El suelo está mojado sí y solo si llueve o hay riego.
    No es cierto que llueve y hay riego.
    Las plantas crecen si hay sol, hay agua y hay tierra fértil.
    Cuando hace frío, no hay sol.
    Hay agua solo si llueve o hay riego.
    Si el suelo no está mojado, las plantas no crecen.
    Hace calor o hace frío.
    El suelo está mojado. No está nublado.
    Si llueve entonces.
    """
    print("Tokens de ejemplo:")
    print(" ", tokenizar("Si llueve, el suelo no está mojado o hay riego"), "\n")

    bc, rep = procesar_texto(texto)
    for r in rep:
        print(r)
    print()
    print(bc)
    print("\nHechos:", bc.hechos)
    print("\nÁrbol de la regla 5:")
    print(bc.reglas[4].arbol())
    modelos = list(bc.modelos())
    print(f"\n{len(modelos)} modelos satisfacen la base. Primero:")
    print("  ", modelos[0] if modelos else "ninguno (base inconsistente)")
