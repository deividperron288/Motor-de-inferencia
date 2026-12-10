# Motor de inferencia lógico en español

Motor de inferencia de **lógica proposicional** en español, con interfaz web local. Escribes reglas y hechos
en lenguaje natural (por texto o por voz) y el sistema:

- comprueba que la base de conocimiento sea **consistente** con un **árbol semántico** (tableau),
- responde **consultas** («¿se deduce que…?»),
- razona con **encadenamiento hacia adelante** (de los hechos a las conclusiones) y **hacia atrás**
  (de una meta a lo que la justifica),
- te **pregunta** lo que le falta (Sí / No / No sé) y usa tus respuestas en el árbol, la animación y las consultas,
- **explica en voz alta** por qué llegó a una conclusión y acepta **dictado por micrófono**.

Todo corre en tu computadora: un pequeño servidor en `127.0.0.1` y una página en el navegador. No hay consola.

---

## 1. Instalación

### Requisitos
- **Python 3.9 o superior** (desarrollado y probado con 3.13).
- **Ningún paquete externo**: solo usa la biblioteca estándar. No hay nada que instalar con `pip`.
- Un navegador. Para la **voz** hace falta **Chrome o Edge** (ver sección 5).

### Archivos
Pon todos estos archivos en la **misma carpeta**:

| Archivo | Para qué sirve |
|---|---|
| `motor.py` | Motor principal; es el que se ejecuta. |
| `logica.py` | Fórmulas y base de conocimiento. |
| `nlp.py` | Del español a fórmulas lógicas. |
| `construccion.py` | Construye la base a partir del texto. |
| `arbol_semantico.py` | Árbol semántico (tableau). |
| `verificador.py` | Verificador rápido para bases grandes. |
| `visual.py` | Vista HTML del árbol. |
| `animacion.py` | Animación del árbol. |
| `interfaz.py` | Interfaz web y servidor local. |
| `encadenamiento.py` | Encadenamiento hacia adelante. |
| `atras.py` | Encadenamiento hacia atrás. |
| `voz.py` | Dictado: normalización, comandos y lectura de lo entendido. |
| `hablado.py` | Explicaciones en español hablado. |

### Ejecutar
```bash
python motor.py                  # arranca con la base vacía
python motor.py reglas.txt       # arranca cargando un archivo de reglas
```
Se abre el navegador en `http://127.0.0.1:<puerto>/` (la dirección también se imprime en la terminal).
Para terminar, pulsa **Salir** en la página (o `Ctrl+C` en la terminal).

Para usarlo desde **otras computadoras o el celular**, ver la sección 8.

> En Windows, si `python` no funciona, prueba con `py motor.py`.

---

## 2. Cómo escribir reglas y hechos

Escribe en español natural, separando con punto o con un salto de línea:

```
Si es de día entonces voy a trabajar.
Si voy a trabajar entonces tomo el autobús o manejo.
No es cierto que tomo el autobús y manejo.
Me quedo en casa sí y solo si no voy a trabajar.
Es de día.
```

- **Regla**: tiene conectores (`si… entonces`, `y`, `o`, `no es cierto que`, `sí y solo si`).
- **Hecho**: una afirmación simple («Es de día», «El auto no tiene gasolina»).
- Los **átomos** son las frases simples; se comparan sin acentos, mayúsculas ni artículos
  («el auto tiene gasolina» = «auto tiene gasolina»).
- Pulsa **Agregar** (o **Cargar .txt** para subir un archivo). Si lo que agregas vuelve **inconsistente**
  la base (todas las ramas del árbol se cierran), se rechaza y la base queda como estaba. Un archivo cargado
  con **Cargar .txt** o al arrancar sí se conserva aunque sea inconsistente, y se avisa.
- **Átomos y reglas** muestra la tabla de letras (p, q, r…) y las reglas numeradas (R1, R2… y hechos H1, H2…).
- **Árbol visual** y **Animación** muestran el árbol de la última consulta o meta, con tablas de las condiciones
  de cada rama abierta.
- **Reiniciar** vacía la base.

### Consulta
En «Consulta: ¿se deduce?» escribe una oración y pulsa **Consultar**. El sistema responde:
**VERDADERO** (se deduce), **FALSO** (se deduce lo contrario) o **INDETERMINADO** (con lo que se sabe no se puede decidir).

---

## 3. Encadenamiento hacia adelante

**De los hechos a las conclusiones.** Pulsa **Hacia adelante**.

- Muestra el **orden en que se dispara cada regla**: «R2 se dispara porque p es V → q = V».
- Al final hay una tabla con el valor de cada átomo y **cómo se obtuvo** (hecho, regla, respuesta tuya
  o *árbol (por casos)*, cuando solo se puede deducir razonando por casos).
