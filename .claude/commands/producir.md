---
description: Producción diaria de un Short v2 de punta a punta (tema → guion → storyboard → render → QA → preview). NO publica sin aprobación.
---

Produce el Short de hoy con el motor v2. Español al usuario; contenido del canal en inglés. Una sesión por vídeo.
`CLAUDE.md` ya está cargado. El catálogo de escenas está en `video-v2/motor/README.md`: `Grep`, no `Read` entero;
storyboards no se leen: el spec los compila (paso 3). Las puertas dicen
qué falla: corrige la causa, nunca un umbral. Si algo se resiste dos rondas, para y pregunta si ya está resuelto.

## 0. Estado

1. Solo en una sesión en la nube (Linux): `bash tools/setup_nube.sh`; si falla, para y reporta. En el PC no.
2. `python -m omega.cli estado-bajar; python -m omega.cli cola` en UN comando (sin `ESTADO_REPO`, PARA). La nube
   (`nube/cola.yml`, 10:00 UTC) ya corrió ingest, youtube-scan, signals, analytics-sync, meta-sync y decide: `cola` imprime
   los pasos que fallaron, el resumen de analytics-sync (dónde cae la curva, búsquedas) y 3 temas con titulares, URL,
   cifras candidatas y clips con hoja. Si la cola tiene más de 24 h o no existe: `/daily` + `analytics-sync` + `meta-sync`
   como antes, y dilo en el resumen.

## 1. Tema

3. Manda la línea `TURNO:` de `cola` (`cola.turno`: personaje y mecanismo se alternan, noticia tras 3 de ellos). MECANISMO →
   ese de `video-v2/mecanismos.json`: un mecanismo de dinero curioso que cualquiera entiende (incentivo, sistema raro, truco),
   contado como explainer a partir de su `gancho` (situación visible; reescríbelo si quieres, nunca como tesis); cifras contra la
   fuente primaria, carpeta = su `ref` y `adn.story_type` = `"mechanism"` (así guionista y `cola` saben el carril; sin
   G-PORTADA). Portada: foto real del objeto o lugar del gancho (no una cara) y una cifra que la voz diga en la 1.ª frase. PERSONAJE → ese del banco
   `video-v2/personajes.json` (si su ref ya tiene carpeta, se reescribe el guion que falle `--reglas`; cifras contra la fuente
   primaria). Banco vacío → dilo y propone 3 personajes con fuente para añadir. NOTICIA → lo que sigue.
   Tema = el 1 de la cola (el ganador de `decide`), convertido en explainer (el término crudo es un QUÉ). Descarta si ya existe
   (`ls video-v2/`) o no hay datos verificables, pasa al siguiente de la cola, y dilo. Las cifras de la cola salen de
   titulares: son pistas con su URL, no datos; en `cifras` va la fuente real. Una búsqueda real de `analytics-sync` que encaje gana el empate.

## 2. Guion (inglés, 85-110 palabras ≈ 27-35 s)

