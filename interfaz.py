"""
interfaz.py — INTERFAZ WEB del motor de inferencia.

Levanta un servidor local (solo en tu computadora) y abre el navegador.
Usa únicamente la biblioteca estándar de Python.

USO
    python motor.py                  abre la interfaz
    python motor.py reglas.txt       abre la interfaz con el archivo cargado
    python interfaz.py [reglas.txt]  equivalente
"""

from __future__ import annotations
import hmac
import json
import os
import secrets
import socket
import ssl
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from logica import No

TITULO_BASE = "Árbol semántico"
AVISO_BASE_CAMBIA = ("(Tus respuestas del encadenamiento se borraron porque la base va a "
                     "cambiar.)")

VISTAS = {
    "html": "arbol_semantico.html",
    "animar": "arbol_animado.html",
}

AYUDA = """CÓMO USAR LA INTERFAZ

1. Escribe reglas o hechos en español y pulsa «Agregar».
   Puedes poner varios separados por punto:
       Si es de día entonces voy a trabajar.
       Es de día.

2. Para saber si algo se deduce, escríbelo en «Consulta» y pulsa «Consultar»:
       voy a trabajar

3. «Hacia adelante» parte de los hechos y deduce todo lo que se pueda,
   mostrando el orden en que se dispara cada regla. Si falta información,
   pregunta de una en una (Sí / No / No sé) y sigue deduciendo con tus
   respuestas. «No sé» no cierra ramas: al final una tabla muestra qué se
   concluiría si ese dato fuera V y qué si fuera F (hasta 3 datos abiertos).
   «Volver a preguntar los No sé» los devuelve a la cola de preguntas.
4. «Hacia atrás»: escribe una META (ej. voy a trabajar) y el sistema dice si se
   puede demostrar, mostrando la cadena de reglas y submetas que lo justifican.
   Si le falta un dato, pregunta de una en una (Sí / No / No sé). Si no se puede
   demostrar, intenta demostrar lo contrario.
   Tus respuestas (U1, U2…) también se aplican al árbol, a la animación y a
   las consultas, hasta que las borres o cambies la base.

BOTONES
    Átomos y reglas tabla de átomos y reglas con su fórmula
    Hacia adelante  encadenamiento hacia adelante (con preguntas)
    Hacia atrás     encadenamiento hacia atrás: demuestra una meta con submetas
    Voz             dictado por texto: «Interpretar» muestra cómo se entendió
                    (en español y en lógica); con «Confirmar y ejecutar» se corre.
                    Si una frase se parece a un átomo que ya existe, eliges si
                    es lo mismo o no (nueva regla…, nueva consulta…, etc.)
    🎤 Hablar       dicta con el micrófono (Chrome o Edge, con internet). Se cierra
                    solo mientras el sistema habla. Di «interpretar», «detener»,
                    «borrar dictado» o «confirmar y ejecutar» solas para controlarlo sin
                    tocar el ratón (al ejecutar, el micrófono se cierra).
    Escuchar        lee en voz alta la explicación de la conclusión (hacia adelante,
                    hacia atrás y consulta): primero lo esencial y, con «Explicar con
                    más detalle», paso a paso. «Leer automáticamente» la lee sola.
    Árbol visual    árbol completo en vista HTML
    Animación       animación paso a paso del árbol
    Cargar .txt     carga reglas desde un archivo
    Reiniciar       vacía la base
    Salir           cierra el programa
"""