- Si faltan datos, pregunta **de una en una**: **Sí**, **No** o **No sé**.
  - Tus respuestas (U1, U2…) se aplican también al árbol, la animación y las consultas.
    Se borran con **Borrar mis respuestas** o al cambiar la base.
  - Una respuesta que contradice las reglas se **rechaza**.
  - **No sé** no cierra ramas ni se toma como Sí o No. Al final, una tabla muestra qué se concluiría
    **si ese dato fuera V y qué si fuera F** (hasta 3 datos en «No sé»; con más, avisa que son demasiadas
    combinaciones). **Volver a preguntar los «No sé»** los devuelve a la cola.
- Si los hechos y respuestas contradicen las reglas, muestra la contradicción y la regla que falla.

Limitación: el encadenamiento solo no razona por casos; eso lo cubre el árbol («por casos») y las consultas.

---

## 4. Encadenamiento hacia atrás

**De una meta a lo que la justifica.** Escribe la meta (ej. `voy a trabajar`) y pulsa **Hacia atrás** (o Enter).

El sistema intenta **demostrarla** con submetas; si no puede, intenta **demostrar su contraria**, y responde:

- **SE DEMUESTRA**: meta verdadera, con el árbol de reglas y submetas y la **cadena de los hechos a la meta**.
- **NO SE PUEDE DEMOSTRAR, pero sí su contrario**: meta falsa, con su cadena.
- **Falta información**: te pregunta de una en una (Sí / No / No sé) lo que más acerca a la respuesta.
- **No se puede demostrar ni refutar** con las reglas y lo que sabes.

Cómo razona:
- Una regla `A → B` se usa para **concluir B**. Solo si así no hay nada más que probar ni preguntar,
  usa las reglas «al revés» (contrapositivas); la explicación lo indica.
- Un dato cuenta si es un **hecho**, una **respuesta tuya** o si el **árbol** lo deduce por casos (no se pregunta).
- La meta puede ser compuesta (`y`, `o`). Si menciona algo que no está en la base, lo avisa.
- Después del veredicto, **Árbol visual** y **Animación** quedan cargados con la meta.
- En bases enormes el árbol puede recortarse por tamaño; entonces el resultado sale solo de las reglas y se avisa.

---

## 5. Voz

La voz usa el navegador (Web Speech API) y la sección **«Voz · dictado»**.

### Dictar
1. Pulsa **🎤 Hablar** (Chrome o Edge, **con internet**; acepta el permiso del micrófono).
   También puedes **escribir** el dictado en la caja si prefieres probar sin micrófono.
2. Di cada orden y termina cada oración diciendo **«punto»**.
3. Pulsa **Interpretar** (o di «interpretar»): muestra **cómo entendió** cada oración, en español y en lógica,
   y avisa si alguna no se pudo interpretar (se omitirá).
4. Si una frase se parece a un átomo que ya existe («camina» ≈ «camino»), elige con botones si es **lo mismo**.
5. Pulsa **Confirmar y ejecutar** (o di *«confirmar y ejecutar»*) o **Cancelar**. Las preguntas Sí/No/No sé siguen con botones.

### Comandos
Cada oración empieza con un comando (sin comando se toma como regla o hecho):

| Di… | Qué hace |
|---|---|
| `nueva regla …` / `regla …` | Agrega una regla. |
| `nuevo hecho …` / `hecho …` | Agrega un hecho. |
| `nueva consulta …` / `consulta …` | Consulta. |
| `encadenamiento hacia atrás meta …` | Encadenamiento hacia atrás con esa meta. |
| `encadenamiento hacia adelante` | Encadenamiento hacia adelante. |

Ejemplo: *«nueva regla si es de día entonces voy a trabajar punto nuevo hecho es de día punto
encadenamiento hacia atrás meta voy a trabajar punto»*.

### Palabras de control
Se dicen **solas** (sin más palabras en la misma frase) y no se escriben en el dictado:

| Di… | Qué hace |
|---|---|
| **«interpretar»** | Muestra cómo se entendió el dictado (igual que el botón **Interpretar**). |
| **«confirmar y ejecutar»** | Ejecuta lo interpretado (igual que **Confirmar y ejecutar**) y **apaga el micrófono**. Solo actúa si hay algo que confirmar; si hay átomos parecidos por decidir, primero hay que elegir con los botones. |
| **«detener»** | Apaga el micrófono. |
| **«borrar dictado»** | Vacía la caja de dictado. |

Flujo completo solo con la voz: dictar → *«interpretar»* → revisar lo que entendió → *«confirmar y ejecutar»*.

### Normalización y puntuación
- Se pasa a minúsculas, se quitan muletillas («eh», «mmm», «pues»…), los números dichos con letras pasan a cifras
  (hasta 99) y se unifican sinónimos (por defecto «gimnasio» → «gym», «bicicleta» → «bici»;
  se editan en `SINONIMOS`, al inicio de `voz.py`).
- Con el micrófono, **las comas y puntos que ponga el reconocedor se descartan**: solo cuentan tus palabras.
  «punto» corta una oración y «coma» pone una coma. Conviene usar **«entonces»** en vez de «si A, B».
