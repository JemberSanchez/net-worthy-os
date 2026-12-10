# Motor v2 — un Short desde `storyboard.json`

```
python video-v2/motor/construir.py video-v2/<proyecto> --validar   # TODOS los fallos de una vez, contraste incluido (construye index.html; sin render)
HF_CORE=<dir con @hyperframes/core de la misma versión> HF_CARVE=<carve.mjs del checkout de esa versión> python video-v2/motor/construir.py video-v2/<proyecto>
cd video-v2/<proyecto> && npx hyperframes@latest lint && npx hyperframes@latest render --quality high -o renders/x.mp4
```

Proyecto = `storyboard.json` + `assets/voice.mp3` + `assets/words.json` (tiempos medidos por
`tools/alinear_voz.py`). Todo lo demás (imágenes con licencia, duotono, música, sfx, ducking,
subtítulos) lo pone el motor. **Nadie escribe HTML ni segundos**: se escriben anclas.

## Anclas (frase:palabra, nunca segundos)

Las frases del guion se numeran desde 0 (corta en `. ? !`). Un ancla es un string:

| Ancla             | Significa                                                                      |
| ----------------- | ------------------------------------------------------------------------------ |
| `"6"`             | cuando arranca la frase 6                                                      |
| `"6:reinvested"`  | cuando arranca la 1ª "reinvested" de la frase 6 (sin mayúsculas ni puntuación) |
| `"21:team#2"`     | la 2ª "team" de la frase 21                                                    |
| `"14:it$"`        | cuando TERMINA esa palabra                                                     |
| `"6:shares+0.34"` | desplazamiento en segundos (también `-0.1`)                                    |

Claves que llevan ancla: `en`, `hasta`, `llega`, `fin`, `marca`, `golpe`, `tachar` (un número
en esas claves, p. ej. `"hasta": 2014` en `anios`, no es ancla). Un ancla que no resuelve **rompe
el build con el motivo** (qué frase, qué palabra): esa es la puerta para storyboards de un LLM.

## Nivel superior