# ════════════════════════════════════════════════════════════════
#  ACCIONES (lo que antes hacía cada comando de la consola)
# ════════════════════════════════════════════════════════════════
class Sesion:
    def __init__(self, motor):
        self.motor = motor
        self.candado = threading.Lock()       # una operación del motor a la vez
        self.inicio = AYUDA
        self.respuestas = {}                  # respuestas Sí/No del usuario {átomo: bool}
        self.omitidas = set()                 # átomos a los que contestó «No sé»
        self.hablado = None                   # {"corto", "detalle"} de la última explicación
        motor.respuestas_activas = []         # [(U1, átomo, valor)] — lo lee visual.py
        # Las respuestas entran como fórmulas extra (U1, U2…) en TODO árbol que
        # construya el motor: árbol, animación y consultas.
        self._nuevo_arbol_motor = motor._nuevo_arbol
        motor._nuevo_arbol = self._arbol_con_respuestas
        self._limpiar_ultimo()

    def _limpiar_ultimo(self):
        self.ultimo_arbol = None
        self.ultimo_titulo = TITULO_BASE
        t = self._texto_respuestas()
        self.ultimo_detalle = f"Con tus respuestas: {t}" if t else ""

    # ---------------- respuestas del usuario ----------------
    def _efectivas(self):
        """Respuestas que de verdad añaden información (no repiten un hecho)."""
        bc = self.motor.bc
        return [(n, v) for n, v in self.respuestas.items()
                if n in bc.atomos and n not in bc.hechos]

    def _arbol_con_respuestas(self, extra=()):
        bc = self.motor.bc
        u = [(bc.atomos[n] if v else No(bc.atomos[n]), f"U{k}")
             for k, (n, v) in enumerate(self._efectivas(), start=1)]
        return self._nuevo_arbol_motor(u + list(extra))

    def _texto_respuestas(self) -> str:
        return ", ".join(f"{self.motor.nombrar(n)} = {'V' if v else 'F'}"
                         for _, n, v in self.motor.respuestas_activas)

    def _actualizar_respuestas(self):
        """Reconstruye el árbol del motor con las respuestas actuales."""
        self.motor.respuestas_activas = [(f"U{k}", n, v) for k, (n, v)
                                         in enumerate(self._efectivas(), start=1)]
        self.motor.arbol = self.motor._nuevo_arbol()
        self._limpiar_ultimo()

    def _olvidar_respuestas(self, reconstruir: bool = True) -> bool:
        self.omitidas.clear()
        if not self.respuestas:
            return False
        self.respuestas = {}
        if reconstruir:
            self._actualizar_respuestas()
        else:
            self.motor.respuestas_activas = []
        return True

    # ---------------- conocimiento ----------------
    def agregar(self, texto: str) -> str:
        texto = texto.strip()
        if not texto:
            return "Escribe al menos una regla o un hecho."
        partes = []
        if self._olvidar_respuestas():
            partes.append(AVISO_BASE_CAMBIA)
        r = self.motor.agregar(texto)
        if r.informe and (r.informe.errores or r.informe.duplicadas
                          or r.informe.tautologias or r.informe.conflictos):
            partes.append(str(r.informe))
        if r.arbol is not None and r.tipo != "sin_cambios":
            partes.append(r.arbol.imprimir(120))
            partes.append(str(r.arbol.resumen()))
            if r.tipo == "consistente":
                partes.append(self.motor.ramas_texto())
        partes.append(r.mensaje)
        # Las vistas visuales muestran el último árbol relevante
        if r.tipo == "inconsistente":
            self.ultimo_arbol = r.arbol
            self.ultimo_titulo = "Base inconsistente"
            self.ultimo_detalle = r.mensaje
        elif r.tipo != "sin_cambios":
            self._limpiar_ultimo()
        return "\n".join(partes)

    def cargar(self, contenido: str) -> str:
        aviso = [AVISO_BASE_CAMBIA] if self._olvidar_respuestas() else []
        r = self.motor.agregar(contenido.lstrip("\ufeff"), conservar_si_inconsistente=True)
        return "\n".join(aviso + [str(r.informe), self.motor.reporte(), "", r.mensaje])

    def consultar(self, texto: str) -> str:
        texto = texto.strip()
        if texto.startswith("?"):
            texto = texto[1:].strip()
        if not texto:
            return "Escribe la oración que quieres consultar."
        c = self.motor.consultar(texto)
        if c.tipo == "error":
            return f"Error: {c.mensaje}"
        veredicto = {"verdadero": "✔ VERDADERO", "falso": "✘ FALSO",
                     "indeterminado": "? INDETERMINADO"}[c.tipo]
        self.ultimo_arbol = c.arbol
        self.ultimo_titulo = f"Consulta: {texto}"
        activas = self._texto_respuestas()
        self.ultimo_detalle = c.mensaje + (f" (Con tus respuestas: {activas})" if activas else "")
        self.hablado = self._hablado_consulta(texto, c)
        lineas = [f"Consulta C: {self.motor.formula_texto(c.formula)}"]
        if activas:
            lineas.append(f"Respuestas activas: {activas}")
        return "\n".join(lineas + [c.arbol.imprimir(120), f"{veredicto} — {c.mensaje}"])

    def _hablado_consulta(self, texto: str, c) -> dict:
        """Explicación hablada de una consulta: la cadena de reglas si existe; si no, el veredicto del árbol."""
        from Atras import resolver
        from hablado import hablar_atras, hablar_consulta
        bc = self.motor.bc
        if c.tipo in ("verdadero", "falso") and "inconsistente" not in c.mensaje.lower():
            try:
                conocidos, origen, _ = self._contexto_demostracion()
                res = resolver(bc, c.formula, conocidos, origen, self._forzados(), self.omitidas)
                if res.veredicto == {"verdadero": "probado", "falso": "refutado"}[c.tipo]:
                    return hablar_atras(res, bc, texto, c.tipo)
            except Exception:
                pass
        return hablar_consulta(c.tipo, texto, c.mensaje)

    # ---------------- reportes ----------------
    def atomos(self) -> str:
        return self.motor.tabla_atomos()

    def base(self) -> str:
        texto = f"{self.motor.tabla_atomos()}\n\n{self.motor.reglas_texto()}"
        for et, n, v in self.motor.respuestas_activas:
            letra = self.motor.nombrar(n)
            desc = self.motor.bc.atomos[n].descripcion
            texto += (f"\n{et}: {(letra if v else '¬' + letra):<28} "
                      f"«{'' if v else 'no '}{desc}» (respuesta tuya)")
        return texto

    def reglas(self) -> str:
        return self.motor.reglas_texto()

    def arbol(self) -> str:
        if not self.motor.arbol:
            return "(vacío)"
        return f"{self.motor.arbol.imprimir()}\n{self.motor.arbol.resumen()}"

    def ramas(self) -> str:
        return self.motor.ramas_texto()

    def reporte(self) -> str:
        return self.motor.reporte()

    def reiniciar(self) -> str:
        self._olvidar_respuestas(reconstruir=False)
        self.motor.reiniciar()
        self._limpiar_ultimo()
        return "Base vacía."

    # ---------------- encadenamiento hacia adelante ----------------
    def _forzados(self) -> dict:
        """Átomos con el mismo valor en TODAS las ramas abiertas del árbol actual
        (base + respuestas): lo que se deduce razonando por casos."""
        arbol = self.motor.arbol
        if arbol is None or arbol.truncado:
            return {}
        asig = arbol.asignaciones()
        if not asig or len(asig) > 3000:
            return {}
        forz = {}
        for n in self.motor.bc.atomos:
            vals = {a.get(n) for a in asig}
            if len(vals) == 1 and None not in vals:
                forz[n] = vals.pop()
        return forz

    def _consistente_con(self, valores: dict):
        """True / False / None: ¿el árbol con esos valores (respuestas + escenario) sigue abierto?"""
        bc = self.motor.bc
        extra = [(bc.atomos[n] if v else No(bc.atomos[n]), f"U{k}")
                 for k, (n, v) in enumerate(valores.items(), start=1) if n in bc.atomos]
        try:
            return self._nuevo_arbol_motor(extra).consistente()
        except Exception:
            return None

    def _aplicar(self, datos: dict) -> str:
        """Acciones comunes a los dos encadenamientos: borrar, omitir o responder.
        datos: {"olvidar": true} | {"omitir": átomo} | {"nombre": átomo, "valor": bool}.
        Devuelve un aviso (o '')."""
        bc = self.motor.bc
        if datos.get("olvidar"):
            if self._olvidar_respuestas():
                return ("Se borraron tus respuestas: el árbol, la animación y las "
                        "consultas vuelven a usar solo la base.\n\n")
        elif datos.get("repreguntar"):
            self.omitidas.clear()                          # los «No sé» vuelven a la cola de preguntas
        elif datos.get("omitir") in bc.atomos:
            self.omitidas.add(datos["omitir"])
        elif datos.get("nombre") is not None:
            n, valor = datos["nombre"], bool(datos.get("valor"))
            if n in bc.atomos and n not in bc.hechos and n not in self.respuestas:
                previas = dict(self.respuestas)
                self.respuestas[n] = valor
                self._actualizar_respuestas()
                if self.motor.arbol.consistente() is False:      # todas las ramas se cierran
                    self.respuestas = previas
                    self._actualizar_respuestas()
                    return (f"✕ Tu respuesta «{self.motor.nombrar(n)} = {'V' if valor else 'F'}» "
                            "contradice las reglas, los hechos o tus respuestas anteriores. "
                            "No se aplicó.\n\n")
        return ""

    @staticmethod
    def _datos(texto: str) -> dict:
        if texto.startswith("{"):
            return json.loads(texto)
        return {"olvidar": True} if texto == "olvidar" else {}

    def adelante(self, texto: str = "") -> dict:
        """Encadenamiento hacia adelante: parte de los hechos y respuestas."""
        from Encadenamiento import reporte_adelante
        aviso = self._aplicar(self._datos(texto))
        salida, preguntas = reporte_adelante(self.motor, self.respuestas, self._forzados(),
                                             self.omitidas, self._consistente_con)
        if self.respuestas:
            salida += ("\n\nTus respuestas (U1, U2…) también se aplican al árbol, la animación y "
                       "las consultas.\nSe borran con «Borrar mis respuestas» o al cambiar la base.")
        from Encadenamiento import encadenar_adelante
        from hablado import hablar_adelante
        self.hablado = hablar_adelante(encadenar_adelante(self.motor.bc, self.respuestas),
                                       self.motor.bc, self._forzados())
        return {"salida": aviso + salida, "preguntas": preguntas, "accion": "adelante",
                "respuestas": len(self.respuestas) + len(self.omitidas),
                "omitidas": len(self.omitidas)}

    # ---------------- encadenamiento hacia atrás ----------------
    def _contexto_demostracion(self):
        """(conocidos, origen, respuestas efectivas): hechos H# y respuestas U# de la base actual."""
        bc = self.motor.bc
        conocidos, origen = {}, {}
        for k, (n, v) in enumerate(bc.hechos.items(), start=1):
            conocidos[n], origen[n] = v, f"H{k}"
        efectivas = self._efectivas()
        for k, (n, v) in enumerate(efectivas, start=1):
            conocidos[n], origen[n] = v, f"U{k}"
        return conocidos, origen, efectivas

    def atras(self, texto: str = "") -> dict:
        """Encadenamiento hacia atrás: demuestra una META con submetas y pregunta lo que falta.
        texto: JSON {"meta": "…", "nombre": átomo, "valor": bool, "omitir": átomo, "olvidar": true}."""
        from Atras import resolver, reporte_atras
        from nlp import oracion_a_formula, ErrorSintaxis
        m, bc = self.motor, self.motor.bc
        datos = self._datos(texto)
        meta = (datos.get("meta") or "").strip().strip("¿?. \t")
        aviso = self._aplicar(datos)

        def salida(t, preguntas=()):
            return {"salida": aviso + t, "preguntas": list(preguntas), "accion": "atras",
                    "respuestas": len(self.respuestas) + len(self.omitidas),
                    "omitidas": len(self.omitidas)}

        if not meta:
            return salida("Escribe una meta, por ejemplo: voy a trabajar")
        antes = set(bc.atomos)
        try:
            f = oracion_a_formula(meta, bc)
        except ErrorSintaxis as e:
            for n in [n for n in bc.atomos if n not in antes]:
                del bc.atomos[n]
            return salida(f"Error en la meta: {e}")
        desconocidos = [n for n in bc.atomos if n not in antes]
        for n in desconocidos:                                    # la meta no modifica la base
            del bc.atomos[n]
        if desconocidos:
            return salida(f"No se puede demostrar: la meta menciona proposiciones que no aparecen "
                          f"en la base ({', '.join(desconocidos)}).")
        if m._consistencia(m.arbol) is False:
            return salida("⚠ LA BASE ES INCONSISTENTE: todas las ramas del árbol se cierran.\n"
                          "Las reglas y los hechos ya se contradicen, así que cualquier meta se "
                          "'demuestra' y la cadena no tendría sentido.\nRevisa las reglas con «Árbol visual».")
        conocidos, origen, efectivas = self._contexto_demostracion()
        res = resolver(bc, f, conocidos, origen, self._forzados(), self.omitidas)
        veredicto_arbol, nota = None, ""
        if res.veredicto != "pregunta":                           # el árbol (completo) confirma
            c = m.consultar(meta)
            veredicto_arbol = c.tipo
            if c.arbol is not None:                               # «Árbol visual» / «Animación»
                self.ultimo_arbol, self.ultimo_titulo = c.arbol, f"Meta: {meta}"
                activas = self._texto_respuestas()
                self.ultimo_detalle = c.mensaje + (f" (Con tus respuestas: {activas})" if activas else "")
            esperado = {"probado": "verdadero", "refutado": "falso"}.get(res.veredicto)
            if c.arbol is not None and c.arbol.truncado:          # árbol recortado: no es confiable
                veredicto_arbol = None
                nota = ("\n\n(El árbol semántico es demasiado grande y se recortó, así que no se usa "
                        "para confirmar; el resultado sale solo de las reglas.)")
            elif esperado and c.tipo != esperado:
                nota = ("\n\n⚠ Aviso: el árbol semántico no coincide con esta demostración "
                        f"(dice «{c.tipo}»). Revisa la base.")
        texto, preguntas = reporte_atras(res, bc, m.nombrar, m.formula_texto, meta, f,
                                         len(efectivas), len(self.omitidas), veredicto_arbol)
        from hablado import hablar_atras
        self.hablado = hablar_atras(res, bc, meta, veredicto_arbol, len(self.omitidas))
        return salida(texto + nota, preguntas)

    # ---------------- voz (etapa 1: texto dictado) ----------------
    def voz(self, texto: str, ejecutar: bool) -> dict:
        """Etapa 1-2. ejecutar=False: interpreta el dictado y pide confirmación (no toca la base).
        ejecutar=True: texto es JSON {dictado, unir}; corre las órdenes válidas en orden."""
        import voz as v
        unir = {}
        dictado = texto
        if ejecutar:
            datos = json.loads(texto or "{}")
            dictado, unir = datos.get("dictado", ""), datos.get("unir") or {}
        inter = v.analizar(v.interpretar(dictado, unir), self.motor.bc)
        previo = v.describir(inter)
        n = v.validas(inter)
        if not ejecutar:
            res = {"salida": previo, "accion": "voz"}
            if n:
                res["confirmar"] = {"sugerencias": [{"usado": u, "existente": e}
                                                    for u, e in inter.sugerencias]}
            return res
        if not n:
            return {"salida": previo, "accion": "voz"}
        sep = "═" * 64
        partes, pendientes, ultimo = [previo.split("\n\nSi es correcto")[0]], [], {}

        def volcar():
            if pendientes:
                partes.append(self.agregar("\n".join(x + "." for x in pendientes)))
                pendientes.clear()

        for o in inter.ordenes:
            if o.error or (not o.texto and o.tipo != "adelante"):
                continue
            if o.tipo == "agregar":
                pendientes.append(o.texto)
                continue
            volcar()
            if o.tipo == "consultar":
                partes += [f"{sep}\nCONSULTA: {o.texto}\n{sep}", self.consultar(o.texto)]
            elif o.tipo == "atras":
                ultimo = self.atras(json.dumps({"meta": o.texto}))
                ultimo["meta"] = o.texto
                partes.append(ultimo["salida"])
            elif o.tipo == "adelante":
                ultimo = self.adelante("")
                partes.append(ultimo["salida"])
        volcar()
        res = {k: x for k, x in ultimo.items() if k != "salida"}
        res["salida"] = "\n\n".join(partes)
        res.setdefault("accion", "voz")
        return res

    # ---------------- vistas visuales ----------------
    def vista(self, tipo: str):
        if tipo == "html":
            from visual import guardar_html as guardar
        else:
            from animacion import guardar_animacion as guardar
        ruta = os.path.abspath(VISTAS[tipo])
        guardar(self.motor, self.ultimo_arbol or self.motor.arbol, ruta,
                self.ultimo_titulo, self.ultimo_detalle)
        return ruta

    # ---------------- despachador ----------------
    def ejecutar(self, accion: str, texto: str) -> dict:
        con_texto = {"agregar": self.agregar, "consultar": self.consultar,
                     "cargar": self.cargar}
        sin_texto = {"base": self.base, "reiniciar": self.reiniciar}
        with self.candado:
            self.hablado = None                      # explicación hablada (la fija quien razona)
            res = None
            if accion == "inicio":
                res = {"salida": self.inicio}
            elif accion == "adelante":
                res = self.adelante(texto)
            elif accion == "atras":
                res = self.atras(texto)
            elif accion in ("voz", "voz_ok"):
                res = self.voz(texto, ejecutar=(accion == "voz_ok"))
            elif accion == "ayuda":
                res = {"salida": AYUDA}
            elif accion in con_texto:
                res = {"salida": con_texto[accion](texto)}
            elif accion in sin_texto:
                res = {"salida": sin_texto[accion]()}
            elif accion in VISTAS:
                ruta = self.vista(accion)
                res = {"salida": f"Vista guardada en {ruta}", "vista": f"/vista/{accion}"}
            if res is not None:
                if self.hablado and accion in ("adelante", "atras", "consultar", "voz_ok"):
                    res["hablado"] = self.hablado
                return res
        return {"salida": "Acción desconocida.", "error": True}


