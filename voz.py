"""voz.py — Etapa 1 de la interfaz de voz: del TEXTO DICTADO a órdenes para el motor.

Todavía no usa el micrófono: recibe el texto tal como lo entregaría un reconocedor de voz
(sin comas ni puntos, con muletillas, números dichos con letras…) y hace tres cosas:

  1. NORMALIZA el dictado: pasa a minúsculas, quita muletillas, convierte las palabras de
     puntuación («punto», «coma») y los números dichos («veintitrés» → 23) y unifica
     sinónimos (SINONIMOS) para que la misma idea dé siempre el mismo átomo.
  2. DIVIDE en oraciones: la palabra «punto» corta una regla de otra.
  3. RECONOCE EL COMANDO de cada oración (ver COMANDOS / AYUDA_VOZ).

No toca el motor: solo produce una lista de `Orden`. interfaz.py las ejecuta.
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from difflib import SequenceMatcher

from logica import Atomo, No, Y, O, Implica, SiiSolo, Binario, a_texto
from nlp import normalizar as _sin_acentos, ARTICULOS, literales
from Encadenamiento import negar_frase


# ════════════════════════════════════════════════════════════════
#  AJUSTES (edítalos con lo que el reconocedor se equivoque)
# ════════════════════════════════════════════════════════════════
# Palabra o frase dicha → como debe quedar escrita. Sirve para que «gimnasio» y «gym»
# sean el MISMO átomo. Se compara sin acentos ni mayúsculas.
SINONIMOS: Dict[str, str] = {
    "gimnasio": "gym",
    "gim": "gym",
    "bicicleta": "bici",
}

# Sonidos que se quitan en cualquier parte del dictado.
MULETILLAS = {"eh", "ehh", "em", "emm", "mm", "mmm", "hmm", "aja"}
# Palabras de relleno que solo se quitan al EMPEZAR una oración.
MULETILLAS_INICIO = [("pues",), ("bueno",), ("o", "sea"), ("a", "ver")]   # agrega ("este",) si te hace falta

# Puntuación dictada. La más larga primero.
PUNTUACION_DICTADA: List[Tuple[Tuple[str, ...], str]] = [
    (("punto", "y", "coma"), "."),
    (("punto", "y", "aparte"), "."),
    (("punto", "final"), "."),
    (("punto",), "."),
    (("coma",), ","),
    (("abre", "parentesis"), "("),
    (("cierra", "parentesis"), ")"),
]

# Comandos (sin acentos). Cada oración puede empezar con uno; se prueba el más largo primero.
#   tipo: agregar | consultar | atras | adelante
COMANDOS: List[Tuple[str, Tuple[str, ...]]] = [
    ("atras", ("encadenamiento", "hacia", "atras", "meta")),
    ("atras", ("encadenamiento", "hacia", "atras")),
    ("atras", ("hacia", "atras", "meta")),
    ("atras", ("hacia", "atras")),
    ("adelante", ("encadenamiento", "hacia", "adelante")),
    ("adelante", ("hacia", "adelante")),
    ("consultar", ("nueva", "consulta")),
    ("consultar", ("consultar",)),
    ("consultar", ("consulta",)),
    ("agregar", ("agrega", "la", "regla")),
    ("agregar", ("agrega", "el", "hecho")),
    ("agregar", ("nueva", "regla")),
    ("agregar", ("nuevo", "hecho")),
    ("agregar", ("agregar",)),
    ("agregar", ("agrega",)),
    ("agregar", ("regla",)),
    ("agregar", ("hecho",)),
]
COMANDOS.sort(key=lambda c: -len(c[1]))

AYUDA_VOZ = """COMANDOS DE VOZ
Cada oración empieza con un comando y
termina diciendo «punto».

• nueva regla … punto   (o: regla …)
• nuevo hecho … punto   (o: hecho …)
• sin comando: se toma como regla o hecho
• nueva consulta … punto   (o: consulta …)
• encadenamiento hacia atrás meta … punto
• encadenamiento hacia adelante punto