- Si no dices «punto», dos oraciones se juntan; **Interpretar** te lo muestra antes de ejecutar.

### Respuesta hablada
Tras una consulta o un encadenamiento aparece **🔊 Escuchar**: lee el veredicto y la razón principal.
**Explicar con más detalle** lo cuenta paso a paso (de dónde parte, cada regla usada y la conclusión).
**Detener** corta la lectura; **Leer automáticamente** la lee sola. El desplegable *Texto que se lee en voz alta*
muestra exactamente lo que se dice.

### Micrófono y eco
El micrófono **se cierra solo mientras el sistema habla** y se reabre al terminar (con auriculares se evita del
todo el eco). Si Chrome lo corta por silencio, se reabre solo mientras no lo apagues.

### Problemas frecuentes
| Síntoma | Qué hacer |
|---|---|
| «Este navegador no reconoce voz» | Usa Chrome o Edge (Firefox no soporta reconocimiento). |
| «Sin permiso para el micrófono» | Permite el micrófono en el candado de la barra de direcciones. |
| «Necesita internet» | El reconocimiento de Chrome/Edge envía el audio a sus servidores; sin internet no funciona. |
| Una palabra se transcribe mal siempre | Agrégala a `SINONIMOS` en `voz.py`. |
| No se oye la lectura | Revisa el volumen y que el sistema tenga una voz en español instalada. |

---

## 6. Ejemplo rápido

1. `python motor.py`
2. En «Reglas y hechos» pega el ejemplo de la sección 2 y pulsa **Agregar**.
3. En la meta escribe `voy a trabajar` y pulsa **Hacia atrás**: se demuestra con la regla 1.
4. Pulsa **🔊 Escuchar** para oír la explicación.
5. Prueba **Hacia adelante** y la meta `llego tarde` para ver las preguntas Sí / No / No sé.

---

## 7. Notas y límites

- Es **lógica proposicional**: no hay cuantificadores ni predicados («todos», «existe»).
- Cada frase distinta es un átomo distinto; «camina» y «camino» solo se unen si tú lo confirmas.
- En bases grandes (decenas de reglas) el árbol puede crecer mucho y recortarse; los encadenamientos siguen
  funcionando y lo avisan.
- Por defecto el servidor solo escucha en `127.0.0.1`; para otras computadoras hay que arrancar con `--red` (sección 8).
- Hay **una sola sesión**: quien entre (local o por red) ve y modifica la misma base, respuestas y meta activa.

---

## 8. Usarlo desde otras computadoras (`--red`)

```bash
python motor.py --red                       # abre la red con HTTPS y una clave aleatoria
python motor.py --red --clave=miclave       # eliges la clave
python motor.py --red --puerto=9000         # eliges el puerto (por defecto 8765)
python motor.py --red reglas.txt            # también con un archivo de reglas
```
Las opciones llevan `=` (`--clave=miclave`) para no confundirse con el nombre de un archivo.

Al arrancar, la terminal muestra algo como:
```
Interfaz disponible en http://127.0.0.1:41233/
ACCESO DESDE OTRAS COMPUTADORAS
   https://192.168.1.20:8765/
   Clave de acceso: k3J9xQ2w
```
- En **esta** computadora sigue abriéndose la dirección local, **sin clave**.
- En las **otras**, abre la dirección `https://IP:puerto/` y escribe la clave (o entra directo con
  `https://IP:puerto/?clave=LACLAVE`). Deben estar en la misma red.
- **Certificado:** el programa crea uno propio con `openssl` (se guarda en `~/.motor_inferencia` y se reutiliza).
  El navegador avisará que «no es de confianza»: pulsa **Avanzado → Continuar**. Es normal con certificados propios.
  Si no hay `openssl` (en Windows suele venir con Git for Windows), arranca sin HTTPS y lo avisa.
  También puedes usar el tuyo con `--cert=cert.pem --llave=llave.pem`.
- **Micrófono:** los navegadores solo lo permiten en **HTTPS o localhost**. Por eso, por red hace falta HTTPS;
  con `--sin-https` todo funciona menos el 🎤 (el botón se desactiva y lo explica). Escribir, los encadenamientos
  y la lectura en voz alta funcionan igual.
- **Firewall:** si otra computadora no conecta, permite el puerto en el firewall de la máquina que corre el programa.
- **Seguridad:** sin la clave no se puede ver ni hacer nada; está pensado para una red de confianza (casa, laboratorio),
  no para publicarlo en internet. Cualquiera con la clave puede cambiar la base o cerrar el programa con **Salir**.
- Una alternativa sin certificado: un túnel SSH (`ssh -L 8000:127.0.0.1:<puerto> usuario@servidor`) y abrir
  `http://127.0.0.1:8000/` en la otra computadora; ahí el micrófono funciona porque es «localhost».