# ════════════════════════════════════════════════════════════════
#  PÁGINA
# ════════════════════════════════════════════════════════════════
def _pagina() -> str:
    """La página, con la lista de comandos de voz (viene de voz.py) en su sitio."""
    from html import escape
    from voz import AYUDA_VOZ
    return PAGINA.replace('<pre id="ayudaVoz"></pre>', '<pre id="ayudaVoz">' + escape(AYUDA_VOZ) + "</pre>")


PAGINA = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Motor de inferencia lógico</title>
<style>
  :root { --fondo:#f4f5f7; --panel:#fff; --texto:#1d2330; --borde:#d5d9e0;
          --acento:#2f5fd0; --peligro:#b3362d; }
  @media (prefers-color-scheme: dark) {
    :root { --fondo:#14171d; --panel:#1d2129; --texto:#e4e7ee; --borde:#343a46;
            --acento:#6d94f0; --peligro:#ef7a70; }
  }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--fondo); color:var(--texto);
         font-family:system-ui, "Segoe UI", sans-serif; }
  header { padding:14px 20px; border-bottom:1px solid var(--borde); background:var(--panel); }
  h1 { margin:0; font-size:1.2rem; }
  main { display:grid; grid-template-columns:minmax(280px, 380px) 1fr; gap:16px; padding:16px; }
  main > div { min-width:0; }
  @media (max-width:800px) { main { grid-template-columns:1fr; } }
  section { background:var(--panel); border:1px solid var(--borde); border-radius:10px;
            padding:14px; min-width:0; }
  section + section { margin-top:16px; }
  label { display:block; font-weight:600; margin-bottom:6px; }
  textarea, input[type=text] { width:100%; padding:9px; font:inherit; color:inherit;
            background:var(--fondo); border:1px solid var(--borde); border-radius:7px; }
  textarea { min-height:150px; resize:vertical; }
  button { font:inherit; padding:8px 12px; border-radius:7px; cursor:pointer;
           border:1px solid var(--borde); background:var(--panel); color:inherit; }
  button:hover { border-color:var(--acento); }
  button.principal { background:var(--acento); border-color:var(--acento); color:#fff; }
  button.peligro { color:var(--peligro); }
  button:disabled { opacity:.5; cursor:wait; }
  .fila { display:flex; flex-wrap:wrap; gap:8px; margin-top:10px; }
  #titulo { font-weight:600; margin-bottom:8px; }
  #salida { margin:0; padding:12px; min-height:420px; max-height:75vh; overflow:auto;
            background:var(--fondo); border-radius:7px; white-space:pre;
            font-family:Consolas, "DejaVu Sans Mono", monospace; font-size:.88rem; }
  #marco { width:100%; height:75vh; border:1px solid var(--borde); border-radius:7px;
           background:#fff; margin-top:10px; }
  [hidden] { display:none !important; }
  details.ver > summary { cursor:pointer; font-weight:600; font-size:14px; }
  details.ver[open] > summary { margin-bottom:8px; }
  .nota { font-size:13px; opacity:.75; min-height:1.2em; margin-top:4px; }
  #btnMicro.activo { background:var(--peligro); color:#fff; border-color:var(--peligro); }
  #zonaHablado { margin-top:12px; }
  #zonaHablado .auto { display:inline-flex; align-items:center; gap:6px; font-size:13px; font-weight:400; }
  #textoHablado, #ayudaVoz { white-space:pre-wrap; overflow-wrap:anywhere; max-width:100%;
            max-height:320px; overflow:auto; margin:8px 0 0; font-size:.85rem;
            font-family:Consolas, "DejaVu Sans Mono", monospace; }
  details > summary { cursor:pointer; }
  #zonaVoz { margin-top:12px; padding-top:12px; border-top:1px solid var(--borde); }
  .sug { margin:6px 0 10px; }
  .sug .fila { margin-top:4px; }
  .sug button.elegido { outline:2px solid currentColor; font-weight:600; }
  #zonaPreguntas { margin-top:12px; padding-top:12px; border-top:1px solid var(--borde); }
  .pregunta { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin:6px 0; }
  .pregunta span { flex:1 1 240px; }
