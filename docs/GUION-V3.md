# Guion v3: contar con cadena, no con datos sueltos (2-dic-2026, PROVISIONAL)

Qué cambia: el narrador CUENTA una historia real de un personaje con causa-efecto, adelantos concretos,
comparaciones cotidianas e ironía, y remata con un golpe en vez de una pregunta. Nunca aconseja
(YouTube no monetiza "AI-generated hosts offering financial guidance", `docs/DECISIONES-INVESTIGADAS.md`).
Código: `video-v2/motor/guionista.py` (`patrones_v3`, desempate en `elegir`, bloque FORMATO V3 en `--reglas`).
Tests: `tests/test_guionista.py::TestPatronesV3`.

## 1. Diagnóstico con nuestros datos (`data/omega.sqlite`, 2-dic)

| ref           | vistas | se quedaron | retención media | dónde cae más (watch_ratio, frase)                                       |
| ------------- | ------ | ----------- | --------------- | ------------------------------------------------------------------------ |
| huang-exit    | 561    | 35 %        | 78 %            | frases 1-2: 1,35 → 0,94 (contexto: "That chip maker is Nvidia…")         |
| midterm-rally | 497    | 46 %        | 81 %            | frase 3: 1,07 → 0,95 (contexto: "Some feared…")                          |
| ronald-wayne  | 241    | 51 %        | 70 %            | frase 2: 1,15 → 0,83 (currículum: escribió el contrato, dibujó el logo…) |
| average-401k  | 37     | 30 %        | 37 %            | frase 3: 0,55 → 0,27 (estadística de Vanguard)                           |
| holiday-debt  | 30     | 10 %        | 19 %            | sin curva (pocas vistas); gancho = encuesta                              |
| saving-rate   | 20     | 20 %        | 16 %            | sin curva; gancho = cifra macro                                          |

- **Dónde se va la gente:** en la 2.ª-3.ª frase, siempre que esa frase explica (contexto, biografía,
  estadística) en vez de hacer pasar algo. Y en la última: los 3 mejores acaban en pregunta y pierden
  9-21 puntos en esa frase (parte es el final natural del vídeo; no se puede separar con n=3).
