# Qué hacen los que tienen vistas masivas (9-dic-2026)

Pregunta del usuario: los vídeos no se ven profesionales y no hay vistas ni seguidores; qué hacen de
verdad los canales con vistas masivas, y cómo se llega a monetizar.
Etiquetas: **[medido]** sobre los archivos · **[oficial]** · **[reportado]** blogs · **[suposición]**.

## 1. Método (corrige lo que `VIRALIDAD.md` §4 no podía ver: "no ve el vídeo")

1. YouTube API: 1.075 Shorts de finanzas/dinero de los últimos 90-120 días (35 búsquedas).
2. 18 canales sin cara de historias de dinero/curiosidad, 8k-9,5M subs. De cada uno, sus Shorts de
   7-200 días (hasta 100 por canal) → reparto de vistas y cadencia.
3. **Dentro de cada canal**: 3 éxitos vs 3 fracasos (≥14 días de vida), 14 canales, 84 vídeos.
   Comparar dentro del canal anula el tamaño del canal (el confounder de `VIRALIDAD.md`).
4. Medido sobre el MP4 (360p): `tools/medir_ritmo.py` (tramo quieto), PySceneDetect (cortes),
   primer cuadro (luma, contraste, saturación, colorido Hasler, detalle Canny a 360×640), Whisper
   `base.en` (gancho, palabras/s). Lo mismo sobre nuestros 14 Shorts con ≥30 vistas.
5. Hojas de primer cuadro (t=0,5 s) éxito vs fracaso por canal, revisadas a ojo.

## 2. Hallazgos

### 2.1 Las vistas masivas son una lotería con dado cargado [medido]

| Canal             | Subs | Shorts/sem | Mediana | Máx   | % ≥1M |
| ----------------- | ---- | ---------- | ------- | ----- | ----- |
| TheRealWhy        | 17k  | 4,3        | 78k     | 16,2M | 27 %  |
| Price of a Choice | 218k | 11,3       | 410k    | 22,4M | 31 %  |
| TheWealthMatrix   | 609k | 7,9        | 203k    | 15,9M | 20 %  |
| Peakzmotivation   | 3,2M | 7,9        | 1,9M    | 39,2M | 62 %  |
| The Hidden Truths | 68k  | 7,0        | 44k     | 14,6M | 9 %   |
| AI Uncover        | 49k  | 3,0        | 17k     | 16,6M | 5 %   |

- Con **la misma plantilla** un canal saca 16M y 10k (hojas: Price of a Choice, WealthMatrix,
  School of Hard Knocks son visualmente idénticos en éxitos y fracasos).
- Ninguno publica menos de 3/semana; los de tasa alta publican 7-11/semana.
- Nosotros: 29 Shorts, mediana YouTube 38 vistas, máx 984, 3 subs ganados; "se quedaron" mediana 0,35.

### 2.2 Dentro del canal, el montaje NO separa éxito de fracaso [medido, n=14 canales]

Cortes, duración del plano, tramo quieto, movimiento, duración y palabras/s: éxito > fracaso en
4-9 de 14 canales = azar. **Solo el primer cuadro más luminoso** separa: 11/14 canales
(prueba de signo p≈0,03; luma mediana 92 vs 73). Colorido 10/14 (p≈0,09, no concluyente).

### 2.3 Lo que SÍ separa dentro del canal: la primera frase [medido a ojo sobre transcripciones, n=42 pares]

- **Éxitos**: describen una situación concreta y VISIBLE en pantalla, rara pero de cualquiera:
  "If you put a speed camera on the road, drivers slam on the brakes…" (16,2M) · "This guy called
  the FBI because his backyard grass was too green" (3,1M) · "This Japanese candy is so fragile…" (1,7M).
- **Fracasos**: afirmación abstracta o en retrospectiva: "This man solved the biggest problem in the
  Roman Empire…" (10k) · "This guy created an invention no one believed…" (10k) · "outsmarted a
  billion dollar company" (50k), o un famoso/marca concreta.
- Los éxitos de dinero son **mecanismos de dinero curiosos** (radar que paga a buenos conductores,
  rico vs pobre con un pollo, comprar un edificio de $65M con $1,3M), no noticias ni lecciones.