</style>
</head>
<body>
<header><h1>Motor de inferencia lógico</h1></header>
<main>
  <div>
    <section>
      <label for="dictado">Voz · dictado</label>
      <textarea id="dictado" placeholder="nueva regla si es de día entonces voy a trabajar punto nuevo hecho es de día punto encadenamiento hacia atrás meta voy a trabajar punto"></textarea>
      <div class="fila">
        <button id="btnMicro">🎤 Hablar</button>
        <button class="principal" data-accion="voz">Interpretar</button>
        <select id="idioma" title="Idioma del reconocimiento de voz">
          <option value="es-MX">Español (México)</option>
          <option value="es-ES">Español (España)</option>
          <option value="es-AR">Español (Argentina)</option>
          <option value="es-CO">Español (Colombia)</option>
        </select>
      </div>
      <div class="nota" id="estadoMicro"></div>
      <div class="nota" id="interino"></div>
      <details><summary>Comandos de voz</summary><pre id="ayudaVoz"></pre></details>
    </section>
    <section>
      <label for="reglas">Reglas y hechos</label>
      <textarea id="reglas" placeholder="Si es de día entonces voy a trabajar.&#10;Es de día."></textarea>
      <div class="fila">
        <button class="principal" data-accion="agregar">Agregar</button>
        <button id="btnCargar">Cargar .txt</button>
        <input type="file" id="archivo" accept=".txt,text/plain" hidden>
      </div>
    </section>
    <section>
      <label for="consulta">Consulta: ¿se deduce?</label>
      <input type="text" id="consulta" placeholder="voy a trabajar">
      <div class="fila"><button class="principal" data-accion="consultar">Consultar</button></div>
    </section>
    <section>
      <details class="ver">
        <summary>Ver</summary>
        <div class="fila">
          <button data-accion="base">Átomos y reglas</button>
          <button data-accion="html">Árbol visual</button>
          <button data-accion="animar">Animación</button>
        </div>
        <div class="fila">
          <button data-accion="ayuda">Ayuda</button>
          <button class="peligro" data-accion="reiniciar">Reiniciar</button>
          <button class="peligro" data-accion="salir">Salir</button>
        </div>
      </details>
    </section>
    <section>
      <label>Encadenamiento hacia adelante</label>
      <div class="fila">
        <button class="principal" data-accion="adelante">Hacia adelante</button>
      </div>
    </section>
    <section>
      <label for="meta">Encadenamiento hacia atrás · meta</label>
      <input type="text" id="meta" placeholder="¿se puede demostrar…?  ej. voy a trabajar">
      <div class="fila">
        <button class="principal" data-accion="atras">Hacia atrás</button>
      </div>
      <div class="nota" id="metaActiva"></div>
    </section>
  </div>
  <div>
    <section>
      <div id="titulo">Resultado</div>
      <pre id="salida"></pre>
      <div id="zonaHablado" hidden>
        <div class="fila">
          <button class="principal" id="btnEscuchar">🔊 Escuchar</button>
          <button id="btnDetalle">Explicar con más detalle</button>
          <button id="btnDetener">Detener</button>
          <label class="auto"><input type="checkbox" id="chkAuto"> Leer automáticamente</label>
        </div>
        <details><summary>Texto que se lee en voz alta</summary><pre id="textoHablado"></pre></details>
      </div>
      <div id="zonaPreguntas" hidden>
        <label id="textoPreguntas">Para seguir deduciendo necesito saber:</label>
        <div id="listaPreguntas"></div>
        <div class="fila"><button id="btnRepreguntar" hidden>Volver a preguntar los «No sé»</button>
          <button class="peligro" id="btnOlvidar" hidden>Borrar mis respuestas</button></div>
      </div>
      <div id="zonaVoz" hidden>
        <label>¿Es correcto lo que entendí?</label>
        <div id="listaSug"></div>
        <div class="fila">
          <button class="principal" id="btnConfirmar">Confirmar y ejecutar</button>
          <button id="btnCancelarVoz">Cancelar</button>
        </div>
      </div>
      <div id="zonaVista" hidden>
        <div class="fila"><a id="enlace" target="_blank" rel="noopener">Abrir en pestaña nueva</a></div>
        <iframe id="marco" title="Vista del árbol"></iframe>
      </div>
    </section>
  </div>
