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
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TITULO_BASE = "Árbol semántico"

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

BOTONES
    Átomos          tabla de átomos (letra y significado)
    Reglas          reglas y hechos con su fórmula
    Árbol           árbol semántico actual
    Ramas           ramas abiertas (asignaciones)
    Reporte         todo lo anterior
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
        self._limpiar_ultimo()

    def _limpiar_ultimo(self):
        self.ultimo_arbol = None
        self.ultimo_titulo = TITULO_BASE
        self.ultimo_detalle = ""

    # ---------------- conocimiento ----------------
    def agregar(self, texto: str) -> str:
        texto = texto.strip()
        if not texto:
            return "Escribe al menos una regla o un hecho."
        r = self.motor.agregar(texto)
        partes = []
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
        r = self.motor.agregar(contenido.lstrip("\ufeff"), conservar_si_inconsistente=True)
        return "\n".join([str(r.informe), self.motor.reporte(), "", r.mensaje])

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
        self.ultimo_detalle = c.mensaje
        return "\n".join([f"Consulta C: {self.motor.formula_texto(c.formula)}",
                          c.arbol.imprimir(120),
                          f"{veredicto} — {c.mensaje}"])

    # ---------------- reportes ----------------
    def atomos(self) -> str:
        return self.motor.tabla_atomos()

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
        self.motor.reiniciar()
        return "Base vacía."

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
        sin_texto = {"atomos": self.atomos, "reglas": self.reglas, "arbol": self.arbol,
                     "ramas": self.ramas, "reporte": self.reporte,
                     "reiniciar": self.reiniciar}
        with self.candado:
            if accion == "inicio":
                return {"salida": self.inicio}
            if accion == "ayuda":
                return {"salida": AYUDA}
            if accion in con_texto:
                return {"salida": con_texto[accion](texto)}
            if accion in sin_texto:
                return {"salida": sin_texto[accion]()}
            if accion in VISTAS:
                ruta = self.vista(accion)
                return {"salida": f"Vista guardada en {ruta}", "vista": f"/vista/{accion}"}
        return {"salida": "Acción desconocida.", "error": True}


# ════════════════════════════════════════════════════════════════
#  PÁGINA
# ════════════════════════════════════════════════════════════════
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
</style>
</head>
<body>
<header><h1>Motor de inferencia lógico</h1></header>
<main>
  <div>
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
      <label>Ver</label>
      <div class="fila">
        <button data-accion="atomos">Átomos</button>
        <button data-accion="reglas">Reglas</button>
        <button data-accion="arbol">Árbol</button>
        <button data-accion="ramas">Ramas</button>
        <button data-accion="reporte">Reporte</button>
        <button data-accion="html">Árbol visual</button>
        <button data-accion="animar">Animación</button>
      </div>
      <div class="fila">
        <button data-accion="ayuda">Ayuda</button>
        <button class="peligro" data-accion="reiniciar">Reiniciar</button>
        <button class="peligro" data-accion="salir">Salir</button>
      </div>
    </section>
  </div>
  <div>
    <section>
      <div id="titulo">Resultado</div>
      <pre id="salida"></pre>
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

function mostrar(titulo, texto, vista) {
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
  $("titulo").textContent = "Procesando…";
  try {
    const r = await fetch("/api", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({accion, texto})
    });
    const d = await r.json();
    mostrar(titulo, d.salida, d.vista);
    return !d.error;
  } catch (e) {
    mostrar("Error", "No hay conexión con el programa. Vuelve a ejecutarlo.\n" + e);
    return false;
  } finally {
    botones().forEach(b => b.disabled = false);
  }
}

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
    const texto = a === "agregar" ? $("reglas").value
                : a === "consultar" ? $("consulta").value : "";
    await enviar(a, texto, b.textContent);
  });
});

$("consulta").addEventListener("keydown", e => {
  if (e.key === "Enter") document.querySelector('[data-accion="consultar"]').click();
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
def crear_servidor(sesion: Sesion, puerto: int = 0) -> ThreadingHTTPServer:
    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *args):         # sin mensajes en la consola
            pass

        def _responder(self, codigo: int, cuerpo: bytes, tipo: str):
            self.send_response(codigo)
            self.send_header("Content-Type", f"{tipo}; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(cuerpo)

        def _host_valido(self) -> bool:
            host = self.headers.get("Host", "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def do_GET(self):
            if not self._host_valido():
                return self._responder(403, b"Prohibido", "text/plain")
            ruta = self.path.split("?")[0]
            if ruta == "/":
                return self._responder(200, PAGINA.encode("utf-8"), "text/html")
            if ruta.startswith("/vista/"):
                archivo = VISTAS.get(ruta[len("/vista/"):])
                if archivo and os.path.isfile(archivo):
                    with open(archivo, "rb") as fh:
                        return self._responder(200, fh.read(), "text/html")
            self._responder(404, b"No encontrado", "text/plain")

        def do_POST(self):
            tipo = self.headers.get("Content-Type", "")
            if (not self._host_valido() or self.path != "/api"
                    or not tipo.startswith("application/json")):
                return self._responder(403, b"Prohibido", "text/plain")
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
                threading.Thread(target=self.server.shutdown, daemon=True).start()

    return ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)


def iniciar(motor, ruta: str = ""):
    """Abre la interfaz en el navegador y espera hasta que se pulse «Salir»."""
    sesion = Sesion(motor)
    if ruta:
        try:
            r = motor.cargar_archivo(ruta)
            sesion.inicio = "\n".join([str(r.informe), "", motor.reporte(), "", r.mensaje])
        except (OSError, UnicodeError) as e:
            sesion.inicio = f"No se pudo abrir el archivo: {e}"
    servidor = crear_servidor(sesion)
    url = f"http://127.0.0.1:{servidor.server_address[1]}/"
    if sys.stdout:                            # no existe con pythonw
        print(f"Interfaz disponible en {url}", flush=True)
    webbrowser.open(url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()


if __name__ == "__main__":
    from motor import MotorInferencia
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    iniciar(MotorInferencia(), argumentos[0] if argumentos else "")