| Clave                                             | Qué                                                                                                                                                                                                                                                                             |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ref`, `adn`                                      | id del vídeo y ADN (`hook_type`, `story_type`, `cta_type`, `renderer_version`)                                                                                                                                                                                                  |
| `guion`                                           | `[{id, texto}]` — lo que dice la voz, en inglés. Fuente de verdad del texto                                                                                                                                                                                                     |
| `cifras`                                          | `[{dato, fuente}]` — **cada número con URL** (YMYL); toda cifra hablada o escrita debe salir de aquí; sin fuente no construye                                                                                                                                                   |
| `aviso`                                           | `{lineas: [..], ventanas: [[ancla, ancla]], final: true}` — obligatorio si hay cifras                                                                                                                                                                                           |
| `imagenes`                                        | `{id: {commons: "File:…", recorte: 0.04}}` — solo PD/CC0/CC BY (lo filtra `imagenes_libres`)                                                                                                                                                                                    |
| `clips`                                           | `{id: {commons: "File:….webm" \| pexels: <id>, desde: s, visto: true, [contraste]}}` — `visto` es obligatorio en vídeos nuevos: `tools/broll.py lote` deja `assets/clips/<id>.hoja.jpg` y el texto que el OCR lee en el clip, y hay que mirarlos antes de ponerlo. Cambiar el origen con la misma clave borra `.src`, `assets/v/<id>-*`, `detalle.json`, hoja y crédito. b-roll de vídeo (`tools/broll.py`): mismas licencias + Pexels License; se trata a 1080x1920 con el MISMO duotono (LUT 1D), sin audio y con la duración exacta de su escena (`assets/v/`, regenerable) |
| `subtitulos`                                      | `[frase_desde, frase_hasta]` — normalmente sin el gancho ni el CTA (llevan su texto)                                                                                                                                                                                            |
| `pronuncia_ok`                                    | palabras que Kokoro no conoce o siglas que lee como palabra, ya escuchadas y aceptadas; sin esto `voz.py` no sintetiza                                                                                                                                                          |
| `calientes`                                       | palabras que se resaltan en dorado en el subtítulo                                                                                                                                                                                                                              |
| `musica`                                          | `{oscuro: [frase, frase]}` — tramo en que la música cae (p. ej. "the part nobody says")                                                                                                                                                                                         |
| `golpes`                                          | anclas extra de impacto (los de `revelacion` y `contador3d` ya son automáticos). Úsalos como **re-ganchos** en las frases de giro: cada golpe trae riser 1 s antes, impacto y punch-in de cámara. El validador avisa si pasan >12 s sin ninguno                                 |
| `fondos_auto`                                     | `true` por defecto: las escenas de texto sin `fondo` reciben una imagen del proyecto desenfocada al 30 % (nunca texto sobre verde vacío). `false` lo apaga; `"fondo": false` en una escena, solo en esa                                                                         |
| `cola_s`                                          | segundos tras la última palabra (tarjeta final). Por defecto 1.5 (0.6 la cortaba)                                                                                                                                                                                               |
| `aviso.placa`, `aviso.tam`                        | placa oscura tras el aviso YMYL / tamaño en px (defecto: sin placa, 23 px). Las pone el crítico si el aviso no se lee                                                                                                                                                           |
| `musica.volumen`                                  | nivel de la cama antes del ducking (defecto 0.5). El crítico lo baja si la música tapa la voz                                                                                                                                                                                   |
| `sonidos[].vol`                                   | volumen de ese efecto (defecto: el del catálogo)                                                                                                                                                                                                                                |
| `mezcla.whoosh`, `mezcla.impacto`, `mezcla.riser` | volumen de los efectos que pone el motor (defecto 0.38 / 0.6 / 0.3). El crítico los baja si tapan la voz                                                                                                                                                                        |
| escena `fondo_suave`                              | desenfoque fuerte del fondo de ESA escena (el remedio de los clips con mucho detalle)                                                                                                                                                                                           |
| escena `fondo_opacidad`                           | opacidad del fondo de ESA escena (siguiente escalón del crítico si `fondo_suave` no basta)                                                                                                                                                                                      |

Texto: `*así*` sale en dorado. Cada escena dura desde su `en` hasta el `en` de la siguiente.

## Catálogo (12 tipos; `portada` del 9-dic, el resto visto funcionar en el #7 v2)

Campos opcionales entre corchetes. `fondo` (cualquier escena) = foto de fondo al 40 %.

| Tipo         | Campos                                                                                                                                                                                               | Para qué                                                                                                                                                   |
| ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `portada`    | `img`, `cifra{texto}`, `[foco[x,y]]`, `[zoom]`                                                                                                                                                        | **obligatoria como escena 0 en Shorts nuevos** (palanca A, 9-dic). Cara real en plano cercano (`foco` = dónde está la cara en la imagen, fracción; queda a 1/3 de altura) con zoom desde el cuadro 0 y una cifra como único texto, sin animación de entrada ni subtítulos encima. La foto sale de `assets/t/<img>-portada-g0.5.jpg` (gamma 0,5: los retratos de archivo son oscuros). Puerta `portada` en `--auto` (abajo) |
| `foto`       | `img` o `clip`, `[mov], [kicker{texto,en}], [titulo{texto,en}], [sub{texto,en}]`                                                                                                                     | imagen real a sangre con Ken Burns (`mov`: push/pull/izq/der/sube), o metraje real (`clip`) con un empuje suave. `fondo` también admite `{clip, opacidad}` |
| `revelacion` | `linea1{texto}, linea2{texto,en}, [golpe]`                                                                                                                                                           | contraste de 2 líneas + estallido de monedas en `golpe`                                                                                                    |
| `lista`      | `icono: x\|check, items[{texto,en,[marca],[color]}]`                                                                                                                                                 | ✗ que caen (negaciones) o ✓ (receta)                                                                                                                       |
| `titulo`     | `lineas[{texto,en,[estilo],[color],[tam]}], [kicker{texto,en,color}], [contador{linea,valor,en}], [tachar{linea,en}], [icono{tipo:"engranaje",en}], [cheque{monto,en,tachar}], [alarma], [posicion]` | frases fuertes. `estilo`: huge/big/mid/boton; `{n}` en una línea = contador                                                                                |
| `tarjetas`   | `imgs[{img,en}], [titulo{texto,en}], [flujo{texto,en,hasta,contador{desde,valor,etiqueta}}]`                                                                                                         | documentos/certificados que se apilan; monedas que fluyen a un contador                                                                                    |
| `contador3d` | `valor, llega, [prefijo], [columnas], [kicker{texto,en}], [pill{texto,en}]`                                                                                                                          | cifra grande + columnas 3D sincronizadas; aterriza en `llega`. **Máx. 1 por vídeo**                                                                        |
| `curva`      | `serie{mensual,tasa,anios,final}, [fin], [aportado{texto,en}], [area{texto,en}], [etiqueta_max], [ilustrativo], [titulo{texto,en}], [escalas[{texto,en}]], [encoger{en,hasta}]`                      | interés compuesto ILUSTRATIVO; `escalas` = misma curva, otra escala                                                                                        |
| `puntos`     | `n, etiqueta, cuenta{en}, [cae{en,hasta,img,texto}], [atenuar{en,n,texto}]`                                                                                                                          | cartera de N posiciones; una cae, algunas se atenúan                                                                                                       |
| `anios`      | `desde, hasta, cuenta{en}, fin, [kicker], [hitos[[año,texto]]], [etiqueta{texto,en}]`                                                                                                                | línea de años que corre con hitos (hechos históricos)                                                                                                      |
| `cta`        | `a{texto,en}, [o], b{texto,en}, [pregunta{texto,en,fondo}], [botones[{texto,en}]], [sub]`                                                                                                            | UNA dicotomía para comentarios + tarjeta final con movimiento                                                                                              |

Referencia completa y verificada: `video-v2/read-janitor/storyboard.json` (el #7).

## Puertas (en este orden, cada una barata antes que la siguiente)

0. `voz.py` — hasta 3 tomas: mide V1 en cada una con la misma función que el crítico y se queda la mejor. Si ninguna pasa, deja la mejor, sale con código 1 y dice qué frase reescribir; `producir.py` tampoco construye con esas pausas (puerta `pausas`).
1. `construir.py --validar` — clips sin `visto` o sin hoja; esquema, anclas, imágenes declaradas, fuentes de cifras, aviso + `puertas.py` (voz sin subtítulo, pronunciación, pantalla vacía, texto breve, rótulos solapados), repetición, guion y contraste. Reporta todo junto. `producir.py` usa `--sin-contraste`: el contraste tiene su propia puerta tras el build.
2. `hyperframes lint` — 0 errores.
2b. **Portada** (`producir.portada_previa`, solo `--auto` y Shorts nuevos; `puertas.ANTES_DE_PORTADA` exime los anteriores): dos snapshots (0 y 0,5 s) sin render. OCR lee la `cifra` en el cuadro 0, luma ≥ 70 (+3,5 de margen snapshot), contraste ≥ 45, movimiento 0-0,5 s ≥ 4, voz antes de 0,15 s. Calibrada con los 29 publicados (todos fallan; `tests/fixtures/portada_publicados.json`). El guion lo prepara G-PORTADA: protagonista por su nombre + cifra en las 5 primeras palabras.
2c. **Apertura** (Shorts nuevos; `puertas.ANTES_DE_APERTURA` exime los anteriores, por `ref`): la portada termina a los `PORTADA_MAX_S` = 0,9 s y la escena 1 tiene que ser `foto` con `clip` en color (`puertas.apertura_sin_metraje`): el corte y el movimiento del 1.er segundo salen de metraje real. Los clips que empiezan antes de 3 s llevan `broll.GRADO_APERTURA` (más luz y saturación, sin viñeta) en vez del grado de marca; una portada en B/N se vira a cálido (`construir.virar`). Lo mide el crítico (G3, `tools/medir_apertura.py`) sobre el MP4 final.
3. **Contraste WCAG AA** (`hyperframes check`, un instante por escena en pasadas de 5): ningún texto
   ilegible. Solo contraste: su auditoría de maquetación da falsos positivos con capas decorativas.
   Con `--previo`, además: hoja de contactos con un fotograma por escena y por documento, texto sobre documento (bloquea) y L1 (solo avisa: un fotograma por texto da falsos, en el MP4 sí bloquea) leídos en la ventana de cada texto (`critico.muestreo_previo`), y carrusel con `social.revisar_activos` (la historia no: necesita el MP4).
4. Render → `loudnorm` + corrección de pico medida en el archivo (`asegurar_pico`) →
   `tools/medir_loudness.py` (-14 ±1 LUFS, pico < -1) → `tools/medir_ritmo.py --max 2.5`.
5. **Crítico** (`critico.py`, `docs/RUBRICA.md`): medidores sobre el MP4 final + juicio → fallos con
   segundo y escena; `--rondas 2` añade parches y re-render (off por defecto: ninguna ronda ganó a la 0). No publica.
   Qué caza cada puerta y qué no: `docs/CERO-ERRORES.md`.

Lenguaje de edición automático (sale del plan, nadie lo escribe): punch-in de cámara (zoom-cut)
en golpes y palabras `calientes` con 1,8 s de separación mínima, riser→impacto en cada golpe,
franja oscura central sobre imagen/vídeo y sombra en todo texto grande. Avisos de retención al
validar: gancho sin imagen/clip, gancho sin texto antes de 0,8 s, >12 s sin re-gancho.

Color híbrido (26-sep, elegido viendo A/B): metraje moderno en COLOR con grado de marca
(`broll.GRADO_MARCA`), fotos de archivo en duotono; `"duotono": true` en un clip lo pasa a duotono.
Movimiento en todo el vídeo: con clips, los fondos automáticos son clips desenfocados en movimiento
(`OPACIDAD_AUTO_CLIP`, cada reutilización avanza `TRAMO_FONDO` s). Transiciones en los cortes con
whoosh (≥1,2 s entre sí): zoom a través y barridos con desenfoque de movimiento, en `#trans`.