- **Qué tienen distinto los buenos:** personaje con nombre + acción con precio ("vendió", "se fue por
  el precio de tu móvil"); los malos no tienen protagonista, solo una cifra. Coincide con lo que ve el
  usuario: personajes + historia bien contada retienen.
- **Lo que comparten todos (también los buenos):** frases sueltas de ~9 palabras sin conectores, una
  por dato. Es un tono de locutor que lee fichas, no de alguien contando algo.

## 2. Referencias externas (método y fuentes)

YouTube Data API (`search` por viewCount + `videos` + `channels`), 24 consultas de historias de dinero,
Shorts ≤90 s, EN, >1 M vistas, canal <2 M subs. De ~170 resultados quedaron 6 narraciones de historia
(el resto: sketches, clips de películas, entrevistas, "cómo ganar dinero"). Ningún vídeo se descargó
(licencia estándar de YouTube): se usaron los **subtítulos automáticos** (yt-dlp `--skip-download
--write-auto-subs`), no Whisper. 3 más dieron HTTP 429 y quedaron fuera. 2 entrevistas (Zuckerberg,
dueño de Bitcoin) se descartaron: no son narración.

| id                                                    | canal (subs)               | vistas | dur  | historia                                           |
| ----------------------------------------------------- | -------------------------- | ------ | ---- | -------------------------------------------------- |
| [0MUxT4jvjSM](https://youtube.com/shorts/0MUxT4jvjSM) | Logically Answered (929 k) | 8,0 M  | 58 s | GoPro y el sueldo de su fundador                   |
| [1mawItWyAyk](https://youtube.com/shorts/1mawItWyAyk) | JustSaySteven (399 k)      | 3,6 M  | 79 s | el becario que salvó a Valve                       |
| [6QA_x2yP4Ck](https://youtube.com/shorts/6QA_x2yP4Ck) | Worldly Past (63 k)        | 5,0 M  | 36 s | auge y caída de 7Up                                |
| [Jv16tA3-YsY](https://youtube.com/shorts/Jv16tA3-YsY) | onca (1,02 M)              | 3,4 M  | 56 s | basurero que ganó la lotería                       |
| [O-DU9Y9ntOY](https://youtube.com/shorts/O-DU9Y9ntOY) | Unravelled by Shan (729 k) | 9,2 M  | 57 s | caída de Byju's                                    |
| [Oz8o2RYFThU](https://youtube.com/shorts/Oz8o2RYFThU) | You Made It (146 k)        | 2,2 M  | 70 s | atraco del túnel en Brasil, contado en 2.ª persona |

## 3. Patrones medidos (mediana refs n=6 vs nuestros guiones n=25)

| patrón                                                                               | refs                                 | nuestros                                                    | regla v3                                         |
| ------------------------------------------------------------------------------------ | ------------------------------------ | ----------------------------------------------------------- | ------------------------------------------------ |
| conectores but/so/then/until/because… por 100 palabras                               | **4,2** (5 de 6 ≥3,6)                | **1,8** (1 de 25 ≥3,5)                                      | P-CADENA ≥3,5                                    |
| palabra del 1.er conector                                                            | **17**                               | **41**                                                      | P-ARRANQUE <30                                   |
| giros (but/however/until/instead…) por minuto                                        | 4,1                                  | 1,8                                                         | (dentro de P-CADENA)                             |
| adelanto concreto ("but then he did something", "one mistake", "somehow")            | 1 (4 de 6 con alguno)                | 0 (0 de 25)                                                 | P-ADELANTO ≥1                                    |
| acaban en pregunta                                                                   | **0 de 6**                           | 17 de 25 contienen "?", los 6 analizados acaban en pregunta | P-FINAL: remate, no pregunta                     |
| comparación con algo cotidiano/famoso ("more than Tim Cook", "as heavy as two cars") | 0,5                                  | 0                                                           | P-COMPARA ≥1                                     |
| velocidad de voz                                                                     | 3,5 pal/s                            | 3,1 (Kokoro)                                                | no se toca aquí (ver límites)                    |
| duración                                                                             | 58 s (36-79)                         | 35 s                                                        | no se toca aquí (ver límites)                    |
| "you" por 100 palabras                                                               | 0,6 (solo el atraco usa 2.ª persona) | 2,4                                                         | G-TU se mantiene (huang y wayne lo usan y ganan) |
| palabras hasta la 1.ª sorpresa                                                       | ~10 (está en la 1.ª frase)           | ~10                                                         | ya lo hacemos: no es la diferencia               |

Puntuación v3 (0-5 patrones): refs mediana **3** (mín. 3), nuestros mediana **1** (máx. 2). Separa los
dos grupos, pero **dentro de nuestros vídeos no predice la retención** (huang-exit, el mejor, saca 0).
Por eso desempata y no bloquea.

Lo que no es lexical (juicio, va en `--reglas`): tono de alguien que cuenta (frases largas encadenadas,
verbos fuertes: "annihilated", "going nuclear"), 1-2 apartes irónicos del narrador sobre lo absurdo
(el ganador de la lotería que dice que fueron sus mejores años; el "congratulations" del atraco), y
un sustantivo filmable por frase para que la escena muestre literalmente lo que se dice.

## 4. Formato "que distrae" (reglas para el que escribe)

1. Gancho = personaje + acción + cifra (ya validado). La 2.ª frase es una ACCIÓN o un conflicto.
2. Cada frase empuja a la siguiente: "so", "but", "then", "because". Nada de fichas sueltas.
3. Un adelanto concreto a mitad ("But then came…", "one mistake"). Los comodines genéricos
   ("you won't believe", "here's the part nobody tells you") siguen prohibidos por G-COMODIN.
4. Una comparación cotidiana para la cifra grande.
5. Narrador con ironía seca, 1-2 veces. Sin burlarse del espectador.
6. Remate: ironía, dato absurdo, frase del protagonista o vuelta al gancho. No pregunta.
7. Siempre real y verificable. Sobre "real o no" (comentario del usuario 2-dic): los datos dicen que
   retiene el personaje y cómo se cuenta, no que sea inventado. En un nicho YMYL, una historia inventada
   presentada como real arriesga la política de contenido engañoso; lo que sí se puede probar es el
   formato del atraco: un caso REAL contado en 2.ª persona ("you rent the house across the street…").

## 5. Prueba: Stefan Mandel antes / después (sin render)

| antes (puertas 9/9, v3 0/5)                                                                       | después v3 (puertas 9/9, v3 5/5)                                                                  |
| ------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| Stefan Mandel, an accountant, won the lottery fourteen times, and luck had nothing to do with it. | Stefan Mandel, an accountant, won the lottery fourteen times, and luck had nothing to do with it. |
| You buy one ticket. He bought every combination.                                                  | You pick six numbers and pray.                                                                    |
| His first win got his family out of Romania.                                                      | So he did the most accountant thing ever: bought every combination.                               |
| In Australia, he repeated it until a new law stopped him.                                         | His first win paid as much as eighteen years of salary, so he left Romania.                       |
| Then Virginia's jackpot hit twenty-seven million.                                                 | In Australia he kept winning until a law blocked him.                                             |
| His team printed millions of tickets and handed in stacks.                                        | But then came Virginia, and a twenty-seven million dollar jackpot.                                |
| He won.                                                                                           | So he ran printers for a month and handed in millions of tickets.                                 |
| That door is closed: lotteries added numbers, and you can't print your own tickets.               | He won. Obviously.                                                                                |
| For you, it's still a losing bet.                                                                 | Don't try it: lotteries added numbers, and you can't print your tickets.                          |
| One Powerball ticket: a one in two hundred ninety-two million shot.                               | The lottery's favorite accountant now lives on an island in the South Pacific.                    |
| So was Mandel a genius, or did the lottery leave a door open?                                     |                                                                                                   |

Hechos nuevos verificados en NPR Planet Money (npr.org/transcripts/659988605): el 1.er premio equivalía a
~18 años de sueldo; imprentas trabajando más de un mes; vive en una isla de Vanuatu (Pacífico Sur).
Archivo: `docs/guiones/stefan-mandel-v3.json` (110 palabras, ≈35 s). El aviso "Not financial advice ·
Lotteries are gambling" del storyboard original se mantiene.

## 6. Límites y siguiente medición

- n=6 referencias, correlacional, subtítulos automáticos (puntuación imperfecta). PROVISIONAL.
- No se cambió duración (85-110) ni velocidad de voz: las refs duran ~58 s y hablan a 3,5 pal/s, pero
  cambiar las dos a la vez con el formato no deja aislar nada. Primero el formato con la misma duración.
- Validación real: publicar Mandel v3 y comparar "se quedaron" y la caída en la frase 2 y en la última
  contra huang-exit/ronald-wayne. Si 3 vídeos v3 no superan la mediana de los personajes (≈46 %), se
  revisan los umbrales.