</main>
<script>
const $ = id => document.getElementById(id);
const botones = () => document.querySelectorAll("button");

const TITULOS = {adelante: "Encadenamiento hacia adelante", atras: "Encadenamiento hacia atrás"};
let accionPreguntas = "adelante";
// La meta se toma UNA vez, al pulsar «Hacia atrás»; las respuestas siguientes usan esa meta activa.
let metaActiva = "";
const mostrarMetaActiva = () => {
  $("metaActiva").textContent = metaActiva ? "Meta activa: «" + metaActiva + "»" : "";
};
const cuerpo = (accion, extra) =>
  JSON.stringify(accion === "atras" ? {meta: metaActiva, ...extra} : extra);

function mostrarPreguntas(preguntas, respuestas, accion, omitidas) {
  const acc = accionPreguntas = accion || "adelante";
  const lista = $("listaPreguntas");
  lista.replaceChildren();
  for (const p of preguntas) {
    const fila = document.createElement("div");
    fila.className = "pregunta";
    const t = document.createElement("span");
    t.textContent = p.letra + " — " + p.texto;
    fila.append(t);
    for (const [etiqueta, valor] of [["Sí", true], ["No", false]]) {
      const b = document.createElement("button");
      b.textContent = etiqueta;
      b.addEventListener("click", () =>
        enviar(acc, cuerpo(acc, {nombre: p.nombre, valor}), TITULOS[acc]));
      fila.append(b);
    }
    if (p.omitir) {
      const b = document.createElement("button");
      b.textContent = "No sé";
      b.addEventListener("click", () =>
        enviar(acc, cuerpo(acc, {omitir: p.nombre}), TITULOS[acc]));
      fila.append(b);
    }
    lista.append(fila);
  }
  $("textoPreguntas").hidden = preguntas.length === 0;
  $("btnOlvidar").hidden = !respuestas;
  $("btnRepreguntar").hidden = !omitidas;
  $("zonaPreguntas").hidden = preguntas.length === 0 && !respuestas && !omitidas;
}

function mostrar(titulo, texto, vista, preguntas, respuestas, accion, omitidas) {
  mostrarPreguntas(preguntas || [], respuestas || 0, accion, omitidas || 0);
  $("titulo").textContent = titulo;
  $("salida").textContent = texto;
  $("salida").scrollTop = 0;
  $("salida").style.minHeight = vista ? "0" : "";
  $("zonaVista").hidden = !vista;
  if (vista) {
    const url = vista + "?t=" + Date.now();
    $("marco").src = url;
    $("enlace").href = url;
  }
}

async function enviar(accion, texto, titulo) {
  botones().forEach(b => b.disabled = true);
  detenerVoz();
  $("titulo").textContent = "Procesando…";
  try {
    const r = await fetch("/api", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({accion, texto})
    });
    const d = await r.json();
    if (d.meta) { metaActiva = d.meta; mostrarMetaActiva(); }
    mostrar(titulo, d.salida, d.vista, d.preguntas, d.respuestas, d.accion, d.omitidas);
    mostrarConfirmacion(d.confirmar);
    mostrarHablado(d.hablado);
    return !d.error;
  } catch (e) {
    mostrar("Error", "No hay conexión con el programa. Vuelve a ejecutarlo.\n" + e);
    return false;
  } finally {
    botones().forEach(b => b.disabled = false);
    refrescarHablado();
    estadoMicro();
    if (confirmarActual) $("btnConfirmar").disabled = !confirmarActual.sugerencias.every(s => s.decidido);
  }
}

// ---- salida hablada (etapa 3): speechSynthesis del navegador ----
let hablado = null;
const hayVoz = "speechSynthesis" in window;
let pendientesVoz = 0, finHabla = 0, genVoz = 0;
const hablando = () => hayVoz && (pendientesVoz > 0 || speechSynthesis.speaking);
function detenerVoz() {
  genVoz++;
  if (hayVoz) speechSynthesis.cancel();
  pendientesVoz = 0; finHabla = Date.now();
}
function leerEnVoz(texto) {
  if (!hayVoz || !texto) return;
  detenerVoz();
  pausarMicro();                                   // el micrófono se cierra mientras el sistema habla
  const gen = genVoz;
  const trozos = texto.match(/[^.!?]+[.!?]*/g) || [texto];       // frases cortas: Chrome corta las largas
  const voces = speechSynthesis.getVoices();
  const voz = voces.find(v => v.lang.toLowerCase().startsWith("es-mx"))
           || voces.find(v => v.lang.toLowerCase().startsWith("es"));
  const validos = trozos.filter(t => t.trim());
  pendientesVoz = validos.length;
  validos.forEach(t => {
    const u = new SpeechSynthesisUtterance(t.trim());
    u.onend = u.onerror = () => {
      if (gen !== genVoz) return;                  // evento de una lectura ya cancelada
      pendientesVoz = Math.max(0, pendientesVoz - 1);
      finHabla = Date.now();
    };
    u.lang = voz ? voz.lang : "es-MX";
    if (voz) u.voice = voz;
    u.rate = 0.95;
    speechSynthesis.speak(u);
  });
}
function refrescarHablado() {
  $("btnEscuchar").disabled = !hablado || !hayVoz;
  $("btnDetalle").disabled = !hablado || !hayVoz || hablado.detalle === hablado.corto;
  $("btnDetener").disabled = !hayVoz;
}
function mostrarHablado(h) {
  hablado = h || null;
  $("zonaHablado").hidden = !h;
  if (!h) return;
  $("textoHablado").textContent = h.corto + (h.detalle !== h.corto ? "\n\n— Detalle —\n" + h.detalle : "");
  if (!hayVoz) $("textoHablado").textContent = "(Este navegador no puede leer en voz alta.)\n\n" + $("textoHablado").textContent;
  refrescarHablado();
  try { if (localStorage.getItem("leerAuto") === "1") $("chkAuto").checked = true; } catch (e) {}
  if ($("chkAuto").checked) leerEnVoz(h.corto);
}
$("btnEscuchar").addEventListener("click", () => hablado && leerEnVoz(hablado.corto));
$("btnDetalle").addEventListener("click", () => hablado && leerEnVoz(hablado.detalle));
$("btnDetener").addEventListener("click", detenerVoz);
$("chkAuto").addEventListener("change", () => {
  try { localStorage.setItem("leerAuto", $("chkAuto").checked ? "1" : "0"); } catch (e) {}
});
window.addEventListener("beforeunload", detenerVoz);