- Esto es codificación propia, no ciega: PROVISIONAL hasta probarlo con nuestros vídeos.

### 2.4 Nosotros estamos por debajo del SUELO del nicho, no solo de los éxitos [medido]

Mediana del primer cuadro / primer segundo, comparado con los **fracasos** de esos canales:

| Rasgo                         | Sus fracasos | Sus éxitos | Nosotros  |
| ----------------------------- | ------------ | ---------- | --------- |
| Luma (0-255)                  | 73           | 92         | **57**    |
| Saturación                    | 106          | 112        | **69**    |
| Colorido                      | 31           | 36         | **16**    |
| Contraste                     | 56           | 56         | **39**    |
| Detalle (Canny, 360×640)      | 0,10         | 0,11       | **0,036** |
| Movimiento en el 1.er segundo | 11,1         | 10,6       | **3,3**   |
| Cortes en los primeros 3 s    | 1            | 1          | **0**     |
| % del vídeo quieto            | 0,55 %       | 1,3 %      | **6,9 %** |

A ojo: los suyos abren con **personas reales en acción, cara o emoción** y luz de día; los nuestros con
fotos de archivo oscuras, viñeteadas y sin personas (tierra, circuito, Capitolio gris, playa gris).
Eso es lo que el usuario percibe como "no profesional", y coincide con "se quedaron" 0,35: el primer
segundo no para el pulgar. El estilo "documental oscuro" es nuestro, no del nicho.

## 3. Monetización (de `DECISIONES-INVESTIGADAS.md`, fuentes oficiales leídas el 2-dic)

- Shorts pagan ~$0,03-0,33 por 1.000 vistas [reportado]. 10M vistas ≈ $300-3.300.
- Desde 1-feb-2027: el pool de Shorts exige **10M vistas de Shorts/90 días**; entrada al YPP con
  **1.000 subs + horas de largo** o **20M vistas de Shorts/90 días** [oficial].
- El dinero grande es el **largo de finanzas: RPM $5-17** [reportado].
- Camino: Shorts de alto alcance → subs y umbral YPP → largos que cobran. Los Shorts son el motor
  de crecimiento, no la caja.

## 4. Qué cambiar (por impacto esperado; cada uno con su métrica)

1. **Primer cuadro brillante, saturado y con una persona/objeto en acción** (metraje real, nada de foto
   fija oscura en 0-1 s). Puerta medible: luma ≥ 75, colorido ≥ 30, movimiento 1.er s ≥ 8, ≥1 corte
   en 0-3 s. Métrica: "se quedaron" de 0,35 → ≥ 0,50 en los 5 siguientes.
2. **Primera frase = situación concreta y visible**, no tesis abstracta ni noticia. Métrica: misma.
3. **Volumen**: los hits son 5-30 % de los Shorts; a 1/sem tardaríamos 3-20 semanas por hit. Meta
   ≥ 5/semana (la cadencia la decide el usuario: `cadencia-es-del-usuario`).
4. **Temas de dinero con mecanismo curioso universal** (incentivos, trucos, sistemas raros), no
   boletín ni personaje en retrospectiva.
5. Instagram: probar **Trial Reels** (se muestran solo a no seguidores) [reportado].
   API [verificado 9-dic en developers.facebook.com, IG User Media + Content Publishing]: `trial_params`
   en `POST /<IG_USER_ID>/media` ("An optional parameter for publishing trial reels"), con
   `graduation_strategy` `MANUAL` o `SS_PERFORMANCE` (se gradúa sola si rinde bien); exige
   `media_type=REELS`. Ningún campo de IG Media dice si un reel es trial: lo guarda `publish-ig --trial`
   en `production_video.trial` y `meta-sync` lo copia a `production_social.trial` para comparar.
   No verificado: Meta lo documenta en la subida estándar (`video_url`); nosotros usamos la reanudable.

## 5. Lo que este estudio NO puede decir

- 14 canales, 3+3 por canal: señales grandes sí, sutiles no. Correlacional.
- Sin retención de ellos (la API no la da). No mide música ni sonido.
- La lectura de ganchos (2.3) es mía, no ciega.
- Reproducir: scripts en el scratchpad de la sesión del 9-dic (no versionados); datos en
  `research/vistas_masivas.json`.