"Todo real, nada genérico" (26-sep): sin clip-art. `contador3d` = número sobre metraje real (fondo
automático al 55 %; `"monedas3d": true` recupera la capa Three.js). `revelacion` y la llegada del
contador llevan temblor de cámara en vez de estallido de monedas. `tarjetas` sin monedas que caen.
`curva` con ejes reales: años en X (`serie.desde_anio` si está VERIFICADO; si no, "Yr N"), dólares
en Y con líneas de referencia (salvo con `escalas`), y un punto que recorre la línea con año y
valor; el área aparece cuando la línea llega.

Nivel documental (26-sep): las fotos de escenas `foto` se convierten solas en clips 2.5D
(`tools/profundidad.py`: mapa de profundidad Depth Anything V2 + remap por píxel; lo cercano se
mueve más que lo lejano, sin huecos). `imagenes.<k>.documento: true` (certificados, periódicos) o
`"parallax": false` en la escena lo desactivan. `musica.pista` = pista real de Commons
(`tools/musica_libre.py`, CC BY/CC0/PD) en lugar de la generada; cama a -20 LUFS antes del ducking.

Sonido real y serie (27-sep): efectos GRABADOS (Commons, catálogo curado en `motor/sfx.json`,
`tools/sfx_libre.py`), sincronizados con lo que se ve. `clips.<k>.sfx` / `imagenes.<k>.sfx` =
suena mientras ese clip/foto está a pantalla completa (ambiente) o al entrar (golpe);
`"sonidos": [{"sfx": "caja", "en": "0:dollars"}]` = golpe anclado a una palabra (el transitorio,
medido por energía, cae EXACTO en la palabra; los ambientes llevan `dur`). Créditos
"Sound effects:" solos en la descripción. `"serie": {"nombre": "...", "ep": N}` = sello bajo la
marca durante el gancho + logo sonoro propio (`assets/logo.wav`, `musica.py logo`, igual en todos
los episodios) + "Serie · Ep. N" y hashtag en la descripción + lista de YouTube al aprobar.