// ---- entrada por voz (etapa 4): SpeechRecognition del navegador ----
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let reconocedor = null, microActivo = false, escuchando = false, iniciando = false, avisoMicro = "";
const sinAcentos = s => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "")
                         .replace(/[^a-zñ ]/g, " ").replace(/\s+/g, " ").trim();

let mensajeTemp = "", hastaMensaje = 0;
function avisarMicro(t) { mensajeTemp = t; hastaMensaje = Date.now() + 5000; estadoMicro(); }
function estadoMicro() {
  const b = $("btnMicro");
  b.classList.toggle("activo", microActivo);
  b.textContent = microActivo ? "⏹ Dejar de escuchar" : "🎤 Hablar";
  b.disabled = !SR;
  if (!SR) { $("estadoMicro").textContent = "Este navegador no reconoce voz: usa Chrome o Edge."; return; }
  if (!window.isSecureContext) {
    b.disabled = true;
    $("estadoMicro").textContent = "El micrófono solo funciona en https o en localhost: abre la dirección https:// que muestra el programa (ver README).";
    return;
  }
  $("estadoMicro").textContent = (microActivo && Date.now() < hastaMensaje) ? "ℹ " + mensajeTemp
    : !microActivo ? (avisoMicro || "Micrófono apagado.")
    : hablando() ? "Micrófono en pausa mientras el sistema habla…"
    : escuchando ? "🎙 Escuchando… di tus oraciones y termina cada una con «punto»."
    : "Iniciando micrófono…";
}
function pausarMicro() {
  if (reconocedor && (escuchando || iniciando)) { try { reconocedor.abort(); } catch (e) {} }
}
function iniciarMicro() {
  if (!SR || escuchando || iniciando) return;
  const r = new SR();
  r.lang = $("idioma").value; r.continuous = true; r.interimResults = true;
  r.onstart = () => { iniciando = false; escuchando = true; estadoMicro(); };
  r.onend = () => { iniciando = false; escuchando = false; $("interino").textContent = ""; estadoMicro(); };
  r.onerror = e => {
    iniciando = false;
    const err = e.error || "";
    if (err === "not-allowed" || err === "service-not-allowed") {
      microActivo = false;
      avisoMicro = "Sin permiso para el micrófono: actívalo en el candado de la barra de direcciones.";
    } else if (err === "audio-capture") {
      microActivo = false;
      avisoMicro = "No se encontró un micrófono.";
    } else if (err === "network") {
      microActivo = false;
      avisoMicro = "El reconocimiento de voz necesita internet.";
    }                                              // no-speech / aborted: el vigilante reinicia
    estadoMicro();
  };
  r.onresult = e => {
    if (hablando()) return;                        // lo que se oye es el propio sistema
    let interino = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const t = e.results[i][0].transcript;
      if (e.results[i].isFinal) fraseDictada(t); else interino += t;
    }
    $("interino").textContent = interino ? "… " + interino : "";
  };
  reconocedor = r;
  iniciando = true;
  try { r.start(); } catch (e) { iniciando = false; }
}
function apagarMicro() {
  microActivo = false;
  pausarMicro();
  $("interino").textContent = "";
  estadoMicro();
}
function fraseDictada(t) {
  const n = sinAcentos(t);
  if (["detener", "parar", "dejar de escuchar"].includes(n)) return apagarMicro();
  if (n === "interpretar") return document.querySelector('[data-accion="voz"]').click();
  if (n === "confirmar y ejecutar") {
    const btn = $("btnConfirmar");
    if ($("zonaVoz").hidden) { avisarMicro("No hay nada que confirmar: di «interpretar» primero."); return; }
    if (btn.disabled) { avisarMicro("Antes elige con los botones si los átomos parecidos son lo mismo."); return; }
    apagarMicro();                                  // al ejecutar, el micrófono se cierra
    return btn.click();
  }
  if (["borrar dictado", "limpiar dictado"].includes(n)) { $("dictado").value = ""; return; }
  // El reconocedor mete comas y puntos por su cuenta y cortan las oraciones: se descartan.
  // Solo valen las palabras dichas: «punto» corta una oración y «coma» pone una coma.
  const limpio = t.replace(/[,.;:¿?¡!]/g, " ").replace(/\s+/g, " ").trim();
  if (!limpio) return;
  const ta = $("dictado");
  ta.value = (ta.value.trim() + " " + limpio).trim();
  ta.scrollTop = ta.scrollHeight;
}
$("btnMicro").addEventListener("click", () => {
  if (microActivo) return apagarMicro();
  detenerVoz();                                    // hablar tú tiene prioridad sobre el sistema
  avisoMicro = "";
  microActivo = true;
  iniciarMicro();
  estadoMicro();
});
$("idioma").value = (() => { try { return localStorage.getItem("idioma") || "es-MX"; } catch (e) { return "es-MX"; } })();
$("idioma").addEventListener("change", () => {
  try { localStorage.setItem("idioma", $("idioma").value); } catch (e) {}
  pausarMicro();                                   // se reinicia solo con el idioma nuevo
});
// Vigilante: mantiene el micrófono abierto mientras el usuario lo pidió y cerrado mientras el sistema habla.
setInterval(() => {
  if (!microActivo) return;
  if (hablando()) { pausarMicro(); }
  else if (!escuchando && !iniciando && Date.now() - finHabla > 600) { iniciarMicro(); }
  estadoMicro();
}, 250);
estadoMicro();

let dictadoPendiente = "";
let confirmarActual = null;
const unir = {};
function mostrarConfirmacion(c) {
  confirmarActual = c || null;
  $("zonaVoz").hidden = !c;
  $("listaSug").innerHTML = "";
  for (const k in unir) delete unir[k];
  if (!c) return;
  dictadoPendiente = $("dictado").value;
  c.sugerencias.forEach(s => {
    const div = document.createElement("div");
    div.className = "sug";
    const t = document.createElement("div");
    t.textContent = "«" + s.usado + "» ¿es lo mismo que «" + s.existente + "»?";
    const fila = document.createElement("div");
    fila.className = "fila";
    const si = document.createElement("button"), no = document.createElement("button");
    si.textContent = "Sí, es el mismo"; no.textContent = "No, es distinto";
    const elegir = (esMismo) => {
      if (esMismo) unir[s.usado] = s.existente; else delete unir[s.usado];
      s.decidido = true;
      si.classList.toggle("elegido", esMismo); no.classList.toggle("elegido", !esMismo);
      $("btnConfirmar").disabled = !c.sugerencias.every(x => x.decidido);
    };
    si.addEventListener("click", () => elegir(true));
    no.addEventListener("click", () => elegir(false));
    fila.append(si, no); div.append(t, fila);
    $("listaSug").append(div);
  });
  $("btnConfirmar").disabled = c.sugerencias.length > 0;
}
$("btnConfirmar").addEventListener("click", () =>
  enviar("voz_ok", JSON.stringify({dictado: dictadoPendiente, unir: {...unir}}), "Dictado ejecutado"));
