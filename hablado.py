"""hablado.py — Etapa 3: la explicación de una conclusión en español hablado.

Convierte lo que ya calculan los encadenamientos (cadena de reglas, pasos disparados, veredicto
del árbol) en frases naturales, sin símbolos (nada de →, ∧, R3 [...]) y pensadas para leerse en
voz alta. Cada función devuelve un dict {"corto": …, "detalle": …}:

    corto    el veredicto y la razón principal (lo que se lee por defecto)
    detalle  la explicación paso a paso (botón «Explicar con más detalle»)

No toca la base ni el motor: solo recibe resultados ya calculados.
"""

from __future__ import annotations
from typing import Dict, List, Optional, Tuple

from Encadenamiento import negar_frase
from Atras import OK, _cabezas

MAX_LISTA = 5          # cuántos elementos se nombran en una lista antes de decir «y N más»


# ════════════════════════════════════════════════════════════════
#  AYUDAS
# ════════════════════════════════════════════════════════════════
def _frase(bc, nombre: str, valor: bool = True) -> str:
    d = bc.atomos[nombre].descripcion if nombre in bc.atomos else nombre
    return d if valor else negar_frase(d)


def _lit(bc, lit) -> str:
    return _frase(bc, lit[0], lit[1])


def _y(items: List[str]) -> str:
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " y " + items[-1]


def _lista(items: List[str], maximo: int = MAX_LISTA) -> str:
    if len(items) <= maximo:
        return _y(items)
    return _y(items[:maximo]) + f", y {len(items) - maximo} más"


def _mayus(t: str) -> str:
    t = t.strip()
    return t[:1].upper() + t[1:] if t else t


def _oracion(t: str) -> str:
    t = t.strip().rstrip(".")
    return _mayus(t) + "." if t else ""


def _unir(*oraciones: str) -> str:
    return " ".join(o for o in oraciones if o)


def _texto_regla(bc, regla_id: int) -> str:
    r = next((x for x in bc.reglas if x.id == regla_id), None)
    t = (r.texto or "").strip().rstrip(".").strip() if r is not None else ""
    return t[:1].lower() + t[1:] if t else ""


def _origen(via: str, bc, lit) -> str:
    f = _lit(bc, lit)
    if via == "hecho":
        return f"es un hecho de la base que {f}"
    if via == "respuesta":
        return f"tú me dijiste que {f}"
    return f"el árbol semántico deduce, razonando por casos, que {f}"


# ════════════════════════════════════════════════════════════════
#  HACIA ATRÁS (y consulta con cadena)
# ════════════════════════════════════════════════════════════════
def _pasos(n, partida: list, pasos: list, vistos: set):
    """Misma recorrida que atras._cadena pero guardando datos, no texto."""
    if n.tipo != "lit":
        for h in n.hijos:
            if h.estado == OK:
                _pasos(h, partida, pasos, vistos)
        return
    if id(n) in vistos:
        return
    vistos.add(id(n))
    if n.via == "regla":
        for s in n.ganador.subs:
            _pasos(s, partida, pasos, vistos)
        pasos.append((n.ganador, n.lit))
    elif n.via in ("hecho", "respuesta", "arbol"):
        partida.append((n.via, n.lit))


def _paso(bc, it, lit) -> str:
    """«Como es de día, por la regla 1 se concluye que voy a trabajar»."""
    r = next((x for x in bc.reglas if x.id == it.regla_id), None)
    al_reves = r is not None and it.concluye not in _cabezas(r.formula)
    nec = [(m, not t) for m, t in it.clausula if (m, t) != it.concluye]
    regla = f"la regla {it.regla_id}" + (", usada al revés," if al_reves else "")
    regla = regla.replace(",,", ",")
    concl = _lit(bc, lit)
    if nec:
        return f"Como {_y([_lit(bc, l) for l in nec])}, por {regla} se concluye que {concl}"
    return f"{_mayus(regla.rstrip(','))} afirma directamente que {concl}"


def hablar_atras(res, bc, meta_texto: str, veredicto_arbol: Optional[str] = None,
                 n_omitidas: int = 0) -> Dict[str, str]:
    meta = meta_texto.strip().strip("¿?. ")
    if res.g is not None and res.g.tipo == "lit" and res.g.lit is not None:
        meta = _lit(bc, res.g.lit)                      # tal como la pidió el usuario

    if res.veredicto in ("probado", "refutado"):
        nodo = res.g if res.veredicto == "probado" else res.ng
        partida: list = []
        pasos: list = []
        _pasos(nodo, partida, pasos, set())
        cabeza = (f"Sí, es verdad que {meta}." if res.veredicto == "probado"
                  else f"No, es falso que {meta}.")
        if pasos:
            ultimo = _oracion(_paso(bc, *pasos[-1]))
            corto = _unir(cabeza, ultimo)
            if len(pasos) > 1:
                corto = _unir(corto, f"Llegué ahí en {len(pasos)} pasos; puedo explicarlos uno por uno.")
            partes = [cabeza]
            if partida:
                partes.append(_oracion("Parto de lo siguiente: "
                                       + "; ".join(dict.fromkeys(_origen(v, bc, l) for v, l in partida))))
            else:
                partes.append("No hace falta ningún dato: las reglas bastan.")
            for i, (it, lit) in enumerate(pasos, start=1):
                texto_regla = _texto_regla(bc, it.regla_id)
                extra = f" La regla dice: {texto_regla}." if texto_regla else ""
                partes.append(_oracion(f"Paso {i}. " + _paso(bc, it, lit)) + extra)
            partes.append(_oracion(f"Por lo tanto, "
                                   + (f"es verdad que {meta}" if res.veredicto == "probado"
                                      else f"es falso que {meta}")))
            return {"corto": corto, "detalle": _unir(*partes)}
        # sin pasos: ya se sabía o lo deduce el árbol
        if partida:
            razon = _oracion("Porque " + _origen(*partida[0]))
        else:
            razon = ""
        t = _unir(cabeza, razon)
        return {"corto": t, "detalle": t}

    if res.veredicto == "pregunta":
        h = res.hoja
        falta = f"Necesito saber si es verdad que {bc.atomos[h.atomo].descripcion}" if h is not None else ""
        t = _unir(_oracion(f"Todavía no puedo concluir si es verdad que {meta}"),
                  _oracion(falta), "Responde con los botones.")
        return {"corto": t, "detalle": t}

    # no demostrable
    base = _oracion(f"No puedo demostrar ni refutar que {meta} con las reglas y lo que sé")
    if veredicto_arbol == "verdadero":
        extra = _oracion("Aun así, razonando por casos, el árbol semántico muestra que es verdad. "
                         "No hay una cadena simple de reglas que lo explique")
    elif veredicto_arbol == "falso":
        extra = _oracion("Aun así, razonando por casos, el árbol semántico muestra que es falso. "
                         "No hay una cadena simple de reglas que lo explique")
    elif veredicto_arbol == "indeterminado":
        extra = _oracion("Con lo que se sabe, puede ser verdadero o falso")
    else:
        extra = ""
    om = (_oracion(f"Dijiste no sé en {n_omitidas} dato" + ("s" if n_omitidas != 1 else ""))
          if n_omitidas else "")
    t = _unir(base, extra, om)
    return {"corto": t, "detalle": t}