Imagen protagonista y la prueba (1-oct). Medido en #7/#8: luma media 40-46/255 y el 79-87 % del
tiempo texto sobre metraje desenfocado = diapositivas oscuras. Ahora los fondos de las escenas de
texto son el metraje NÍTIDO a plena presencia con sombra local tras el texto (`.scrim`); los clips
con mucho detalle en la banda del texto (`broll.detalle` > `UMBRAL_DETALLE`, p. ej. un teletipo)
van con desenfoque fuerte. `"fondos_nitidos": false` vuelve a lo anterior. La PRUEBA:
`"pruebas": [{"img": "crash", "texto": "stocks crash", "en": "7:so", "marca": "7:collapse", "hasta": "7:sink"}]`
= el documento real a pantalla completa, foco que apaga todo menos la frase, empuje de cámara y
subrayador en `marca`. La caja sale del OCR (`tools/ocr_doc.py`, RapidOCR por tiras, cacheado en
`assets/t/<img>.ocr.json`) sobre la misma imagen que se ve; frase no encontrada = error.

## Aspecto cine (5-nov, opt-in, PROVISIONAL hasta el A/B a ciegas)

`"aspecto": "cine"` sobre `tema: editorial` (`docs/mejora/auditoria.md`, tells 3, 4, 9, 10): la imagen conserva su luz. Una sola viñeta suave solo sobre imagen; la sombra de texto entra y sale con el texto. Los vídeos sin la clave no cambian.