Ejemplos:
  nueva regla si es de día entonces voy a
  trabajar punto
  nueva consulta voy a trabajar punto
  encadenamiento hacia atrás meta voy a
  trabajar punto

Antes de ejecutar, «Interpretar» muestra
cómo se entendió cada oración y tú
confirmas con el botón «Confirmar y
ejecutar» (o «Cancelar»). Si una frase se
parece a un átomo que ya existe
(camina ≈ camino) pregunta con botones si
es lo mismo.

MICRÓFONO
Pulsa «🎤 Hablar» y dicta. Las comas y
puntos que ponga el reconocedor se
descartan: solo cuentan las palabras
«punto» (corta la oración) y «coma».
Mientras el sistema habla, el micrófono
se cierra solo.

PALABRAS DE CONTROL (dichas solas)
• «interpretar»: muestra cómo se entendió
  el dictado
• «confirmar y ejecutar»: ejecuta lo
  interpretado y apaga el micrófono (solo
  si hay algo que confirmar)
• «detener»: apaga el micrófono
• «borrar dictado»: vacía la caja

OTRAS PALABRAS
«coma» → ,   «abre paréntesis» y «cierra
paréntesis»   «punto y coma» = punto.
Se ignoran muletillas (eh, mmm, pues…) y
los números dichos con letras pasan a
cifras (veintitrés → 23)."""


# ════════════════════════════════════════════════════════════════
#  NORMALIZACIÓN
# ════════════════════════════════════════════════════════════════
_UNIDADES = {"cero": 0, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
             "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13,
             "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18,
             "diecinueve": 19, "veinte": 20, "veintiuno": 21, "veintiun": 21, "veintidos": 22,
             "veintitres": 23, "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26,
             "veintisiete": 27, "veintiocho": 28, "veintinueve": 29}
_DECENAS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60,
            "setenta": 70, "ochenta": 80, "noventa": 90}
_SUELTAS = {"uno": 1, "un": 1, "una": 1, **{k: v for k, v in _UNIDADES.items() if 2 <= v <= 9}}
# «uno», «un» y «una» solo cuentan después de una decena («treinta y uno»); solos son artículos.

_RE_TOKENS = re.compile(r"[^\s,.;()]+|[,.;()]")
_RE_BASURA = re.compile(r"[¿?¡!\"«»“”:]")
_PUNT = {",", ".", ";", "(", ")"}


def _n(tok: str) -> str:
    return _sin_acentos(tok)


def _coincide(norms: List[str], i: int, frase: Tuple[str, ...]) -> bool:
    return tuple(norms[i:i + len(frase)]) == frase


def _numero(norms: List[str], i: int) -> Optional[Tuple[int, int]]:
    """(valor, palabras usadas) si en i empieza un número dicho con letras."""
    w = norms[i]
    if w in _DECENAS:
        if i + 2 < len(norms) and norms[i + 1] == "y" and norms[i + 2] in _SUELTAS:
            return _DECENAS[w] + _SUELTAS[norms[i + 2]], 3
        return _DECENAS[w], 1
    if w in _UNIDADES:
        return _UNIDADES[w], 1
    return None


def normalizar_dictado(texto: str) -> Tuple[str, List[str]]:
    """Devuelve (texto normalizado, lista de cambios hechos). Las oraciones quedan
    separadas por « . »; los acentos se conservan (el motor ya compara sin acentos)."""
    cambios: List[str] = []
    t = _RE_BASURA.sub(" ", texto.lower().replace("\n", " . "))
    toks = _RE_TOKENS.findall(t)

    # 1) puntuación dictada
    norms = [_n(x) for x in toks]
    salida, i, puntos, comas = [], 0, 0, 0
    while i < len(toks):
        for frase, simbolo in PUNTUACION_DICTADA:
            if _coincide(norms, i, frase):
                salida.append(simbolo)
                puntos += simbolo == "."
                comas += simbolo == ","
                i += len(frase)
                break
        else:
            salida.append(toks[i])
            i += 1
    toks = salida
    if puntos:
        cambios.append(f"«punto» separa oraciones ({puntos})")
    if comas:
        cambios.append(f"«coma» → , ({comas})")

    # 2) muletillas
    norms = [_n(x) for x in toks]
    salida, quitadas, i, inicio = [], [], 0, True
    while i < len(toks):
        tk = toks[i]
        if tk in _PUNT:
            salida.append(tk)
            inicio = tk in {".", ";"}
            i += 1
            continue
        if norms[i] in MULETILLAS:
            quitadas.append(tk)
            i += 1
            continue
        if inicio:
            frase = next((f for f in MULETILLAS_INICIO
                          if _coincide(norms, i, f) and i + len(f) < len(toks)
                          and toks[i + len(f)] not in _PUNT), None)
            if frase:
                quitadas.append(" ".join(toks[i:i + len(frase)]))
                i += len(frase)
                continue
            inicio = False
        salida.append(tk)
        i += 1
    toks = salida
    if quitadas:
        cambios.append("muletillas quitadas: " + ", ".join(f"«{q}»" for q in quitadas))

    # 3) números dichos con letras → cifras
    norms = [_n(x) for x in toks]
    salida, i = [], 0
    while i < len(toks):
        r = _numero(norms, i) if toks[i] not in _PUNT else None
        if r:
            valor, usadas = r
            salida.append(str(valor))
            cambios.append(f"número «{' '.join(toks[i:i + usadas])}» → {valor}")
            i += usadas
        else:
            salida.append(toks[i])
            i += 1
    toks = salida

    # 4) sinónimos (frases de varias palabras incluidas, la más larga primero)
    reglas = sorted(((tuple(_n(k).split()), v) for k, v in SINONIMOS.items()),
                    key=lambda kv: -len(kv[0]))
    norms = [_n(x) for x in toks]
    salida, i = [], 0
    while i < len(toks):
        for origen, nuevo in reglas:
            if origen and _coincide(norms, i, origen):
                salida.append(nuevo)
                cambios.append(f"«{' '.join(toks[i:i + len(origen)])}» → «{nuevo}»")
                i += len(origen)
                break
        else:
            salida.append(toks[i])
            i += 1

    # 5) a texto: puntuación pegada, sin oraciones vacías
    txt = " ".join(salida)
    txt = re.sub(r"\s+([,.;)])", r"\1", txt)
    txt = re.sub(r"\(\s+", "(", txt)
    txt = re.sub(r"\s*[.;]\s*(?:[.;]\s*)*", " . ", txt)
    txt = re.sub(r"\s+", " ", txt).strip(" .")
    return txt, cambios


def dividir(texto_normalizado: str) -> List[str]:
    return [s.strip(" ,") for s in texto_normalizado.split(".") if s.strip(" ,")]


# ════════════════════════════════════════════════════════════════
#  COMANDOS
# ════════════════════════════════════════════════════════════════
@dataclass
class Orden:
    tipo: str                       # agregar | consultar | atras | adelante
    texto: str = ""                 # lo que sigue al comando
    oracion: str = ""               # la oración completa ya normalizada
    implicita: bool = False         # no traía comando: se tomó como regla o hecho
    avisos: List[str] = field(default_factory=list)
    # lo rellena analizar() (etapa 2)
    clase: str = ""                 # regla | hecho | consulta | meta
    lectura: str = ""               # cómo se entendió, en español
    formal: str = ""                # lo mismo con símbolos lógicos
    error: str = ""                 # por qué no se pudo interpretar


@dataclass
class Interpretacion:
    original: str
    normalizado: str
    cambios: List[str]
    ordenes: List[Orden]
    sugerencias: List[Tuple[str, str]] = field(default_factory=list)   # (dicho, ya existente)
    unidos: Dict[str, str] = field(default_factory=dict)               # lo que el usuario aceptó unir


def interpretar_oracion(oracion: str) -> Orden:
    palabras = oracion.split()
    norms = [_n(p.strip(",")) for p in palabras]
    for tipo, frase in COMANDOS:
        if _coincide(norms, 0, frase):
            resto = " ".join(palabras[len(frase):]).strip(" ,")
            o = Orden(tipo, resto, oracion)
            if tipo == "adelante" and resto:
                o.avisos.append(f"«{resto}» sobra: «hacia adelante» no lleva texto y se ignora.")
                o.texto = ""
            elif tipo != "adelante" and not resto:
                o.avisos.append("falta lo que viene después del comando.")
            return o
    return Orden("agregar", oracion, oracion, implicita=True)


def _unir(texto: str, unir: Dict[str, str]) -> str:
    for usado, existente in unir.items():
        if usado and existente:
            texto = re.sub(r"(?<!\w)" + re.escape(usado) + r"(?!\w)", existente, texto, flags=re.I)
    return texto


def interpretar(dictado: str, unir: Optional[Dict[str, str]] = None) -> Interpretacion:
    """`unir`: {frase dicha: frase de un átomo que ya existe} que el usuario aceptó."""
    norm, cambios = normalizar_dictado(dictado)
    unir = {k: v for k, v in (unir or {}).items() if k and v}
    if unir:
        norm = _unir(norm, unir)
        cambios.append("unidos con átomos existentes: "
                       + ", ".join(f"«{k}» → «{v}»" for k, v in unir.items()))
    return Interpretacion(dictado, norm, cambios,
                          [interpretar_oracion(s) for s in dividir(norm)], unidos=unir)


# ════════════════════════════════════════════════════════════════
#  ETAPA 2 · ENTENDER: leer en español lo que se entendió y detectar átomos parecidos
# ════════════════════════════════════════════════════════════════
_PREC = {SiiSolo: 0, Implica: 1, O: 2, Y: 3}


def leer(f, desc) -> str:
    """La fórmula en español natural. desc(nombre_atomo) → su frase."""
    if isinstance(f, Atomo):
        return desc(f.nombre)
    if isinstance(f, No):
        h = f.hijo
        return negar_frase(desc(h.nombre)) if isinstance(h, Atomo) \
            else "no es cierto que (" + leer(h, desc) + ")"
    p = _PREC[type(f)]

    def op(x, mismo_ok):
        t = leer(x, desc)
        if isinstance(x, Binario):
            q = _PREC[type(x)]
            if q < p or (q == p and not (mismo_ok and type(x) is type(f))) or isinstance(x, (Implica, SiiSolo)):
                return "(" + t + ")"
        return t

    if isinstance(f, Implica):
        return f"si {op(f.izq, False)}, entonces {op(f.der, False)}"
    if isinstance(f, SiiSolo):
        return f"{op(f.izq, False)} si y solo si {op(f.der, False)}"
    palabra = "y" if isinstance(f, Y) else "o"
    return f"{op(f.izq, True)} {palabra} {op(f.der, True)}"


def _parsear(texto: str):
    """(fórmula, base de usar y tirar, error)."""
    from logica import BaseConocimiento
    from nlp import oracion_a_formula, ErrorSintaxis
    bc = BaseConocimiento()
    try:
        return oracion_a_formula(texto.strip(" ¿?."), bc), bc, None
    except ErrorSintaxis as e:
        return None, bc, str(e)


def _clave(frase: str) -> str:
    return " ".join(w for w in _sin_acentos(frase).split() if w not in ARTICULOS)


UMBRAL_PARECIDO = 0.8


def _parecido(frase: str, conocidos: Dict[str, str]) -> Optional[str]:
    k = _clave(frase)
    if len(k) < 4:
        return None
    mejor, r_mejor = None, UMBRAL_PARECIDO
    for desc in conocidos.values():
        k2 = _clave(desc)
        if k2 == k:
            continue
        r = SequenceMatcher(None, k, k2).ratio()
        if r >= r_mejor:
            mejor, r_mejor = desc, r
    return mejor


def analizar(inter: Interpretacion, bc_real=None) -> Interpretacion:
    """Rellena en cada orden cómo se entendió (o por qué no) y busca átomos escritos
    casi igual que otros que ya existen en la base o en este mismo dictado."""
    conocidos: Dict[str, str] = {}
    if bc_real is not None:
        conocidos.update({n: at.descripcion for n, at in bc_real.atomos.items()})
    sugerencias: Dict[str, str] = {}
    for o in inter.ordenes:
        if o.tipo == "adelante":
            o.clase = "adelante"
            continue
        if not o.texto:
            continue
        f, bc, err = _parsear(o.texto)
        if err:
            o.error = err
            continue
        desc = lambda n, bc=bc: bc.atomos[n].descripcion if n in bc.atomos else n
        o.lectura = leer(f, desc)
        o.formal = a_texto(f, lambda n: "«" + desc(n) + "»")
        o.clase = {"agregar": "hecho" if literales(f) is not None else "regla",
                   "consultar": "consulta", "atras": "meta"}[o.tipo]
        for n, at in bc.atomos.items():
            if n in conocidos:
                continue
            if at.descripcion not in sugerencias:
                par = _parecido(at.descripcion, conocidos)
                if par:
                    sugerencias[at.descripcion] = par
                    continue
            if o.tipo != "agregar" and at.descripcion not in sugerencias:
                o.avisos.append(f"«{at.descripcion}» no aparece en la base de conocimiento.")
        if o.tipo == "agregar":
            conocidos.update({n: at.descripcion for n, at in bc.atomos.items()})
    inter.sugerencias = list(sugerencias.items())
    return inter


# ════════════════════════════════════════════════════════════════
#  PRESENTACIÓN (lo que ve el usuario antes de confirmar)
# ════════════════════════════════════════════════════════════════
_ROTULO = {"regla": "REGLA", "hecho": "HECHO", "consulta": "CONSULTA", "meta": "META · HACIA ATRÁS",
           "adelante": "HACIA ADELANTE", "": "ORACIÓN"}


def validas(inter: Interpretacion) -> int:
    return sum(1 for o in inter.ordenes if o.tipo == "adelante" or (o.texto and not o.error))


def describir(inter: Interpretacion) -> str:
    sep = "═" * 64
    L = [sep, "ASÍ ENTENDÍ EL DICTADO", sep]
    if not inter.ordenes:
        return "\n".join(L + ["(no se encontró ninguna oración: recuerda decir «punto» al terminar cada una)",
                              "", AYUDA_VOZ])
    L.append(f"Texto normalizado: {inter.normalizado}")
    if inter.cambios:
        L.append("Cambios: " + "; ".join(inter.cambios))
    L.append("")
    for k, o in enumerate(inter.ordenes, start=1):
        L.append(f"{k}. {_ROTULO.get(o.clase or ('adelante' if o.tipo == 'adelante' else ''), 'ORACIÓN')}"
                 + ("  (sin comando)" if o.implicita else ""))
        if o.error:
            L.append(f"     dijiste: {o.texto}")
            L.append(f"     ✕ No entendí esta oración: {o.error}")
            L.append("     Corrígela y vuelve a interpretar; esta se omitirá.")
        elif o.lectura:
            lectura = o.lectura[0].upper() + o.lectura[1:]
            L.append(f"     Entendí: {lectura}.")
            if o.formal and o.formal != o.lectura:
                L.append(f"     En lógica: {o.formal}")
        for av in o.avisos:
            L.append(f"     ⚠ {av}")
    if inter.sugerencias:
        L += ["", "ÁTOMOS PARECIDOS (elige abajo si son lo mismo):"]
        L += [f"  «{u}»  ≈  «{e}»" for u, e in inter.sugerencias]
    n = validas(inter)
    if n:
        L += ["", f"Si es correcto, pulsa «Confirmar y ejecutar». ({n} orden(es) válidas"
                  + (f", {len(inter.ordenes) - n} se omitirán" if n < len(inter.ordenes) else "") + ".)"]
    else:
        L += ["", "No hay nada que ejecutar: corrige el dictado."]
    return "\n".join(L)