# ════════════════════════════════════════════════════════════════
#  CONSULTA (veredicto del árbol)
# ════════════════════════════════════════════════════════════════
def hablar_consulta(tipo: str, meta_texto: str, mensaje: str = "") -> Dict[str, str]:
    """Cuando no hay cadena de reglas que explique el veredicto del árbol."""
    meta = meta_texto.strip().strip("¿?. ")
    if "inconsistente" in mensaje.lower():
        t = _oracion("La base es inconsistente: las reglas y los hechos se contradicen, "
                     "así que de ahí se deduce cualquier cosa")
    elif tipo == "verdadero":
        t = _unir(_oracion(f"Sí, se deduce que {meta}"),
                  _oracion("No encontré una cadena simple de reglas, pero el árbol semántico lo demuestra: "
                           "al suponer lo contrario, todas las posibilidades se contradicen con la base"))
    elif tipo == "falso":
        t = _unir(_oracion(f"No, se deduce que es falso que {meta}"),
                  _oracion("No encontré una cadena simple de reglas, pero el árbol semántico lo demuestra: "
                           "al suponer que es verdad, todas las posibilidades se contradicen con la base"))
    else:
        t = _oracion(f"Con lo que se sabe no se puede determinar si es verdad que {meta}: "
                     "hay posibilidades en las que se cumple y otras en las que no")
    return {"corto": t, "detalle": t}


# ════════════════════════════════════════════════════════════════
#  HACIA ADELANTE
# ════════════════════════════════════════════════════════════════
def hablar_adelante(res, bc, forzados: Optional[Dict[str, bool]] = None) -> Dict[str, str]:
    forzados = forzados or {}
    reglas = {r.id: r for r in bc.reglas}
    if res.conflicto is not None:
        c = res.conflicto
        causas = _y([_frase(bc, n, v) for n, v in c.causas])
        t = _unir(_oracion("Encontré una contradicción: los hechos y respuestas no son compatibles con las reglas"),
                  _oracion(f"La regla {c.regla_id} no se puede cumplir cuando " + causas) if causas else "")
        return {"corto": t, "detalle": t}

    partida = [_frase(bc, n, v) for _et, n, v in res.iniciales]
    deducidas = [_frase(bc, p.atomo, p.valor) for p in res.pasos]
    por_casos = [_frase(bc, n, v) for n, v in forzados.items() if n not in res.valores]
    pend = [n for n in res.pendientes if n not in forzados]

    if deducidas:
        corto = _oracion("A partir de los datos, deduje que " + _lista(deducidas))
    elif partida:
        corto = _oracion("Con los datos que hay, ninguna regla se pudo disparar")
    else:
        corto = _oracion("No hay hechos y ninguna regla afirma algo por sí sola, así que no deduje nada")
    if por_casos:
        corto = _unir(corto, _oracion("Además, razonando por casos, el árbol deduce que " + _lista(por_casos)))
    if pend:
        corto = _unir(corto, _oracion("Queda sin determinar si " + _lista([_frase(bc, n) for n in pend[:MAX_LISTA]])
                                      + (f", y {len(pend) - MAX_LISTA} cosas más" if len(pend) > MAX_LISTA else "")))
    else:
        corto = _unir(corto, "No queda nada más por deducir.")
    detalle_partes = []
    if partida:
        detalle_partes.append(_oracion("Parto de estos datos: " + "; ".join(partida)))
    for p in res.pasos:
        causas = _y([_frase(bc, n, v) for n, v in p.causas])
        texto_regla = _texto_regla(bc, p.regla_id)
        concl = _frase(bc, p.atomo, p.valor)
        if causas:
            paso = f"Paso {p.n}. Como {causas}, por la regla {p.regla_id} se concluye que {concl}"
        else:
            paso = f"Paso {p.n}. La regla {p.regla_id} afirma directamente que {concl}"
        detalle_partes.append(_oracion(paso) + (f" La regla dice: {texto_regla}." if texto_regla else ""))
    detalle_partes.append(corto)
    corto_final = corto + (" Puedo explicar cómo llegué a cada cosa." if res.pasos else "")
    return {"corto": corto_final, "detalle": _unir(*detalle_partes)}