$("btnCancelarVoz").addEventListener("click", () => {
  $("zonaVoz").hidden = true;
  $("salida").textContent += "\n\nCancelado: no se agregó ni se ejecutó nada.";
});

document.querySelectorAll("button[data-accion]").forEach(b => {
  b.addEventListener("click", async () => {
    const a = b.dataset.accion;
    if (a === "reiniciar" && !confirm("¿Vaciar la base de conocimiento?")) return;
    if (a === "salir") {
      if (!confirm("¿Cerrar el programa?")) return;
      await enviar(a, "", "Salir");
      botones().forEach(x => x.disabled = true);
      return;
    }
    if (a === "atras") {                                  // aquí se «agrega» la meta, una sola vez
      const nueva = $("meta").value.trim();
      if (nueva) { metaActiva = nueva; $("meta").value = ""; mostrarMetaActiva(); }
    }
    if (a === "reiniciar") { metaActiva = ""; mostrarMetaActiva(); }
    const texto = a === "agregar" ? $("reglas").value
                : a === "consultar" ? $("consulta").value
                : a === "voz" ? $("dictado").value
                : (a === "adelante" || a === "atras") ? cuerpo(a, {}) : "";
    await enviar(a, texto, b.textContent);
  });
});

$("consulta").addEventListener("keydown", e => {
  if (e.key === "Enter") document.querySelector('[data-accion="consultar"]').click();
});

$("btnRepreguntar").addEventListener("click", () =>
  enviar(accionPreguntas, cuerpo(accionPreguntas, {repreguntar: true}), TITULOS[accionPreguntas]));
$("btnOlvidar").addEventListener("click", () =>
  enviar(accionPreguntas, cuerpo(accionPreguntas, {olvidar: true}), TITULOS[accionPreguntas]));
$("meta").addEventListener("keydown", e => {
  if (e.key === "Enter") document.querySelector('[data-accion="atras"]').click();
});

$("btnCargar").addEventListener("click", () => $("archivo").click());
$("archivo").addEventListener("change", async () => {
  const f = $("archivo").files[0];
  if (!f) return;
  try {
    const texto = new TextDecoder("utf-8", {fatal: true}).decode(await f.arrayBuffer());
    $("reglas").value = texto;
    await enviar("cargar", texto, "Archivo cargado: " + f.name);
  } catch (e) {
    mostrar("Error", "No se pudo leer el archivo. Guárdalo con codificación UTF-8.");
  }
  $("archivo").value = "";
});

enviar("inicio", "", "Inicio");
</script>
</body>
</html>
"""


# ════════════════════════════════════════════════════════════════
#  SERVIDOR
# ════════════════════════════════════════════════════════════════
PAGINA_CLAVE = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Motor de inferencia lógico</title>
<style>body{font-family:system-ui,sans-serif;background:#f4f5f7;color:#1d2330;display:grid;place-items:center;min-height:100vh;margin:0}
@media (prefers-color-scheme: dark){body{background:#14171c;color:#e6e9ef}input{background:#1d222b;color:inherit}}
form{background:rgba(127,127,127,.12);padding:24px;border-radius:12px;width:min(320px,90vw)}
input,button{font:inherit;padding:8px 10px;width:100%;box-sizing:border-box;margin-top:10px;border-radius:8px;border:1px solid #8886}
button{cursor:pointer;background:#2f5fd0;color:#fff;border:0}.e{color:#c0392b;margin:8px 0 0}</style></head><body>
<form method="post" action="/login"><b>Motor de inferencia lógico</b>
<input type="password" name="clave" placeholder="Clave de acceso" autofocus required>
<button>Entrar</button>__ERROR__</form></body></html>"""

COOKIE = "motor_sesion"


def crear_servidor(sesion: Sesion, puerto: int = 0, *, red: bool = False, clave: str = "",
                   contexto_ssl=None, al_salir=None) -> ThreadingHTTPServer:
    """Servidor local (sin clave, solo 127.0.0.1) o, con red=True, servidor para otras computadoras
    (0.0.0.0) que exige la clave de acceso y, si hay contexto_ssl, usa HTTPS."""
    sesiones: set = set()                       # tokens de las sesiones que ya pusieron la clave

    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *args):         # sin mensajes en la consola
            pass

        def _responder(self, codigo: int, cuerpo: bytes, tipo: str, extra=()):
            self.send_response(codigo)
            self.send_header("Content-Type", f"{tipo}; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(cuerpo)

        def _host_valido(self) -> bool:
            if red:                              # con clave: vale cualquier nombre o IP
                return True
            host = self.headers.get("Host", "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def _autenticado(self) -> bool:
            if not red:
                return True
            for parte in self.headers.get("Cookie", "").split(";"):
                k, _, v = parte.strip().partition("=")
                if k == COOKIE and any(hmac.compare_digest(v, t) for t in sesiones):
                    return True
            return False

        def _clave_ok(self, intento: str) -> bool:
            return bool(clave) and hmac.compare_digest(intento.encode(), clave.encode())

        def _entrar(self):
            token = secrets.token_urlsafe(24)
            sesiones.add(token)
            atributos = f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict"
            if contexto_ssl is not None:
                atributos += "; Secure"
            self._responder(303, b"", "text/plain", [("Location", "/"), ("Set-Cookie", atributos)])

        def _pedir_clave(self, error: bool = False):
            html = PAGINA_CLAVE.replace("__ERROR__", '<p class="e">Clave incorrecta.</p>' if error else "")
            self._responder(401 if error else 200, html.encode("utf-8"), "text/html")

        def do_GET(self):
            if not self._host_valido():
                return self._responder(403, b"Prohibido", "text/plain")
            ruta, _, consulta = self.path.partition("?")
            if not self._autenticado():
                intento = parse_qs(consulta).get("clave", [""])[0]
                if intento and self._clave_ok(intento):
                    return self._entrar()
                if intento:
                    time.sleep(1)
                return self._pedir_clave(error=bool(intento))
            if ruta == "/":
                return self._responder(200, _pagina().encode("utf-8"), "text/html")
            if ruta.startswith("/vista/"):
                archivo = VISTAS.get(ruta[len("/vista/"):])
                if archivo and os.path.isfile(archivo):
                    with open(archivo, "rb") as fh:
                        return self._responder(200, fh.read(), "text/html")
            self._responder(404, b"No encontrado", "text/plain")

        def do_POST(self):
            if red and self.path == "/login":
                largo = min(int(self.headers.get("Content-Length", 0) or 0), 1024)
                datos = parse_qs(self.rfile.read(largo).decode("utf-8", "replace"))
                if self._clave_ok(datos.get("clave", [""])[0]):
                    return self._entrar()
                time.sleep(1)                    # frena los intentos de adivinar la clave
                return self._pedir_clave(error=True)
            tipo = self.headers.get("Content-Type", "")
            if (not self._host_valido() or self.path != "/api"
                    or not tipo.startswith("application/json")):
                return self._responder(403, b"Prohibido", "text/plain")
            if not self._autenticado():
                return self._responder(401, json.dumps(
                    {"salida": "Sesión no válida: recarga la página e ingresa la clave de acceso.",
                     "error": True}).encode("utf-8"), "application/json")
            salir = False
            try:
                largo = int(self.headers.get("Content-Length", 0))
                datos = json.loads(self.rfile.read(largo))
                accion = datos.get("accion", "")
                if accion == "salir":
                    salir = True
                    res = {"salida": "Programa cerrado. Ya puedes cerrar esta pestaña."}
                else:
                    res = sesion.ejecutar(accion, datos.get("texto", ""))
            except Exception as e:            # el error se ve en la página
                res = {"salida": f"Error: {type(e).__name__}: {e}", "error": True}
            self._responder(200, json.dumps(res).encode("utf-8"), "application/json")
            if salir:
                parar = al_salir or self.server.shutdown
                threading.Thread(target=parar, daemon=True).start()

    class Servidor(ThreadingHTTPServer):
        def handle_error(self, request, client_address):     # apretones TLS rechazados, etc.
            pass

    servidor = Servidor(("0.0.0.0" if red else "127.0.0.1", puerto), Manejador)
    if contexto_ssl is not None:
        servidor.socket = contexto_ssl.wrap_socket(servidor.socket, server_side=True,
                                                   do_handshake_on_connect=False)
    return servidor


# ════════════════════════════════════════════════════════════════
#  ACCESO DESDE OTRAS COMPUTADORAS  (--red)
# ════════════════════════════════════════════════════════════════
def _ips_locales() -> list:
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))          # no envía nada: solo averigua la interfaz de red
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