4. **Antes de escribir una palabra:** `python video-v2/motor/guionista.py video-v2/<ref> --reglas`. Da los límites de cada
   puerta, los cierres vetados hoy y los últimos publicados: no consultes la DB ni abras guiones o storyboards viejos para eso.
   **La 1.ª frase es UNA situación concreta y visible, rara pero de cualquiera** ("If you put a speed camera on the road,
   drivers slam on the brakes"; "This guy called the FBI because his grass was too green"), nunca una tesis en retrospectiva
   ("This man solved the biggest problem in the Roman Empire"), ranking, biografía ni noticia
   (`docs/INVESTIGACION-VISTAS-MASIVAS.md` §2.3; G-GANCHO veta las formas típicas).
   Formato: 3 personajes por cada noticia (decisión del 11-nov, `docs/VIRALIDAD.md` §7). Elige una estructura distinta de la anterior: contradicción,
   misterio, error común, cuenta atrás o vida de personaje. Frases cortas (cada una es un ancla); la parte honesta
   (riesgo, sesgo de superviviente) es obligatoria, sin fórmula de anuncio. Open loop que se cierra tarde, giro propio
   cada 8-10 s, última frase que enlaza con la primera. Cada cifra con URL en `cifras`; sin verificar, no se usa. Nada de
   consejo personalizado; curvas ILUSTRATIVAS y se dice. Las líneas MITAD y COMPARTIR de `--reglas` no son puertas: son la
   retención real a mitad de vídeo y el experimento de compartir (`docs/INVESTIGACION-VIRAL.md`); el guion las aplica y la
   nota de `giro` del juicio puntúa la frase de mitad contra ellas.
5. Escribe `video-v2/<ref>/guiones.json` (2-3 estructuras, 3-5 ganchos) y corre `python video-v2/motor/guionista.py video-v2/<ref>`:
   sus puertas (G-GANCHO, G-TU, G-CIFRAS, G-COMODIN, G-CIERRE, longitud, relleno) dicen qué reescribir, y pide tu juicio 1-5.
   No juzgues para salvar una alternativa. Ganador al `guion` del storyboard; descartadas en `guiones.md`.

## 3. Spec (`video-v2/<ref>/spec.json`) → storyboard compilado

El `storyboard.json` ya no se escribe a mano: lo compila `video-v2/motor/compilar.py` desde un spec corto (forma en su
docstring; ejemplo real: `video-v2/motor/spec.ejemplo.json`). Escenas = las del catálogo (README) con las anclas escritas
como PALABRAS de su línea ("fortune", "it#2" = 2.ª de la línea, "key$+0.2"); el compilador pone `frase:palabra#n`,
subtítulos, calientes, golpes de re-gancho, efectos sin repetir los últimos 3 vídeos, ventana del aviso YMYL, `adn`,
carrusel social (salvo que des `social`) y comprueba variedad y estructura < 0.6 contra los vídeos previos.

6. `lineas` = el guion ganador, UNA frase por línea (acaba en . ? !); `giro: true` en los giros. En cuanto estén:
   `python video-v2/motor/compilar.py video-v2/<ref> --guion` y lanza la voz **en segundo plano**
   (`python video-v2/motor/voz.py video-v2/<ref>`); si su aviso trae ✗, reescribe esa línea, `--guion` y `voz.py --forzar`.
7. Decisiones que el compilador no toma por ti (van en el spec):
   - Medios (`medios`): primero los clips de la cola (`cola` da su hoja ya hecha con OCR): mira la hoja, y si sirve declara
     `{"pexels": <id>}` o `{"commons": "<File:…>"}` con `"visto": true`. Luego `video-v2/*/assets/` + su `creditos.json`.
     Para lo que falte, una búsqueda por concepto, sin bucles:
     `python tools/imagenes_libres.py buscar "<q>"` (objetos y lugares, nunca personas ni fotos de prensa),
     `python tools/broll.py buscar pexels|commons "<q>"`. ≥3 imágenes, ≥4 clips, uno en el gancho (0-3 s).
     Sin caras reconocibles, logos ni noticias con personas: `python tools/broll.py lote video-v2/<ref>` deja `assets/clips/<n>.hoja.jpg` e imprime el
     texto que el OCR lee en cada clip (billetes de otro país, tickers, marcas). Mira cada hoja y solo entonces pon `"visto": true`: sin él `construir` rechaza el clip.
     Metraje histórico con `"duotono": true`; documentos con `"documento": true`.
   - Portada (obligatoria en Shorts nuevos, puerta `sin_portada`): primera escena de la línea 0, sin `en`:
     `{"tipo": "portada", "img": <retrato REAL del protagonista en medios, PD/CC>, "cifra": {"texto": "<la cifra que la voz
dice en sus 5 primeras palabras>"}, "foco": [x, y]}` (`foco` = dónde está la cara, fracción). Es la única excepción a
     "sin caras". La siguiente escena de la línea 0 lleva `en`. El guion cumple G-PORTADA (nombre + cifra en 5 palabras).
   - `mood`: tension|oscuro|documental|reflexivo|urgente|neutro. `oscuro: true` en la línea donde cae la música.
   - Edición: no escribas `mov`; `"cam"` o `"transicion"` solo para fijar algo.
   - Prueba: documento REAL que diga el dato, `"prueba": {"img", "texto", "marca": "<palabra>"}` en su línea, con la frase
     tal cual (`python tools/ocr_doc.py assets/t/<img>.jpg "<frase>"`).
   - Serie: `"serie": {"nombre": "Quiet Millionaires", "ep": N}` si es de gente corriente rica en silencio.
   - Variedad (puerta): `foto` + `titulo` ≤ 70 % de las escenas y ≥ 4 tipos distintos. Donde el guion dice un dato, la escena
     es de dato (`grafica`, `puntos`, `lista`, `anios`, `revelacion`), no otro clip con texto encima.
   - Nada genérico: metraje, documento o dato real. `"desde_anio"` solo con año verificado, si no "Yr N". Como mucho un `contador3d`.
   - `aviso` (líneas YMYL), `publicacion` (título ≤100, descripción, tags, hashtags; sin dicotomía, `comentario`), `caption`.

**Compilar:** `python video-v2/motor/compilar.py video-v2/<ref>` hasta `✓ storyboard.json` (puertas del storyboard sobre palabras
sintéticas, sin voz). Nunca edites `storyboard.json`: corrige `spec.json` y recompila.

## 4. Comprobar y producir

**Antes** de lanzar nada: `python video-v2/motor/producir.py video-v2/<ref> --puertas` (~10 s: storyboard, repetición,
guion, fuentes, con `--auto`; sin voz ni render) hasta que salga `✓ puertas estáticas en verde`. Cada corrida que moría
en esas puertas costaba un turno entero.

**Siempre en segundo plano** (`run_in_background`): el aviso llega solo. Nada de `tail`, `sleep` ni `Monitor`.

8. `python video-v2/motor/cadena.py video-v2/<ref>`: voz si falta y `broll.py lote` a la vez (las hojas de la cola se
   copian, sin repetir su OCR) y luego `producir.py --auto --rapido`: puertas estáticas (parecido P1, contador, anclas...),
   build, lint, contraste, render alto y gancho medido sobre ese MP4 → `renders/<ref>-final.mp4` (~3 min; el paso 9 lo
   reutiliza, no vuelve a renderizar). Solo imprime fallos. Código 2 = clips sin `visto`: lista sus hojas y el texto OCR;
   míralas, pon `visto` y relánzalo. Mira 2 fotogramas
   (gancho y un dato) y **mándaselo al usuario en cuanto exista** (SendUserFile): es la preview para opinar, no la que se publica.
   Si algo falla, agrupa los arreglos y repite. **Trinquete** (`video-v2/motor/errores.json`): si sale
   `🆕 ERROR NUEVO` o `🔁 REGRESIÓN`, primero arregla la CAUSA en el motor (imposible > prevenido antes de la voz >
   autoarreglo) con un test que lo reproduzca, cierra la entrada (`estado`, `donde`, `test`, `cerrado`) y solo
   entonces sigue con el vídeo. `⏳ abierto` = ya registrado: arréglalo también si tienes el contexto. `--previo` (hoja de contactos + OCR sobre documentos + carrusel) solo si dudas
   de un texto sobre documento: cuesta ~4 min.
9. **Sin esperar a la nota**, lanza `python video-v2/motor/producir.py video-v2/<ref> --sin-subir`: render alto (el del paso 8 si la página no cambió), loudness, ritmo,
   preview, carrusel e historia, y medidores del crítico, que sigue siendo la red final (~10 min). Imprime solo fallos, con segundo
   y escena. No sube: lo hace `publicar` en el paso 13, y solo con la aprobación del crítico sobre ESTE MP4.
10. **Juicio** sobre `renders/critica/r0/hoja.jpg` (no fotogramas sueltos, salvo para dudar de un segundo): escribe
    `renders/critica/r0/juicio.json` con J1-J6 y el `mp4_sha256` que da `juicio.md` (gancho, imagen = palabra, exactitud contra
    la fuente, cierre). Luego `python video-v2/motor/critico.py video-v2/<ref> --mp4 video-v2/<ref>/renders/critica/r0.mp4`
    escribe `aprobacion.json`, que exige publicar. Arregla la causa de un fallo `alta` en el storyboard y vuelve al paso 8.
    Rondas automáticas solo si se piden (`--rondas 2`): ninguna ganó a la ronda 0 en 11 proyectos.

## 5. Entregar y PARAR

11. En segundo plano, sin esperar su aviso para el paso 12: `python tools/entregar.py video-v2/<ref>`
    (produccion-guardar, estado-subir y el plan de `publicar` SIN `--publicar`; imprime solo fallos y el plan).
    Si `estado-subir` dice que el repo cambió (la cola corrió en medio), dilo: `estado-subir --forzar` pierde solo ese ingest.
12. SendUserFile con la preview y un resumen corto: tema y por qué ganó, guion, fuentes, puertas (`renders/qa.json`), fallos del
    crítico, título y descripción. Pide la nota a ciegas (1-10 + queja con segundo). **PARA.** No publiques sin aprobación
    explícita en esta sesión.

## 6. Solo si el usuario aprueba

13. `python -m omega.cli publicar <ref>` muestra el plan (estado de cada red, crítico). Con confirmación explícita para Meta,
    `publicar <ref> --publicar` sube y programa YouTube (12:00 Nueva York; `--hora`, `--ahora`), Facebook, Instagram (sale al
    momento) y páginas. Si una red tiene un render anterior, para: dilo al usuario, que lo borre a mano, y usa `--reemplazar <red>`.
14. `python -m omega.cli record-dna video-v2/<ref>/adn.json`; `record-cost` con
    `{"production_ref": "<ref>", "research_hours": null, "script_hours": null, "edit_hours": null, "ai_cost_usd": null, "time_to_publish_h": null}`
    (solo valores medidos, si no `null`); `python tools/costo_sesion.py video-v2/<ref>` (turnos, tokens y minutos por paso
    de esta sesión → `renders/costo.json`; meta ≤ 80 turnos, línea base 148 y minutos en `docs/ESTADO.md`); `estado-subir`.