| Clave                                 | Qué                                                                                                                                                |
| ------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| escena `pos`                          | `sup`, `med`, `ter`, `baj`: dónde va el texto de `rotulos` y su sombra local. En `rotulos`, `der` alinea a la derecha y `estilo: dato` usa la mono |
| escena `limpio`                       | `foto` sin texto: sin subtítulos ni marca, solo imagen y voz                                                                                       |
| `clips.x.ligero`, `imagenes.x.ligero` | grado ligero común (`broll.GRADO_LIGERO`), sin tinte ni viñeta. Duotono solo con `archivo: true`                                                   |
| `aviso.completo`                      | el texto largo solo al final (`#avisofin`); `aviso.lineas` es la línea discreta durante el vídeo                                                   |
| marca de `grafica`, `izq`             | etiqueta a la izquierda del punto (para marcas cerca del borde)                                                                                    |

Vídeos nuevos (`errores_seleccion`): sin clichés (capucha, manos en teclado, bitcoin dorado; lee nombre y créditos), máximo 2 usos por fuente, al menos 1 `pruebas` si hay `cifras`. Avisos: más del 70 % con texto grande, más de 3 escenas seguidas con la misma posición. Métricas: `python tools/medir_aspecto.py video-v2/<ref>`.

## Edición sin repetir (5-nov, `motor/edicion.py`)

Vídeo nuevo (con `formato`, sin `legacy` en `video-v2/usado.json`): `construir.py` elige transiciones, cámara, punch,
entrada de texto, efectos y pista evitando lo usado en los vídeos anteriores de la marca. Determinista (sha256 de `ref`),
congelado en `usado.json` tras construir (`--reelegir` lo rehace). `--validar` elige y mide sin escribir.
Corte seco por defecto; transición solo al empezar un bloque de `guion` (cambio de idea), ≥ 3 s entre sí, máx. 5.

| Clave               | Qué                                                                                                                                                   |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `edicion`           | override: `{transiciones: [..], camara: [..], punch, texto, sfx: {nombre: nombre}, motor: {whoosh, impacto, riser}}`. Lo fijado cuenta para la puerta |
| escena `transicion` | id del catálogo o `"corte"` para esa escena                                                                                                           |
| escena `cam`        | movimiento fijo. **`mov` se ignora en vídeos nuevos**: es el campo antiguo y todos los storyboards lo traen                                           |
| `musica.pista.mood` | sin `commons`: elige de `motor/musica.json` con ese mood (tension, oscuro, documental, reflexivo, urgente, neutro). Con `commons` manda la pista      |

Para añadir recursos (motor.js solo interpreta datos, nada de catálogo en JS): `TRANSICIONES`, `CAMARA`, `PUNCH`, `TEXTO` en
`edicion.py`; efectos en `sfx.json` con `rol`, y `python tools/sfx_libre.py verificar`; pistas en `musica.json`, y
`python tools/musica_libre.py verificar`. `impacto`, `impacto_grande`, `riser`, `whoosh`, `tic` y `monedas` se intercambian
solos en `sonidos`, reescalando `vol`; `diegetico` y `ambiente` no (un reloj suena a reloj). `tema: editorial` solo usa
transiciones `sobria`. Repetición entre vídeos: `python tools/medir_parecido.py --tabla video-v2`.