def _certificado(ips: list):
    """(cert.pem, llave.pem) autofirmado en ~/.motor_inferencia, o None si no hay `openssl`."""
    import shutil
    import subprocess
    carpeta = os.path.join(os.path.expanduser("~"), ".motor_inferencia")
    cert, llave, marca = (os.path.join(carpeta, n) for n in ("cert.pem", "llave.pem", "ips.txt"))
    huella = ",".join(ips)
    try:
        os.makedirs(carpeta, exist_ok=True)
        if (os.path.isfile(cert) and os.path.isfile(llave) and os.path.isfile(marca)
                and open(marca, encoding="utf-8").read() == huella
                and time.time() - os.path.getmtime(cert) < 300 * 86400):
            return cert, llave                       # el de la vez anterior sigue valiendo
        openssl = shutil.which("openssl")
        if not openssl:
            return None
        san = "subjectAltName=DNS:localhost,IP:127.0.0.1" + "".join(f",IP:{i}" for i in ips)
        base = [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", llave,
                "-out", cert, "-days", "365", "-subj", "/CN=motor-inferencia"]
        for extra in (["-addext", san], []):         # openssl viejos no conocen -addext
            r = subprocess.run(base + extra, capture_output=True, timeout=60)
            if r.returncode == 0 and os.path.isfile(cert) and os.path.isfile(llave):
                try:
                    os.chmod(llave, 0o600)
                except OSError:
                    pass
                with open(marca, "w", encoding="utf-8") as fh:
                    fh.write(huella)
                return cert, llave
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _opciones(argv) -> dict:
    """--red  --clave=X  --puerto=N  --sin-https  --cert=ruta --llave=ruta   (con =, para que motor.py no los tome por un archivo)"""
    o = {"red": False, "clave": "", "puerto": 8765, "https": True, "cert": "", "llave": ""}
    for a in argv:
        if a == "--red":
            o["red"] = True
        elif a == "--sin-https":
            o["https"] = False
        elif a.startswith("--clave="):
            o["clave"] = a.split("=", 1)[1]
        elif a.startswith("--puerto="):
            try:
                o["puerto"] = int(a.split("=", 1)[1])
            except ValueError:
                pass
        elif a.startswith("--cert="):
            o["cert"] = a.split("=", 1)[1]
        elif a.startswith("--llave="):
            o["llave"] = a.split("=", 1)[1]
    return o


def preparar_red(sesion: Sesion, opciones: dict, al_salir=None):
    """Crea el servidor para otras computadoras. Devuelve (servidor, líneas de texto con cómo entrar)."""
    clave = opciones["clave"] or secrets.token_urlsafe(6)
    ips = _ips_locales()
    ctx, avisos = None, []
    if opciones["https"]:
        par = (opciones["cert"], opciones["llave"]) if opciones["cert"] and opciones["llave"] \
            else _certificado(ips)
        if par:
            try:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(*par)
            except (ssl.SSLError, OSError) as e:
                ctx = None
                avisos.append(f"No se pudo usar el certificado ({e}).")
        else:
            avisos.append("No se encontró `openssl` para crear el certificado.")
    esquema = "https" if ctx is not None else "http"
    try:
        servidor = crear_servidor(sesion, opciones["puerto"], red=True, clave=clave,
                                  contexto_ssl=ctx, al_salir=al_salir)
    except OSError:
        servidor = crear_servidor(sesion, 0, red=True, clave=clave, contexto_ssl=ctx, al_salir=al_salir)
    puerto = servidor.server_address[1]
    L = ["", "ACCESO DESDE OTRAS COMPUTADORAS"]
    for ip in (ips or ["<IP de esta computadora>"]):
        L.append(f"   {esquema}://{ip}:{puerto}/")
    L.append(f"   Clave de acceso: {clave}")
    if ctx is not None:
        L.append("   El navegador avisará que el certificado no es de confianza (es propio): "
                 "«Avanzado» → «Continuar». Con HTTPS sí funciona el micrófono.")
    else:
        L += [f"   ⚠ {a}" for a in avisos]
        L.append("   ⚠ Sin HTTPS el micrófono NO funciona desde otras computadoras "
                 "(sí escribir, los encadenamientos y la lectura en voz alta).")
    return servidor, L


def iniciar(motor, ruta: str = "", argv=None):
    """Abre la interfaz en el navegador y espera hasta que se pulse «Salir».
    Con --red también se puede entrar desde otras computadoras (ver _opciones)."""
    opciones = _opciones(sys.argv[1:] if argv is None else argv)
    sesion = Sesion(motor)
    if ruta:
        try:
            r = motor.cargar_archivo(ruta)
            sesion.inicio = "\n".join([str(r.informe), "", motor.reporte(), "", r.mensaje])
        except (OSError, UnicodeError) as e:
            sesion.inicio = f"No se pudo abrir el archivo: {e}"
    servidores: list = []

    def parar_todo():
        for s in servidores:
            threading.Thread(target=s.shutdown, daemon=True).start()

    local = crear_servidor(sesion, al_salir=parar_todo)
    servidores.append(local)
    texto_red: list = []
    if opciones["red"]:
        remoto, texto_red = preparar_red(sesion, opciones, parar_todo)
        servidores.append(remoto)
        threading.Thread(target=remoto.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{local.server_address[1]}/"
    if sys.stdout:                            # no existe con pythonw
        print(f"Interfaz disponible en {url}", flush=True)
        for linea in texto_red:
            print(linea, flush=True)
    webbrowser.open(url)
    try:
        local.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for s in servidores:
            s.server_close()


if __name__ == "__main__":
    from motor import MotorInferencia
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    iniciar(MotorInferencia(), argumentos[0] if argumentos else "")