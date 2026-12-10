"""Motor v2: storyboard.json + voz medida -> composición HyperFrames lista para renderizar.

    python video-v2/motor/construir.py video-v2/<proyecto>            # valida + genera index.html
    python video-v2/motor/construir.py video-v2/<proyecto> --validar  # TODOS los fallos de una vez, sin render (escribe index.html para medir el contraste)
    ... --reelegir   # vuelve a elegir la edición (edicion.py): ignora la congelada y el `legacy`

Un proyecto es una carpeta con:
    storyboard.json       guion + escenas del catálogo + imágenes + subtítulos/aviso (lo único a mano)
    assets/voice.mp3      la voz (tools/generar_voz.py)
    assets/words.json     tiempos MEDIDOS por palabra (tools/alinear_voz.py -> {text,start,end})

Qué hace, en orden (y por qué en este orden):
  1. VALIDA antes de gastar nada: tipos del catálogo, anclas que resuelven contra la voz real,
     imágenes declaradas, un solo contador3d. Un storyboard roto (a mano o de un LLM) muere aquí
     con un mensaje que dice qué frase y qué palabra, no a los 6 min de render.
  2. Resuelve anclas -> segundos y calcula las ventanas de escena (la escena k dura hasta que
     arranca la k+1; la última, hasta el final de la voz + `cola_s`).
  3. Imágenes: baja de Commons (UNA consulta, licencia filtrada, créditos) y hornea el duotono
     de las que falten. Clips de vídeo (b-roll, `clips`): igual, con tools/broll.py -> MP4
     1080x1920 con el MISMO duotono (LUT 1D) y la duración exacta de su escena.
  4. Genera markup + PLAN (JSON) + música que sigue la forma del guion + sfx en los cortes.
  5. Ducking con carve.mjs (skill hyperframes-audio) DESPUÉS de escribir el HTML.

El catálogo (10 tipos) salió del #7 v2 hecho a mano: cada tipo ya se vio funcionar en un vídeo real.
"""

from __future__ import annotations

import html
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

MOTOR = Path(__file__).resolve().parent
RAIZ = MOTOR.parents[1]
sys.path.insert(0, str(MOTOR))
import serie as motor_serie

sys.path.insert(0, str(RAIZ / "tools"))
sys.path.append(str(RAIZ))  # omega.canales: the channel decides the YMYL notice

import anclas
import edicion
import hfversion
import puertas

from omega import canales

CATALOGO = (
    "portada",
    "foto",
    "revelacion",
    "lista",
    "titulo",
    "tarjetas",
    "contador3d",
    "curva",
    "puntos",
    "anios",
    "cta",
    "grafica",
)
PRE = 0.14  # la escena entra un poco antes de que la voz empiece su frase
# Escenas de TEXTO que, sin `fondo` propio, reciben uno automático: una imagen del propio proyecto
# desenfocada al 30 %. Motivo medido (Grace Groner, 25-sep): 4 de cada 8 fotogramas eran texto
# sobre verde liso = aspecto de diapositiva. Un canal profesional nunca deja el cuadro vacío.
# `contador3d` no (tiene su escena 3D) ni `foto` (ya es imagen). `"fondo": false` lo desactiva.
AUTO_FONDO = {
    "revelacion",
    "lista",
    "titulo",
    "tarjetas",
    "anios",
    "curva",
    "puntos",
    "cta",
    "contador3d",
}
OPACIDAD_TIPO = {
    "contador3d": 0.55
}  # el payoff: metraje real con más presencia detrás del número
OPACIDAD_AUTO = 0.3
OPACIDAD_AUTO_CLIP = (
    0.46  # el metraje desenfocado pesa menos que una foto: algo más de presencia
)
# Imagen protagonista (1-oct): medido en #7/#8, luma media 40-46/255 y el 79-87 % del tiempo era texto
# sobre metraje desenfocado al 46 % = diapositivas oscuras. Ahora el fondo de una escena de texto es
# el metraje NÍTIDO a plena presencia; la legibilidad la da una sombra LOCAL detrás del texto
# (.scrim) y la puerta WCAG, no oscurecer toda la pantalla. `"fondos_nitidos": false` = lo anterior.
OPACIDAD_NITIDO = 1.0
UMBRAL_DETALLE = 16.0  # broll.detalle(): por encima, el fondo nítido se come el texto -> desenfoque suave
TRAMO_FONDO = 2.5  # s: cada reutilización de un clip como fondo arranca más adelante (nunca el mismo plano)
SEP_CORTES = 1.2  # s mínimos entre cortes con whoosh + transición (más seguido marea)
RISER_S = 1.0  # el riser (assets/riser.wav) termina justo en el golpe
MOVS = ("push", "izq", "sube", "der", "pull")
# Cover (palanca A, 9-dic): a close shot of a real face. Zoom starts at ZOOM_PORTADA on frame 0 and grows
# by ZOOM_PORTADA_CRECE, fast first (power2.out: the 0-0.5 s motion is what the gate measures), around `foco`
# (fraction of the image; portraits keep the face high). GAMMA lifts the midtones of the treated photo
# (assets/t): archive portraits are low-key (hetty-green retrato, luma 36); CSS brightness burnt the face to 245.
ZOOM_PORTADA = 1.6
ZOOM_PORTADA_CRECE = 1.2
FOCO_PORTADA = (0.5, 0.3)
CARA_Y = 0.33  # frame height where the face (`foco`) sits: the figure goes below it (m_portada)
# Inline, not in plantilla.tpl: published pages stay byte-identical, and it beats the themes' `.ph .shade`
# (#root.editorial darkened the top 44 %, the face, on hetty-green)
SOMBRA_PORTADA = "linear-gradient(180deg, rgba(10,26,20,0) 50%, rgba(10,26,20,0.55) 70%, rgba(10,26,20,0.35) 100%)"
GAMMA_PORTADA = 0.5
# Opening floor (critic G3, tools/medir_apertura.py, docs/INVESTIGACION-VISTAS-MASIVAS.md 2.4): the niche's
# flops cut within 3 s and move 11/255 in the first second. A still cover cannot: its zoom gave 2.2-4.3 on the
# 6 covers built (volcker-cut 4.0), a cut to footage 33-113 per step. So the cover ends by PORTADA_MAX_S and
# scene 1's footage (puertas.apertura_sin_metraje) makes the cut and the motion inside the first second.
PORTADA_MAX_S = 0.9
APERTURA_S = 3.0  # clips starting before this get broll's bright `apertura` grade, not the dark brand one
# A black-and-white cover cannot reach colourfulness 30 (hetty-green / jesse-livermore portraits + figure: 22).
# Under PORTADA_GRIS raw colourfulness it gets a warm split tone of strength VIRADO_PORTADA: 34-41. PROVISIONAL.
PORTADA_GRIS = 10
VIRADO_PORTADA = 1.5
# GAMMA_PORTADA lifts midtones but desaturates and flattens: warsh 28.4 -> 20.7 colourfulness (G3 floor 30),
# rata grey std 45 -> frame 40 (cover gate 45). Raise the 9:16 crop the viewer sees to these, with margin
# for the frame's overlays and zoom (crop vs frame differed by up to 5 on 3 covers). PROVISIONAL.
PORTADA_COLORIDO_OBJ = 36.0
PORTADA_STD_OBJ = 54.0


class StoryboardError(ValueError):
    pass


# ───────────────────────────── utilidades de texto ─────────────────────────────
# shortcut: set by _html for the page it is building (one build at a time); a parameter if that changes
_PLACA = False


def txt(s: str) -> str:
    """Escapa HTML y convierte *énfasis* en dorado (con placa por línea si la página la lleva)."""
    t = re.sub(r"\*([^*]+)\*", r'<span class="gold">\1</span>', html.escape(s or ""))
    return f'<span class="pl">{t}</span>' if _PLACA else t


def con_placa(sb: dict) -> bool:
    """On unless the storyboard says `texto_placa: false` (every page from before the plate pins it). Never
    from data/omega.sqlite: publishing a ref turned its plate off and changed its page (9-dic)."""
    return bool(sb.get("texto_placa", True))


def nrm(w: str) -> str:
    return re.sub(r"[^a-z0-9'$]", "", w.lower())


def palabras_de(obj) -> set[str]:
    """Todo el texto visible de una escena, normalizado palabra a palabra (para no duplicarlo en
    subtítulos: si la escena ya lo dice escrito, el subtítulo sobra)."""
    out: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("texto", "o", "sub", "kicker", "etiqueta") and isinstance(v, str):
                out |= {nrm(p) for p in v.replace("*", "").split()}
            else:
                out |= palabras_de(v)
    elif isinstance(obj, list):
        for x in obj:
            out |= palabras_de(x)
    return {p for p in out if p}


# ───────────────────────────── validación ─────────────────────────────
def catalogo_sfx() -> dict:
    import sfx_libre

    return sfx_libre.catalogo()


def _validar_sonidos(sb: dict) -> list[str]:
    """Efectos reales (tools/sfx_libre.py): nombres del catálogo curado y forma de `sonidos`."""
    cat, err = catalogo_sfx(), []
    decl = [(f"clip {k!r}", c.get("sfx")) for k, c in (sb.get("clips") or {}).items()]
    decl += [
        (f"imagen {k!r}", i.get("sfx")) for k, i in (sb.get("imagenes") or {}).items()
    ]
    for d, n in decl:
        if n is not None and n not in cat:
            err.append(f"{d}: sfx {n!r} no está en el catálogo ({', '.join(cat)})")
    for j, x in enumerate(sb.get("sonidos") or []):
        if not isinstance(x, dict) or x.get("sfx") not in cat or not x.get("en"):
            err.append(
                f'sonidos[{j}]: {{"sfx": <{"|".join(cat)}>, "en": "frase:palabra"}}'
            )
        elif cat[x["sfx"]]["tipo"] == "ambiente" and not float(x.get("dur", 0)) > 0:
            err.append(f"sonidos[{j}]: {x['sfx']!r} es ambiente: lleva `dur` (s)")
    return err


POSICIONES = ("sup", "med", "ter", "baj")  # top, middle, lower third, bottom


def _validar_aspecto(sb: dict) -> list[str]:
    errores = []
    cine = sb.get("aspecto") == "cine"
    if sb.get("aspecto") not in (None, "cine"):
        errores.append(f'`aspecto` {sb["aspecto"]!r} no existe (solo "cine")')
    for k, s in enumerate(sb.get("escenas") or []):
        if s.get("pos") and s["pos"] not in POSICIONES:
            errores.append(
                f"escena {k}: `pos` {s['pos']!r} no existe ({', '.join(POSICIONES)})"
            )
        if s.get("limpio") and (
            s.get("tipo") != "foto"
            or any(s.get(x) for x in ("rotulos", "titulo", "kicker", "sub"))
        ):
            errores.append(
                f"escena {k}: `limpio` es una `foto` sin texto: quita rótulos y título"
            )
        if (
            cine
            and s.get("tipo") == "foto"
            and any(s.get(x) for x in ("titulo", "kicker", "sub"))
        ):
            errores.append(
                f"escena {k}: con aspecto cine el texto va en `rotulos` (con `pos`)"
            )
    if cine:
        for n, v in (sb.get("imagenes") or {}).items():
            if not v.get("color") and not v.get("archivo"):
                errores.append(
                    f"imagenes.{n}: duotono solo para archivo real: `color` o `archivo`"
                )
        for n, v in (sb.get("clips") or {}).items():
            if v.get("duotono") and not v.get("archivo"):
                errores.append(
                    f"clips.{n}: duotono solo para archivo real: quítalo o marca `archivo`"
                )
    return errores


# Clichés of the niche (auditoría, tell 5). Matched on what is known about the source: file name, Pexels
# slug, credits. Metadata only: looking at a frame is still mandatory.
VETO_CLICHES = re.compile(
    r"(?<![a-z])hood(ed|ie)?(?![a-z])|capucha|hacker|typing|keyboard|teclado|"
    r"gold(en)?[-_ ].{0,12}bitcoin|bitcoin[-_ ].{0,12}gold",
    re.IGNORECASE,
)
MAX_USOS_FUENTE = 2


def errores_seleccion(sb: dict, proy: Path) -> list[str]:
    """Footage selection for new videos: no clichés, at most 2 uses per source, and a real document on
    screen when the video states figures."""
    errores, usos, fichas = [], {}, []
    for p in (proy / "assets").glob("*/creditos.json"):
        fichas += json.loads(p.read_text(encoding="utf-8"))
    for grupo in ("clips", "imagenes"):
        for n, v in (sb.get(grupo) or {}).items():
            texto = f"{v.get('commons', '')} {n} {v.get('desc', '')} " + " ".join(
                f"{f.get('titulo', '')} {f.get('fuente', '')}"
                for f in fichas
                if Path(f.get("archivo", "")).stem == n
            )
            veto = VETO_CLICHES.search(texto)
            if veto:
                errores.append(f"{grupo}.{n}: cliché vetado ({veto.group(0)!r})")
    for s in sb.get("escenas") or []:
        for r in _imagenes_usadas(s) + _clips_usados(s):
            usos[r] = usos.get(r, 0) + 1
    for x in sb.get("pruebas") or []:
        usos[x.get("img")] = usos.get(x.get("img"), 0) + 1
    errores += [
        f"fuente {n!r} usada {u} veces (máx. {MAX_USOS_FUENTE}): metraje nuevo para cada idea"
        for n, u in usos.items()
        if u > MAX_USOS_FUENTE
    ]
    if sb.get("cifras") and not sb.get("pruebas"):
        errores.append(
            "hay `cifras` y ninguna `pruebas`: enseña el documento real (mínimo 1)"
        )
    # plan() sums both lists, so the motor riser+thud play twice and bury the voice
    import guionista

    if proy.name not in guionista.refs_publicadas():  # published pages must not change
        en_escena = {s.get("golpe") for s in sb.get("escenas") or [] if s.get("golpe")}
        errores += [
            f"golpe {g!r} ya está en su escena (`golpe`): quítalo de `golpes` o sonará doble"
            for g in sb.get("golpes") or []
            if g in en_escena
        ]
    return errores


# px per style in the base template (.rot.big/.rot.huge; .rot.mid falls back to .mid at 104 px)
_ROT_PX = {"mid": 104, "big": 92, "huge": 130, "mega": 230}
ROT_ANCHO = 980  # .rot spans left/right 50 px of the 1080 px scene


def alto_rotulo(r: dict) -> int:
    """Estimated px height of a rotulo, wrapped lines included.
    shortcut: Anton capitals average ~0.42 em, base theme only (validar skips `aspecto: cine`, whose
    editorial serif is smaller); measure that theme if a cine video starts stacking tops."""
    px = int(r.get("tam") or _ROT_PX.get(r.get("estilo", "huge"), 130))
    letras = len(r["texto"].replace("*", ""))
    return px * max(1, int(-(-letras * 0.42 * px // ROT_ANCHO)))


def _rotulos_solapados(s: dict) -> list[str]:
    """Rotulos stacked by hand with `top` that would overlap once a line wraps (E11)."""
    rs = sorted(
        (r for r in s.get("rotulos") or [] if "top" in r), key=lambda r: r["top"]
    )
    return [
        f"rótulo {a['texto']!r} (top {a['top']}, ~{alto_rotulo(a)} px) pisa a {b['texto']!r} (top {b['top']}): baja el segundo `top`"
        for a, b in itertools.pairwise(rs)
        if b["top"] - a["top"] < alto_rotulo(a)
    ]


def bajo_el_aviso(p: dict) -> list[str]:
    """16:9 only (E12): the YMYL notice plate sits over the bottom plate of a `foto` (kicker/sub)."""
    return [
        f"escena {k} (foto): su kicker/sub queda bajo la placa del aviso ({a:.1f}-{b:.1f}s): quítalo o pásalo a `rotulos`"
        for k, s in enumerate(p["escenas"])
        if s["tipo"] == "foto" and (s.get("kicker") or s.get("sub"))
        for a, b in (p.get("aviso") or {}).get("ventanas") or []
        if s["t0"] < b and a < s["t1"]
    ]


def validar(sb: dict, words: list[dict]) -> list[str]:
    errores = []
    esc = sb.get("escenas") or []
    if not esc:
        errores.append("storyboard sin `escenas`")
    imgs = set((sb.get("imagenes") or {}).keys())
    clips = sb.get("clips") or {}
    for nombre, c in clips.items():
        if not (c.get("commons") or c.get("pexels")):
            errores.append(
                f"clip {nombre!r}: declara `commons` (File:...webm) o `pexels` (id)"
            )
        if float(c.get("desde", 0)) < 0:
            errores.append(f"clip {nombre!r}: `desde` negativo")
    n3d = 0
    for k, s in enumerate(esc):
        tipo = s.get("tipo")
        if tipo not in CATALOGO:
            errores.append(
                f"escena {k}: tipo {tipo!r} no existe (catálogo: {', '.join(CATALOGO)})"
            )
            continue
        if "en" not in s:
            errores.append(f"escena {k} ({tipo}): falta `en`")
        n3d += tipo == "contador3d"
        for ref in _imagenes_usadas(s):
            if ref not in imgs:
                errores.append(
                    f"escena {k} ({tipo}): imagen {ref!r} no declarada en `imagenes`"
                )
        for ref in _clips_usados(s):
            if ref not in clips:
                errores.append(
                    f"escena {k} ({tipo}): clip {ref!r} no declarado en `clips`"
                )
        foco = s.get("foco", FOCO_PORTADA)
        if tipo == "portada" and (
            k
            or not s.get("img")
            or not str((s.get("cifra") or {}).get("texto", "")).strip()
            or not (
                isinstance(foco, list | tuple)
                and len(foco) == 2
                and all(isinstance(v, int | float) and 0 <= v <= 1 for v in foco)
            )
            or not isinstance(s.get("zoom", ZOOM_PORTADA), int | float)
        ):
            errores.append(
                f'escena {k} (portada): solo la escena 0, {{"img": <cara real>, "cifra": {{"texto": "$8 million"}}, [foco: [x, y] en 0-1], [zoom: número]}}'
            )
        if tipo == "foto" and bool(s.get("img")) == bool(s.get("clip")):
            errores.append(f"escena {k} (foto): lleva `img` O `clip` (uno de los dos)")
        if sb.get("aspecto") != "cine":
            errores += [f"escena {k} ({tipo}): {e}" for e in _rotulos_solapados(s)]
    if n3d > 1:
        errores.append("más de un `contador3d`: la capa 3D es única por vídeo")
    errores += _validar_sonidos(sb)
    errores += edicion.errores_manual(sb, catalogo_sfx())
    errores += _validar_aspecto(sb)
    for j, x in enumerate(sb.get("pruebas") or []):
        if (
            not isinstance(x, dict)
            or x.get("img") not in imgs
            or not str(x.get("texto", "")).strip()
            or not x.get("en")
        ):
            errores.append(
                f'pruebas[{j}]: {{"img": <declarada en imagenes>, "texto": "frase del documento", "en": ancla, ["marca"], ["hasta"]}}'
            )
    for k, s in enumerate(esc):
        if s.get("tipo") == "grafica":
            lineas = s.get("lineas") or []
            if len(s.get("avance") or []) < 2 or not lineas:
                errores.append(
                    f"escena {k} (grafica): necesita `lineas` y al menos 2 pasos en `avance`"
                )
            for ln in lineas:
                x = [p[0] for p in ln.get("puntos") or []]
                if len(x) < 2 or x != sorted(x):
                    errores.append(
                        f"escena {k} (grafica): `{ln.get('nombre')}` necesita `puntos` [[año, valor], ...] en orden"
                    )
    sr = sb.get("serie")
    if sr is not None and not (
        isinstance(sr, dict)
        and str(sr.get("nombre", "")).strip()
        and isinstance(sr.get("ep"), int)
    ):
        errores.append('`serie` = {"nombre": "...", "ep": <entero>}')
    try:
        anclas.resolver(sb, words)
    except anclas.AnclaError as e:
        errores.append(str(e))
    sueltas = [a for par in (sb.get("aviso") or {}).get("ventanas") or [] for a in par]
    sueltas += list(sb.get("golpes") or []) + list(
        (sb.get("musica") or {}).get("oscuro") or []
    )
    sueltas += [str(x) for x in (sb.get("subtitulos") or [])]
    sueltas += [
        x["en"] for x in sb.get("sonidos") or [] if isinstance(x, dict) and x.get("en")
    ]
    sueltas += [x["en"] for x in (sb.get("musica") or {}).get("arco") or []]
    sueltas += [x["en"] for x in (sb.get("voz") or {}).get("ride") or []]
    sueltas += [
        x[k]
        for x in sb.get("pruebas") or []
        if isinstance(x, dict)
        for k in ("en", "marca", "hasta")
        if x.get(k)
    ]
    for a in sueltas:
        try:
            anclas.t(words, a)
        except anclas.AnclaError as e:
            errores.append(str(e))
    tiempos = []
    for k, s in enumerate(esc):
        try:
            tiempos.append(anclas.t(words, s["en"]) if "en" in s else None)
        except anclas.AnclaError:
            tiempos.append(None)
    for k in range(1, len(tiempos)):
        if (
            tiempos[k] is not None
            and tiempos[k - 1] is not None
            and tiempos[k] <= tiempos[k - 1]
        ):
            errores.append(
                f"escena {k}: empieza ({tiempos[k]:.2f}s) antes o a la vez que la {k - 1} ({tiempos[k - 1]:.2f}s)"
            )
    for c in sb.get("cifras") or []:
        if not str(c.get("fuente", "")).startswith("http"):
            errores.append(
                f"cifra {c.get('dato')!r} sin `fuente` (URL): en un canal YMYL cada número lleva su fuente"
            )
    if (
        (sb.get("cifras") or sb.get("aviso"))
        and not (sb.get("aviso") or {}).get("lineas")
        and canales.cargar()["aviso_ymyl"]
    ):
        errores.append("hay cifras pero no `aviso.lineas` (aviso YMYL obligatorio)")
    return errores


# Tipos con movimiento continuo propio (Ken Burns, contador, 3D, años que corren): no se quedan
# quietos aunque no haya eventos anclados dentro.
_CONTINUOS = {"portada", "foto", "contador3d", "anios", "curva", "puntos", "tarjetas"}


# s tras la voz. 0.6 cortaba la tarjeta final: sus botones entran hasta fin+0.55 s, así que se veía
# completa ~0.05 s (el usuario lo notó en varios vídeos, 28-oct). 1.5 = ~1 s de tarjeta asentada;
# 3 s de cola restaban % visto.
COLA_S = 1.5
VOZ_MAX = (
    42.0  # s: la franja que más retiene es 20-45 s (media de un Short ~33 s, 2026)
)
REGANCHO_MAX = 12.0  # s sin golpe/revelación dentro de la voz: la curva del canal cae entre 3 y 20 s


def avisos_retencion(p: dict) -> list[str]:
    """Reglas de Short profesional que se pueden MEDIR en el plan (avisos, no errores: el guion
    puede tener un buen motivo). Gancho con imagen en movimiento y texto en <0,8 s; re-gancho
    (golpe, impacto o revelación) al menos cada REGANCHO_MAX s."""
    avisos, e0 = [], p["escenas"][0]
    if e0["tipo"] not in ("foto", "portada") and not e0.get("fondo"):
        avisos.append(
            "gancho sin imagen: la escena 0 debería ser `foto` (mejor con `clip`) — el primer segundo decide el scroll"
        )
    elif e0["tipo"] == "foto" and not e0.get("clip"):
        avisos.append(
            "gancho con foto fija: un `clip` (b-roll en movimiento) frena mejor el scroll"
        )
    textos = [
        e0[k]["en"]
        for k in ("kicker", "titulo", "sub")
        if isinstance(e0.get(k), dict) and "en" in e0[k]
    ] + [r["en"] for r in e0.get("rotulos") or [] if "en" in r]
    textos += [x["en"] for x in e0.get("lineas") or [] if "en" in x]
    if e0["tipo"] == "portada":  # the figure is there on frame 0
        textos.append(0.0)
    if isinstance(e0.get("linea1"), dict):  # revelacion: linea1 opens with the scene
        textos.append(e0["linea1"].get("en", e0.get("en", 0)))
    if not textos or min(textos) > 0.3:
        avisos.append(
            f'el gancho no pone texto desde el primer fotograma ({min(textos):.2f}s): ancla con "0-0.4" — '
            "lo que ve quien hace scroll es el fotograma 0"
            if textos
            else "el gancho no tiene texto en pantalla (kicker/titulo)"
        )
    if p["fin_voz"] > VOZ_MAX:
        avisos.append(
            f"voz de {p['fin_voz']:.0f}s (> {VOZ_MAX:.0f}s): recorta el guion a ~85-110 palabras (20-45 s es lo que más retiene)"
        )
    marcas = sorted(
        {
            0.0,
            p["fin_voz"],
            *p["golpes"],
            *p["impactos"],
            *(s["t0"] for s in p["escenas"] if s["tipo"] == "revelacion"),
        }
    )
    marcas = [t for t in marcas if 0 <= t <= p["fin_voz"]]
    for a_, b_ in itertools.pairwise(marcas):
        if b_ - a_ > REGANCHO_MAX:
            avisos.append(
                f"{b_ - a_:.0f}s sin re-gancho ({a_:.1f}-{b_:.1f}s): mete un giro, una cifra nueva o una `revelacion`"
            )
    pct = pct_texto_grande(p)
    if pct > MAX_TEXTO_GRANDE:
        avisos.append(
            f"{pct:.0f} % del tiempo con texto grande (> {MAX_TEXTO_GRANDE}): deja planos sin texto que respiren"
        )
    racha, ant = 0, None
    for s in p["escenas"]:
        pos = posicion_texto(s)
        racha = racha + 1 if pos is not None and pos == ant else int(pos is not None)
        ant = pos
        if racha == MAX_MISMA_POSICION + 1:
            avisos.append(
                f"más de {MAX_MISMA_POSICION} escenas seguidas con el texto en la misma posición ({pos}): varía la composición"
            )
    return avisos


MAX_TEXTO_GRANDE = 70  # % of the video
MAX_MISMA_POSICION = 3


def posicion_texto(s: dict) -> str | None:
    """Where a scene's big text sits; None = no big text. Scene types without `pos` are centred."""
    if s["tipo"] in ("foto", "grafica"):
        if not s.get("rotulos") and not s.get("titulo"):
            return None
        return s.get("pos") or ("centro" if s.get("titulo") else "sup")
    return s.get("posicion") or "centro"


def _ventanas_texto(s: dict) -> list[tuple[float, float]]:
    """Seconds of a scene covered by big text."""
    if s["tipo"] in ("foto", "grafica"):
        out = [
            (r.get("en", s["t0"]), r.get("hasta", s["t1"]))
            for r in s.get("rotulos") or []
        ]
        if s.get("titulo"):
            out.append((s["titulo"].get("en", s["t0"]), s["t1"]))
        return [(max(a, s["t0"]), min(b, s["t1"])) for a, b in out]
    return [(s["t0"], s["t1"])]


def pct_texto_grande(p: dict) -> float:
    """% of the video with big text on screen (merging overlapping windows)."""
    v = sorted(w for s in p["escenas"] for w in _ventanas_texto(s) if w[1] > w[0])
    total, fin = 0.0, 0.0
    for a, b in v:
        a = max(a, fin)
        if b > a:
            total, fin = total + b - a, b
    return 100 * total / p["D"]


def huecos_estaticos(p: dict, maximo: float = 2.5) -> list[str]:
    """Aviso BARATO antes del render: tramos de más de `maximo` s sin ningún evento anclado en
    escenas sin movimiento propio. Es un proxy (la puerta real es tools/medir_ritmo.py sobre el
    MP4), pero habría cazado en <1 s el CTA de Grace Groner que se comió 5 min de render: 4,6 s
    con solo "HOLD" en pantalla mientras la voz decía una frase larga."""
    avisos = []
    for k, s in enumerate(p["escenas"]):
        if s["tipo"] in _CONTINUOS or s.get("fondo"):
            continue
        fin = min(
            s["t1"], p["fin_voz"]
        )  # tras la voz, la tarjeta final tiene su propio movimiento
        t = sorted({s["t0"], fin} | {x for x in _tiempos(s) if s["t0"] <= x <= fin})
        for a, b in itertools.pairwise(t):
            if b - a > maximo:
                avisos.append(
                    f"escena {k} ({s['tipo']}): {b - a:.1f}s sin nada nuevo ({a:.1f}-{b:.1f}s) — "
                    "añade un elemento anclado o parte la frase en otra escena"
                )
    return avisos


def _tiempos(obj) -> list[float]:
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in anclas.CLAVES and isinstance(v, (int, float)):
                out.append(float(v))
            else:
                out += _tiempos(v)
    elif isinstance(obj, list):
        for x in obj:
            out += _tiempos(x)
    return out


def _imagenes_usadas(s: dict) -> list[str]:
    refs = []
    if s.get("tipo") in ("foto", "portada"):
        refs.append(s.get("img"))
    f = s.get("fondo")
    if f:
        refs.append(f if isinstance(f, str) else f.get("img"))
    refs += [c.get("img") for c in s.get("imgs") or []]
    if (s.get("cae") or {}).get("img"):
        refs.append(s["cae"]["img"])
    if (s.get("pregunta") or {}).get("fondo"):
        refs.append(s["pregunta"]["fondo"])
    return [r for r in refs if r]


def _clips_usados(s: dict) -> list[str]:
    refs = [s.get("clip")] if s.get("tipo") == "foto" else []
    if isinstance(s.get("fondo"), dict):
        refs.append(s["fondo"].get("clip"))
    return [r for r in refs if r]


# ───────────────────────────── markup por tipo ─────────────────────────────
def rotulos_html(s, id_):
    p = f" p-{s['pos']}" if s.get("pos") else ""

    def pos(r):
        e = "".join(
            f"{c}:{r[k]}px;"
            for k, c in (("top", "top"), ("tam", "font-size"))
            if r.get(k)
        )
        return f' style="{e}"' if e else ""

    return "".join(
        f'<div class="rot {r.get("estilo", "huge")} {r.get("color", "ink")}{p}{" der" if r.get("der") else ""}" id="{id_}-r{k}"{pos(r)}>{txt(r["texto"])}</div>'
        for k, r in enumerate(s.get("rotulos") or [])
    )


def _lerp(puntos: list[tuple[float, float]]) -> str:
    """Piecewise-linear value of t as an ffmpeg expression."""
    e = str(puntos[-1][1])
    for (a, va), (b, vb) in reversed(list(itertools.pairwise(puntos))):
        e = f"if(lt(t,{b}),{va}+({vb}-{va})*(t-{a})/{b - a:.3f},{e})"
    return e


def hornear_arco(bed: Path, arco: list[dict], words: list[dict]) -> None:
    """Shape the bed: gain in dB plus an open/dark crossfade (lowpass 1100 Hz), both anchored to words."""
    pts = [(round(anclas.t(words, x["en"]), 3), x) for x in arco]
    g = _lerp(
        [(t, x["db"]) for t, x in pts if "db" in x] or [(0, 0)]
    )  # no db: unity gain
    ab = _lerp(
        [(t, x["abre"]) for t, x in pts if "abre" in x] or [(0, 1)]
    )  # no abre: fully open
    tmp = bed.with_suffix(".tmp.wav")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(bed),
            "-filter_complex",
            (
                "[0:a]aresample=48000,asetnsamples=256,asplit=2[a][o];"
                f"[a]volume='pow(10,({g})/20)*({ab})':eval=frame[x];"
                f"[o]lowpass=f=1100,volume='pow(10,({g})/20)*(1-({ab}))':eval=frame[y];"
                "[x][y]amix=inputs=2:normalize=0"
            ),
            "-c:a",
            "pcm_s16le",
            str(tmp),
        ],
        check=True,
    )
    tmp.replace(bed)


def m_foto(s, id_):
    k = (
        f'<div id="{id_}-kicker" class="kicker plate" style="font-size:44px">{txt(s["kicker"]["texto"])}</div>'
        if s.get("kicker")
        else ""
    )
    sub = (
        f'<div id="{id_}-sub" class="sub plate" style="color:var(--ink);margin-top:14px">{txt(s["sub"]["texto"])}</div>'
        if s.get("sub")
        else ""
    )
    t = (
        f'<div class="stack"><div id="{id_}-titulo" class="huge shadow">{txt(s["titulo"]["texto"])}</div></div>'
        if s.get("titulo")
        else ""
    )
    scrim = (
        f'<div class="tscrim {s["pos"]}" id="{id_}-ts"></div>'
        if s.get("pos") and s.get("rotulos")
        else ""
    )
    return (
        t
        + (f'<div class="stack abajo">{k}{sub}</div>' if k or sub else "")
        + scrim
        + rotulos_html(s, id_)
    )


def m_portada(s, id_):
    """No entrance (motor.js animates nothing here): the figure is on screen from frame 0."""
    return (
        f'<div class="stack" style="top:1060px;height:480px"><div id="{id_}-cifra" class="huge gold shadow">'
        f"{txt(s['cifra']['texto'])}</div></div>"
    )


def m_revelacion(s, id_):
    return (
        f'<div class="stack"><div id="{id_}-l1" class="mid mute" style="margin-bottom:50px">{txt(s["linea1"]["texto"])}</div>'
        f'<div id="{id_}-l2" class="huge gold shadow">{txt(s["linea2"]["texto"])}</div></div>'
    )


_X = (
    '<path pathLength="1" d="M18 18 L82 82" /><path pathLength="1" d="M82 18 L18 82" />'
)
_CHECK = '<path pathLength="1" d="M20 52 L42 74 L80 28" />'


def m_lista(s, id_):
    ic = s.get("icono", "check")
    filas = "".join(
        f'<div class="row {ic}" id="{id_}-i{k}"><svg class="mk" viewBox="0 0 100 100">{_X if ic == "x" else _CHECK}</svg>'
        f'<div class="tx {it.get("color", "")}">{txt(it["texto"])}</div></div>'
        for k, it in enumerate(s["items"])
    )
    return f'<div class="stack">{filas}</div>'


_GEAR = (
    '<circle cx="50" cy="50" r="17" /><path d="M50 8 L50 22 M50 78 L50 92 M8 50 L22 50 M78 50 L92 50 '
    'M20 20 L30 30 M70 70 L80 80 M80 20 L70 30 M30 70 L20 80" /><circle cx="50" cy="50" r="31" />'
)


def m_titulo(s, id_):
    partes = []
    if s.get("icono"):
        partes.append(
            f'<svg class="gear" id="{id_}-ico" viewBox="0 0 100 100">{_GEAR}</svg>'
        )
    if s.get("kicker"):
        partes.append(
            f'<div id="{id_}-k" class="kicker {s["kicker"].get("color", "")}">{txt(s["kicker"]["texto"])}</div>'
        )
    tachar = (s.get("tachar") or {}).get("linea")
    for k, l in enumerate(s.get("lineas") or []):
        estilo = l.get("estilo", "big")
        t = txt(l["texto"])
        if s.get("contador") and s["contador"].get("linea") == k:
            t = t.replace("{n}", f'<span id="{id_}-n">0</span>')
        cls = "boton" if estilo == "boton" else f"{estilo} {l.get('color', '')} shadow"
        tam = f' style="font-size:{int(l["tam"])}px"' if l.get("tam") else ""
        strike = f'<div class="strike" id="{id_}-t{k}"></div>' if tachar == k else ""
        partes.append(
            f'<div class="linea" id="{id_}-l{k}"><div class="{cls}"{tam}>{t}</div>{strike}</div>'
        )
    if s.get("cheque"):
        c = s["cheque"]
        partes.append(
            f'<div class="cheque" id="{id_}-cheque"><div class="r"><span>{txt(c.get("etiqueta", "PAYCHECK"))}</span>'
            f'<span>WEEKLY</span></div><div class="amt">{txt(c["monto"])}</div><div class="strike"></div></div>'
        )
    scan = f'<div class="scan" id="{id_}-scan"></div>' if s.get("alarma") else ""
    pos = {"arriba": " arriba", "abajo": " abajo"}.get(s.get("posicion", ""), "")
    return f'<div class="stack{pos}">{"".join(partes)}</div>{scan}'


def m_tarjetas(s, id_):
    out = ""
    if s.get("titulo"):
        out += f'<div id="{id_}-tit" class="tag gold" style="top:220px;left:0;right:0;text-align:center">{txt(s["titulo"]["texto"])}</div>'
    out += "".join(
        f'<div class="cert" id="{id_}-c{k}"><img src="assets/t/{c["img"]}.jpg" alt="" /></div>'
        for k, c in enumerate(s["imgs"])
    )
    if s.get("flujo"):
        f = s["flujo"]
        out += f'<div id="{id_}-flujo" class="tag green" style="top:880px;left:0;right:0;text-align:center">{txt(f["texto"])}</div>'
        if f.get(
            "contador"
        ):  # opcional: sin un número real verificable, no se inventa uno
            out += (
                f'<div class="cnt" id="{id_}-cnt"><div class="n"><span id="{id_}-cntn">{f["contador"]["desde"]}</span></div>'
                f'<div class="sub" style="margin-top:0">{txt(f["contador"].get("etiqueta", ""))}</div></div>'
            )
    return out


def m_contador3d(s, id_):
    k = (
        f'<div id="{id_}-k" class="kicker" style="position:absolute;top:250px;width:100%">{txt(s["kicker"]["texto"])}</div>'
        if s.get("kicker")
        else ""
    )
    p = (
        (
            f'<div style="position:absolute;top:560px;width:100%;text-align:center"><span class="pill line" id="{id_}-pill">'
            f"{txt(s['pill']['texto'])}</span></div>"
        )
        if s.get("pill")
        else ""
    )
    # Sin monedas 3D por defecto (26-sep, "todo real"): el número va sobre metraje real (fondo
    # automático). `"monedas3d": true` recupera la capa Three.js.
    capa3d = (
        '<canvas id="three-layer" width="1080" height="1920"></canvas>'
        if s.get("monedas3d")
        else ""
    )
    return f'{capa3d}{k}<div class="money" id="{id_}-money">{s.get("prefijo", "$")}0</div>{p}'


def serie(sr: dict) -> list[tuple[float, float]]:
    """Curva ILUSTRATIVA de interés compuesto mensual, rematada en la cifra redonda `final`.
    `inicial` = pago único al principio (Grace Groner: $180 en 1935); `mensual` = aporte periódico."""
    r, v = sr["tasa"] / 12, float(sr.get("inicial", 0))
    out = [(0.0, v)]
    for m in range(1, int(sr["anios"] * 12) + 1):
        v = v * (1 + r) + sr.get("mensual", 0)
        if m % 6 == 0:
            out.append((m / 12, v))
    k = sr.get("final", out[-1][1]) / out[-1][1]
    return [(a, x * k) for a, x in out]


def _compacto(v: float) -> str:
    """$7,200,000 -> $7.2M; $72,000 -> $72K (etiquetas de eje, como en una gráfica financiera)."""
    for d, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if v >= d:
            x = v / d
            return (
                f"${x:.1f}{suf}".replace(".0" + suf, suf)
                if x < 100
                else f"${x:.0f}{suf}"
            )
    return f"${v:.0f}"


def ticks_anios(anios: float, desde: int | None) -> list[tuple[float, str]]:
    """Marcas del eje X: cada 10/15/20 años según el tramo. Con `desde_anio` (verificado en la
    historia), años de calendario; sin él, relativos ("Yr 15") — nunca se inventa una fecha."""
    paso = 10 if anios <= 40 else 15 if anios <= 90 else 20
    out, a = [], 0
    while a <= anios + 1e-9:
        out.append(
            (a, str(desde + a) if desde else ("Yr 0" if a == 0 else f"Yr {a:g}"))
        )
        a += paso
    if out[-1][0] < anios - paso * 0.4:  # el último año real siempre visible
        out.append((anios, str(desde + int(anios)) if desde else f"Yr {anios:g}"))
    elif out[-1][0] != anios:
        out[-1] = (anios, str(desde + int(anios)) if desde else f"Yr {anios:g}")
    return out


def m_curva(s, id_):
    """Gráfica con ejes REALES (26-sep, "nada genérico"): años en X, dólares en Y con líneas de
    referencia, y un punto que recorre la línea con año y valor. La serie sigue siendo el cálculo
    ILUSTRATIVO (el aviso lo dice); no se marcan crisis sobre una línea que no cae."""
    W, H = 860, 620
    sr = s["serie"]
    pts = serie(sr)
    top = pts[-1][1]
    xy = [(a / sr["anios"] * W, H - v / top * H) for a, v in pts]
    linea = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    area = linea + f" L{W},{H} L0,{H} Z"
    aport = sr.get("mensual", 0) * 12 * sr["anios"] + sr.get("inicial", 0)
    py = H - aport / top * H
    desde = sr.get("desde_anio")
    ejes = "".join(
        f'<line class="tickl" x1="{a / sr["anios"] * W:.1f}" y1="{H}" x2="{a / sr["anios"] * W:.1f}" y2="{H + 14}" />'
        f'<text class="tick" x="{a / sr["anios"] * W:.1f}" y="{H + 52}" text-anchor="middle">{lab}</text>'
        for a, lab in ticks_anios(sr["anios"], desde)
    )
    con_valores = not s.get(
        "escalas"
    )  # "Same engine. Any size." cambia la escala a propósito
    if con_valores:
        ejes += "".join(
            f'<line class="grid" x1="0" y1="{H - f * H:.1f}" x2="{W}" y2="{H - f * H:.1f}" />'
            f'<text class="tick" x="{W - 6}" y="{H - f * H - 12:.1f}" text-anchor="end">{_compacto(top * f)}</text>'
            for f in ((0.5,) if s.get("etiqueta_max") else (0.5, 1.0))
        )  # sin duplicar la etiqueta grande
    # punto que recorre la línea: posiciones y valores muestreados para el runtime (seek-safe)
    s["curva_pts"] = [
        [round(x, 1), round(y, 1), round(v), round((desde or 0) + a, 2)]
        for (x, y), (a, v) in zip(xy, pts)
    ]
    s["curva_desde"] = desde
    s["curva_valores"] = con_valores
    out = (
        f'<svg class="chart" id="{id_}-svg" viewBox="0 0 {W} {H}"><defs><linearGradient id="gArea" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="#d8b25a" stop-opacity="0.75" /><stop offset="1" stop-color="#d8b25a" stop-opacity="0.05" /></linearGradient></defs>'
        f'{ejes}<line class="axis" x1="0" y1="{H}" x2="{W}" y2="{H}" /><path class="area" id="{id_}-area" d="{area}" />'
        f'<path class="curve" id="{id_}-curve" pathLength="1" d="{linea}" />'
        + (
            f'<line class="paid" id="{id_}-paid" x1="0" y1="{H}" x2="{W}" y2="{py:.1f}" />'
            if s.get("aportado")
            else ""
        )
        + f'<g id="{id_}-ph" class="playhead"><circle r="16" class="halo" /><circle r="9" class="dot" /></g>'
        + f'<text id="{id_}-phl" class="phl" text-anchor="middle"></text></svg>'
    )
    if s.get("ilustrativo"):
        out += f'<div class="tag mute" id="{id_}-ill" style="top:250px;right:90px;font-size:26px">Illustrative</div>'
    if s.get("aportado"):
        out += f'<div class="tag green" id="{id_}-ap" style="top:1030px;left:110px">{txt(s["aportado"]["texto"])}</div>'
    if s.get("area"):
        out += f'<div class="tag ink" id="{id_}-ar" style="top:600px;left:150px;right:150px;text-align:center;font-size:52px">{txt(s["area"]["texto"])}</div>'
    if s.get("titulo"):
        out += f'<div class="tag gold" id="{id_}-tit" style="top:250px;left:0;right:0;text-align:center;font-size:52px">{txt(s["titulo"]["texto"])}</div>'
    escalas = s.get("escalas") or (
        [{"texto": s["etiqueta_max"]}] if s.get("etiqueta_max") else []
    )
    top_css = 330 if s.get("titulo") else 320
    out += "".join(
        f'<div class="tag gold" id="{id_}-e{k}" style="top:{top_css}px;right:100px;font-size:48px">{txt(e["texto"])}</div>'
        for k, e in enumerate(escalas)
    )
    s["escalas"] = escalas
    return out


def m_puntos(s, id_):
    # "95 companies" at 190px wrapped onto the dot grid (E17): fit the line to the 1080px frame
    tam = min(190, 2090 // (len(s.get("etiqueta", "")) + 3))
    nowrap = (
        ";white-space:nowrap" if tam < 190 else ""
    )  # unchanged HTML for labels that fit
    out = (
        f'<div id="{id_}-num" style="position:absolute;top:280px;width:100%;text-align:center"><div class="huge" style="font-size:{tam}px{nowrap}">'
        f'<span id="{id_}-n">0</span> <span class="gold">{txt(s.get("etiqueta", ""))}</span></div></div><div class="dots" id="{id_}-dots"></div>'
    )
    c = s.get("cae") or {}
    if c.get("img"):
        out += f'<div class="card" id="{id_}-card"><img src="assets/t/{c["img"]}.jpg" alt="" /></div>'
    if c.get("texto"):
        out += f'<div class="tag gold" id="{id_}-l1" style="top:1110px;left:0;right:0;text-align:center">{txt(c["texto"])}</div>'
    a = s.get("atenuar") or {}
    if a.get("texto"):
        out += f'<div class="tag red" id="{id_}-l2" style="top:1110px;left:0;right:0;text-align:center">{txt(a["texto"])}</div>'
    return out


def m_anios(s, id_):
    k = (
        f'<div id="{id_}-k" class="kicker">{txt(s["kicker"])}</div>'
        if s.get("kicker")
        else ""
    )
    hitos = "".join(
        f'<div class="hito" id="{id_}-h{j}">{y} · {txt(t)}</div>'
        for j, (y, t) in enumerate(s.get("hitos") or [])
    )
    e = (
        f'<div class="tag gold" id="{id_}-l" style="top:1060px;left:0;right:0;text-align:center">{txt(s["etiqueta"]["texto"])}</div>'
        if s.get("etiqueta")
        else ""
    )
    return (
        f'<div class="stack arriba">{k}<div class="yr" id="{id_}-yr">{s["desde"]}</div></div>{hitos}'
        f'<div class="track"><div class="fill" id="{id_}-fill"></div></div>{e}'
    )


def m_cta(s, id_):
    out = (
        f'<div class="vs" id="{id_}-vs"><div class="half" id="{id_}-a"><div class="huge" style="font-size:170px">{txt(s["a"]["texto"])}</div></div>'
        f'<div class="o" id="{id_}-o">{txt(s.get("o", "or"))}</div>'
        f'<div class="half" id="{id_}-b"><div class="huge gold" style="font-size:170px">{txt(s["b"]["texto"])}</div></div></div>'
    )
    if s.get("pregunta"):
        out += f'<div id="{id_}-q" class="tag ink" style="top:860px;left:60px;right:60px;text-align:center;font-size:58px">{txt(s["pregunta"]["texto"])}</div>'
    bot = s.get("botones") or []
    if bot:
        # gap 70 + smaller type on long labels: the end-card pulse (scale 1.14) made
        # "TEAM STALEMATE"/"TEAM CRACK" overlap with gap 30 (#9, 28-oct)
        fs = ' style="font-size:36px"' if sum(len(b["texto"]) for b in bot) > 18 else ""
        out += (
            '<div style="position:absolute;top:1040px;left:0;right:0;display:flex;justify-content:center;gap:70px">'
            + "".join(
                f'<div class="pill {"gold" if k == len(bot) - 1 else "line"}" id="{id_}-p{k}"{fs}>{txt(b["texto"])}</div>'
                for k, b in enumerate(bot)
            )
            + "</div>"
        )
    out += f'<div class="luz" id="{id_}-luz"></div>'
    out += f'<div id="{id_}-s" class="sub ink" style="position:absolute;top:1170px;left:0;right:0">{txt(s.get("sub", ""))}</div>'
    return out


def m_grafica(s, id_):
    """La gráfica viva: datos REALES a pantalla completa; motor.js la dibuja según el tiempo."""
    return f'{rotulos_html(s, id_)}<svg id="{id_}-svg" class="graf" viewBox="0 0 1000 1000"></svg>'


MARKUP = {
    "portada": m_portada,
    "foto": m_foto,
    "revelacion": m_revelacion,
    "lista": m_lista,
    "titulo": m_titulo,
    "tarjetas": m_tarjetas,
    "contador3d": m_contador3d,
    "curva": m_curva,
    "puntos": m_puntos,
    "anios": m_anios,
    "cta": m_cta,
    "grafica": m_grafica,
}


# ───────────────────────────── imágenes ─────────────────────────────
def archivo_portada(img: str, nueva: bool = True) -> str:
    return f"{img}-portada-g{GAMMA_PORTADA:g}" + (
        f"-v{VIRADO_PORTADA:g}-r{PORTADA_COLORIDO_OBJ:g}z" if nueva else ""
    )


def recorte_visible(a, foco, zoom=1.0):
    """The part of an image the first frame shows: object-fit: cover + object-position `foco`, then the
    camera's `zoom` around `foco` moved to CARA_Y (same dy as `plan`). At 1.6 the cover is mostly skin."""
    h, w = a.shape[:2]
    if w / h > 9 / 16:
        cw = round(h * 9 / 16)
        x = round((w - cw) * foco[0])
        a = a[:, x : x + cw]
    else:
        ch = round(w * 16 / 9)
        y = round((h - ch) * foco[1])
        a = a[y : y + ch]
    fx, fy = foco
    d = max(min(CARA_Y, fy * zoom) - fy, 1 - fy - (1 - fy) * zoom)
    h, w = a.shape[:2]
    y0, y1 = fy + (0 - fy - d) / zoom, fy + (1 - fy - d) / zoom
    x0, x1 = fx - fx / zoom, fx + (1 - fx) / zoom
    return a[
        round(max(0, y0) * h) : round(min(1, y1) * h), round(x0 * w) : round(x1 * w)
    ]


def realzar(rgb, foco=(0.5, 0.5), zoom=1.0):
    """Raise saturation, then contrast, of a uint8 RGB cover until its visible crop clears
    PORTADA_STD_OBJ grey std and PORTADA_COLORIDO_OBJ colourfulness (G3 and the cover gate by construction)."""
    import numpy as np
    from medir_apertura import colorido

    a = b = c = rgb.astype(float)

    def gris(x):
        return x @ [0.299, 0.587, 0.114]

    # saturation first: its clipping lowers grey std, and the contrast stretch after it only adds colour
    for s in np.arange(1.0, 3.01, 0.05):  # away from each pixel's grey
        g = gris(a)[..., None]
        b = np.clip(g + s * (a - g), 0, 255)
        if colorido(recorte_visible(b, foco, zoom)[..., ::-1]) >= PORTADA_COLORIDO_OBJ:
            break
    for k in np.arange(1.0, 2.01, 0.05):  # contrast around the visible mean
        m = gris(recorte_visible(b, foco, zoom)).mean()
        c = np.clip(m + k * (b - m), 0, 255)
        if gris(recorte_visible(c, foco, zoom)).std() >= PORTADA_STD_OBJ:
            break
    return np.rint(c).astype(np.uint8)


def virar(rgb, k: float = VIRADO_PORTADA):
    """Warm split tone of a grey image (uint8 RGB array): highlights to gold, shadows to brown. Pure numpy."""
    import numpy as np

    v = rgb.astype(float).mean(axis=2)
    t = (v - 128) / 128
    out = np.dstack([v + k * (14 * t + 16), v + k * (4 * t + 4), v - k * (26 * t + 14)])
    return np.clip(out, 0, 255).astype(np.uint8)


def asegurar_portada(proy: Path, sb: dict) -> None:
    """The cover's own copy of its RAW photo (assets/img: never the duotone of assets/t), midtones lifted by
    GAMMA_PORTADA and, if it is black and white, warm-toned (VIRADO_PORTADA) to clear the opening floor."""
    e0 = (sb.get("escenas") or [{}])[0]
    if e0.get("tipo") != "portada":
        return
    nueva = puertas.apertura_nueva(sb)
    dst = proy / "assets" / "t" / f"{archivo_portada(e0['img'], nueva)}.jpg"
    if dst.exists():
        return
    import numpy as np
    from medir_apertura import colorido
    from PIL import Image

    # built before G3: the treated copy (assets/t), as published
    im = Image.open(proy / "assets" / ("img" if nueva else "t") / f"{e0['img']}.jpg")
    im = im.convert("RGB")
    im.thumbnail((1600, 2640))
    lut = [round(255 * (i / 255) ** GAMMA_PORTADA) for i in range(256)]
    a = np.asarray(im.point(lut * 3))
    if nueva and colorido(a[..., ::-1]) < PORTADA_GRIS:
        a = virar(a)
    if nueva:
        a = realzar(
            a, e0.get("foco", FOCO_PORTADA), float(e0.get("zoom", ZOOM_PORTADA))
        )
    Image.fromarray(a).save(dst, quality=86)


def asegurar_imagenes(proy: Path, imagenes: dict) -> None:
    faltan = {
        k: v
        for k, v in imagenes.items()
        if not (proy / "assets" / "t" / f"{k}.jpg").exists()
    }
    if not faltan:
        return
    import imagenes_libres as il
    from duotono import duotono
    from PIL import Image, ImageEnhance

    crudos = [
        (v["commons"], proy / "assets" / "img" / f"{k}.jpg")
        for k, v in faltan.items()
        if not (proy / "assets" / "img" / f"{k}.jpg").exists()
    ]
    if crudos:
        il.bajar_commons(crudos)
    (proy / "assets" / "t").mkdir(parents=True, exist_ok=True)
    for k, v in faltan.items():
        crudo = proy / "assets" / "img" / f"{k}.jpg"
        if not crudo.exists():
            raise StoryboardError(
                f"imagen {k!r}: no se pudo bajar {v.get('commons')!r} (¿licencia no admitida o 429?)"
            )
        if v.get(
            "color"
        ):  # real colour: the stacked green duotone was the top tell in the visual audit
            im = Image.open(crudo).convert("RGB")
            im.thumbnail((1600, 2640))
            if v.get(
                "ligero"
            ):  # same as broll.GRADO_LIGERO: photos and clips must cut together
                im = ImageEnhance.Color(
                    ImageEnhance.Contrast(im).enhance(1.04)
                ).enhance(0.94)
            im.save(proy / "assets" / "t" / f"{k}.jpg", quality=86)
            continue
        duotono(
            Image.open(crudo), v.get("recorte", 0.02), v.get("contraste", 1.15), 1600
        ).save(proy / "assets" / "t" / f"{k}.jpg", quality=82)


# ───────────────────────────── construcción ─────────────────────────────
def plan(sb: dict, words: list[dict]) -> dict:
    """Storyboard + palabras -> plan con tiempos absolutos (función pura: testeable sin disco)."""
    fr = anclas.frases(words)
    r = anclas.resolver(sb, words, fr)
    fin_voz = words[-1]["end"]
    END = round(fin_voz + float(sb.get("cola_s", COLA_S)), 2)
    esc = r["escenas"]
    for k, s in enumerate(esc):
        s["t0"] = 0.0 if k == 0 else round(s["en"] - PRE, 3)
    nueva = puertas.apertura_nueva(sb)
    if nueva and len(esc) > 1 and esc[0]["tipo"] == "portada":
        esc[1]["t0"] = min(esc[1]["t0"], PORTADA_MAX_S)
    for k, s in enumerate(esc):
        s["t1"] = round(esc[k + 1]["t0"] + 0.02, 3) if k + 1 < len(esc) else END
        s["texto_visible"] = sorted(palabras_de(s))
    # fotos: escena `foto` a opacidad plena; `fondo` al 40 %; la pregunta del CTA al 55 %
    fotos, mi = [], 0
    clips = sb.get("clips") or {}

    def capa(id_, src: dict, t0, t1, mov, opacidad, desenfoque=False, desde_extra=0.0):
        f = {"id": id_, "t0": t0, "t1": t1, "mov": mov, "opacidad": opacidad}
        if src.get("clip"):  # b-roll: archivo propio de la duración exacta
            c = src["clip"]
            modo = (
                "duotono"
                if clips[c].get("duotono")
                else "natural"
                if clips[c].get("natural")
                else "ligero"
                if clips[c].get("ligero")
                else "apertura"
                if nueva and t0 < APERTURA_S
                else "color"
            )  # color híbrido (26-sep); the opening never gets the brand's dark vignette (G3)
            desde = float(clips[c].get("desde", 0)) + desde_extra
            # el nombre lleva modo y si es fondo: un tratado viejo nunca se reutiliza por error
            sufijo = {True: "f2", "fuerte": "f11"}.get(desenfoque, "")
            f.update(
                video=True,
                clip=c,
                desde=desde,
                modo=modo,
                fondo_vid=desenfoque,
                src=f"{c}-{desde:g}-{round((t1 - t0) * 100)}-{modo[0]}{sufijo}.mp4",
            )
        else:
            f["img"] = src["img"]
            f["archivo"] = f"{src['img']}-desenfoque" if desenfoque else src["img"]
            # Parallax 2.5D (26-sep): la foto de una escena `foto` se convierte en un clip donde cada
            # píxel se mueve según su profundidad. Fuera: fondos, documentos y quien lo desactive.
            decl = (sb.get("imagenes") or {}).get(src["img"]) or {}
            if (
                src.get("tipo") == "foto"
                and not desenfoque
                and sb.get("parallax", True)
                and src.get("parallax", True)
                and not decl.get("documento")
            ):
                f.update(
                    video=True,
                    p25d=True,
                    src=f"{src['img']}-2p5d-{mov}-{round((t1 - t0) * 100)}.mp4",
                )
        return f

    nitido = sb.get("fondos_nitidos", True)
    # long-form: a sharp background behind text failed L1 in 4 of 5 blocking cases (huang-exit-largo, 25-nov)
    suave_siempre = sb.get("tipo_video") == "largo"
    pool = list((sb.get("imagenes") or {}).keys())
    # Movimiento en todo el vídeo (26-sep): si el proyecto tiene clips, los fondos automáticos son
    # CLIPS desenfocados (rotando clip y tramo); las fotos desenfocadas solo si no hay metraje.
    pool_clips = list(clips)
    usadas_foto = {
        k: s.get("img") or s.get("clip")
        for k, s in enumerate(esc)
        if s["tipo"] == "foto"
    }
    ai, usos_clip = 0, {}

    for k, s in enumerate(esc):
        if s["tipo"] == "portada":
            z = float(s.get("zoom", ZOOM_PORTADA))
            fx, fy = s.get("foco", FOCO_PORTADA)
            # object-position and transform-origin keep `foco` at fy of the frame; move it to CARA_Y,
            # never so far that the scaled image uncovers the top edge (moving down) or the bottom one (moving up)
            dy = round(max(min(CARA_Y, fy * z) - fy, 1 - fy - (1 - fy) * z) * 1920)
            fotos.append(
                capa(f"ph{k}", s, s["t0"], min(END, s["t1"] + 0.3), "push", 1)
                | {
                    "cam": {
                        "a": {"scale": z, "y": dy},
                        "b": {"scale": round(z * ZOOM_PORTADA_CRECE, 3), "y": dy},
                        "ease": "power2.out",
                    },
                    "foco": [fx, fy],
                    "archivo": archivo_portada(s["img"], nueva),
                    "capa": "portada",
                    "primer_plano": True,
                }
            )
        if s["tipo"] == "foto":
            fotos.append(
                capa(
                    f"ph{k}",
                    s,
                    s["t0"],
                    min(END, s["t1"] + 0.3),
                    s.get("mov", MOVS[mi % len(MOVS)]),
                    1,
                )
            )
            fotos[-1]["primer_plano"] = (
                True  # lo que se VE a pantalla completa: aquí suena su sfx
            )
            mi += 1
        if s.get("fondo"):
            f = s["fondo"] if isinstance(s["fondo"], dict) else {"img": s["fondo"]}
            fotos.append(
                capa(
                    f"ph{k}b",
                    f,
                    s["t0"],
                    s["t1"] + 0.04,
                    f.get("mov", MOVS[mi % len(MOVS)]),
                    f.get(
                        "opacidad",
                        s.get("fondo_opacidad", OPACIDAD_NITIDO if nitido else 0.4),
                    ),
                    desenfoque="fuerte"
                    if s.get("fondo_suave") or suave_siempre
                    else False,
                )
            )
            fotos[-1]["capa"] = "fondo"
            mi += 1
        elif (
            s["tipo"] in AUTO_FONDO
            and "fondo" not in s
            and sb.get("fondos_auto", True)
            and (pool or pool_clips)
            and not (s["tipo"] == "cta" and (s.get("pregunta") or {}).get("fondo"))
        ):
            vecinas = {usadas_foto.get(k - 1), usadas_foto.get(k + 1)}
            fuente = pool_clips or pool
            cand = [x for x in fuente if x not in vecinas] or fuente
            elegido = cand[ai % len(cand)]
            # contador propio: no altera el `mov` que ya tenían las fotos de vídeos verificados
            if pool_clips:
                n = usos_clip.get(elegido, 0)
                usos_clip[elegido] = n + 1
                # `fondo_suave` en la escena = el mismo remedio que un clip con mucho detalle: lo
                # pone el crítico (critico.py) cuando el texto de ESA escena no se lee en el MP4
                ruidoso = (
                    clips[elegido].get("_detalle", 0) > UMBRAL_DETALLE
                    or bool(s.get("fondo_suave"))
                    or suave_siempre
                )
                fotos.append(
                    capa(
                        f"ph{k}a",
                        {"clip": elegido},
                        s["t0"],
                        s["t1"] + 0.04,
                        MOVS[(ai + 2) % len(MOVS)],
                        s.get(
                            "fondo_opacidad",
                            OPACIDAD_NITIDO
                            if nitido
                            else OPACIDAD_TIPO.get(s["tipo"], OPACIDAD_AUTO_CLIP),
                        ),
                        desenfoque=("fuerte" if ruidoso else False) if nitido else True,
                        desde_extra=TRAMO_FONDO * n,
                    )
                )
            else:
                fotos.append(
                    capa(
                        f"ph{k}a",
                        {"img": elegido},
                        s["t0"],
                        s["t1"] + 0.04,
                        MOVS[(ai + 2) % len(MOVS)],
                        s.get(
                            "fondo_opacidad",
                            OPACIDAD_NITIDO if nitido else OPACIDAD_AUTO,
                        ),
                        desenfoque=(
                            "fuerte" if s.get("fondo_suave") or suave_siempre else False
                        )
                        if nitido
                        else True,
                    )
                )
            fotos[-1]["capa"] = "fondo"
            ai += 1
        if s["tipo"] == "cta" and (s.get("pregunta") or {}).get("fondo"):
            fotos.append(
                {
                    "id": f"ph{k}q",
                    "img": s["pregunta"]["fondo"],
                    "t0": s["pregunta"]["en"] - 0.3,
                    "t1": END,
                    "mov": "final",
                    "opacidad": 0.55,
                    "aparece": s["pregunta"]["en"] - 0.29,
                }
            )
    ed = sb.get(
        "_edicion"
    )  # edicion.py: None = video before the gate, legacy behaviour
    trans = None
    if ed:
        edicion.asignar_camara(fotos, esc, ed)
        trans = edicion.transiciones(sb, esc, ed, words, fr)
        cortes = [x["t"] for x in trans]
    else:
        cortes, ult = [], -9.0
        for s in esc[1:]:  # sin ametrallar: >= SEP_CORTES entre cortes
            if s["t0"] - ult >= SEP_CORTES:
                cortes.append(round(s["t0"], 3))
                ult = s["t0"]
    sub = sb.get("subtitulos")

    def _sub(
        a, fin: bool
    ) -> int:  # a sentence number, or any anchor (validar resolves both)
        a = str(a)
        return (
            fr[int(a)][-1 if fin else 0]
            if a.isdigit()
            else anclas.palabra(words, a, fr)[0]
        )

    rango = [_sub(sub[0], False), _sub(sub[1], True)] if sub else [0, len(words) - 1]
    av = r.get("aviso") or {}
    golpes = [
        s["golpe"]
        for s in esc
        if s["tipo"] == "revelacion" and s.get("golpe") is not None
    ]
    golpes += [s["llega"] for s in esc if s["tipo"] == "contador3d"]
    golpes += [anclas.t(words, g, fr) for g in sb.get("golpes", [])]
    impactos = [
        s["tachar"]["en"]
        for s in esc
        if s["tipo"] == "titulo"
        and s.get("tachar")
        and (s.get("lineas") or [{}])[s["tachar"]["linea"]].get("estilo") == "boton"
    ]
    impactos += [s["cae"]["en"] for s in esc if s["tipo"] == "puntos" and s.get("cae")]
    oscuro = (sb.get("musica") or {}).get("oscuro")
    cta = next((s["t0"] for s in esc if s["tipo"] == "cta"), None)
    sr = sb.get("serie")
    # series chip in the brand area for the whole video (9-dec: replaced the hook stamp and its
    # sound logo, which sat on the first second, the portada's)
    serie = {"texto": motor_serie.chip(sr)} if sr else None
    largo = sb.get("tipo_video") == "largo"
    dims = (1920, 1080) if largo else (1080, 1920)
    out = {
        "D": END,
        "tema": sb.get("tema", ""),
        "aspecto": sb.get("aspecto", ""),
        # a frozen choice from before 11-nov has no typeface: it stays on the serif
        "tipografia": (sb.get("_edicion") or {}).get("tipografia") or "serif",
        "voz_mix": bool((sb.get("voz") or {}).get("ride")),
        "fin_voz": fin_voz,
        "words": words,
        "escenas": esc,
        "fotos": fotos,
        "cortes": cortes,
        "subtitulos": rango,
        "calientes": sb.get("calientes", []),
        "aviso": {
            "lineas": av.get("lineas", []),
            "ventanas": [[av_a, av_b] for av_a, av_b in (av.get("ventanas_t") or [])],
            "final": fin_voz + 0.1
            if av.get("final", True) and av.get("lineas")
            else None,
            "placa": bool(av.get("placa")),
            "tam": av.get("tam"),
            "completo": av.get("completo"),
        },
        "golpes": sorted(golpes),
        "impactos": sorted(impactos),
        "oscuro": [
            anclas.t(words, oscuro[0], fr) - 0.25,
            anclas.t(words, oscuro[1], fr) - 0.1,
        ]
        if oscuro
        else None,
        "cta": cta,
        "serie": serie,
        "sonidos": sonidos(sb, words, fr, fotos, END),
        "musica_volumen": volumen_musica(sb),
        "vol_motor": volumen_motor(sb),
        "pruebas": [
            prueba(x, j, words, fr, END, *dims)
            for j, x in enumerate(sb.get("pruebas") or [])
        ],
    }
    # only when on: the plan is inlined in the page, so published hashes stay
    if con_placa(sb):
        out["placa"] = True
    if largo:  # short plans stay byte-identical (tests/test_formato_regresion.py)
        out.update(tipo_video="largo", W=dims[0], H=dims[1])
    if ed:
        import sfx_libre

        out["transiciones"] = (
            [_escalar_tr(t, dims[0] / 1080, dims[1] / 1920) for t in trans]
            if largo
            else trans
        )
        out["edicion"] = edicion.presets(ed)
        out["sonidos"] = sorted(
            out["sonidos"]
            + edicion.usos_motor(
                ed,
                out,
                out["vol_motor"],
                VOL_MOTOR,
                catalogo_sfx(),
                sfx_libre.archivo,
            ),
            key=lambda u: u["t"],
        )
    return out


def _escalar_tr(tr: dict, kx: float, ky: float) -> dict:
    """A transition's x/y pushes are in 9:16 px; a 16:9 frame needs them scaled to clear it."""

    def esc(d):
        return {
            k: v * kx if k == "x" else v * ky if k == "y" else v
            for k, v in (d or {}).items()
        }

    return {
        **tr,
        **{k: esc(tr[k]) for k in ("sale", "entra", "reposo") if k in tr},
    }


PRUEBA_ANCHO_FRASE = (
    940  # px que ocupa la frase subrayada al final del empuje (de 1080)
)
PRUEBA_Y = (
    700  # px: altura del cuadro donde queda la frase (zona de texto, sobre subtítulos)
)


def prueba(
    x: dict, j: int, words: list[dict], fr, END: float, W: int = 1080, H: int = 1920
) -> dict:
    """LA PRUEBA (1-oct): el documento real a pantalla completa, encuadrado para que la frase
    localizada por OCR (tools/ocr_doc.py -> `_caja_n`, `_aspecto`) quede legible en la zona de
    texto; empuje de cámara hacia ella y subrayador en `marca`. Geometría pura, en px del cuadro."""
    t0 = anclas.t(words, x["en"], fr)
    t1 = (
        min(END, anclas.t(words, x["hasta"], fr))
        if x.get("hasta")
        else min(END, t0 + 1.5)
    )
    marca = anclas.t(words, x["marca"], fr) if x.get("marca") else t0 + 0.3
    x0, y0, x1, y1 = x.get("_caja_n") or [
        0.1,
        0.45,
        0.9,
        0.52,
    ]  # sin OCR (solo validar): centro
    asp = float(x.get("_aspecto") or 1.3)
    ancho_frase, y_frase = (PRUEBA_ANCHO_FRASE, PRUEBA_Y) if W <= H else (1400, 480)
    wd = min(3.0 * W, max(float(W), ancho_frase / max(0.05, x1 - x0)))
    hd = wd * asp
    izq = min(0.0, max(W - wd, W / 2 - (x0 + x1) / 2 * wd))
    arr = y_frase - (y0 + y1) / 2 * hd
    arr = (
        min(max(arr, H - hd), 0.0) if hd >= H else arr
    )  # cubre el cuadro si el documento da
    pad_x, pad_y = 0.012 * wd, 0.25 * (y1 - y0) * hd
    caja = [
        round(izq + x0 * wd - pad_x),
        round(arr + y0 * hd - pad_y),
        round((x1 - x0) * wd + 2 * pad_x),
        round((y1 - y0) * hd + 2 * pad_y),
    ]
    return {
        "id": f"pr{j}",
        "img": x["img"],
        "t0": round(t0, 3),
        "t1": round(max(t1, t0 + 0.6), 3),
        "marca": round(max(t0 + 0.12, marca), 3),
        "doc": [round(izq), round(arr), round(wd), round(hd)],
        "caja": caja,
        "foco": [caja[0] + caja[2] / 2, caja[1] + caja[3] / 2],
    }


def sonidos(
    sb: dict, words: list[dict], fr, fotos: list[dict], END: float
) -> list[dict]:
    """Efectos REALES sincronizados con lo que se ve (tools/sfx_libre.py):
    - clip con `sfx` en primer plano -> su sonido mientras está en pantalla (ambiente) o al entrar (golpe)
    - imagen con `sfx` en primer plano -> igual
    - `sonidos` -> golpe anclado a una palabra (el transitorio cae en la palabra)."""
    cat = (
        catalogo_sfx()
        if (
            sb.get("sonidos")
            or any(
                c.get("sfx")
                for c in list((sb.get("clips") or {}).values())
                + list((sb.get("imagenes") or {}).values())
            )
        )
        else {}
    )
    if not cat:
        return []
    import sfx_libre

    out = []

    def uso(n, t, dur=None, vol=None):
        c = cat[n]
        u = {
            "sfx": n,
            "tipo": c["tipo"],
            "t": round(max(0.0, t), 3),
            "vol": float(vol if vol is not None else c.get("vol", 0.5)),
        }
        if c["tipo"] == "ambiente":
            u["dur"] = round(min(float(dur), END - u["t"]), 2)
        u["archivo"] = sfx_libre.archivo(n, u["tipo"], u.get("dur"))
        out.append(u)

    for f in fotos:
        if not f.get("primer_plano"):
            continue
        decl = (
            (sb.get("clips") or {}).get(f["clip"], {})
            if f.get("clip")
            else (sb.get("imagenes") or {}).get(f.get("img"), {})
        )
        if decl.get("sfx"):
            uso(
                decl["sfx"],
                f["t0"] + (0.0 if cat[decl["sfx"]]["tipo"] == "ambiente" else 0.04),
                f["t1"] - f["t0"],
            )
    for x in sb.get("sonidos") or []:
        uso(x["sfx"], anclas.t(words, x["en"], fr), x.get("dur"), x.get("vol"))
    return sorted(out, key=lambda u: u["t"])


def _sombra(f: dict) -> str:
    """Fondo de una escena de texto: sombra general ligera (la legibilidad va en .scrim, local)."""
    return (
        "shade fondo"
        if f.get("capa") == "fondo" and f.get("opacidad", 0) >= 0.9
        else "shade"
    )


def _foco(f: dict) -> str:
    """Crop and zoom around the same point: object-position and transform-origin share it."""
    if not f.get("foco"):
        return ""
    x, y = (round(100 * v, 1) for v in f["foco"])
    return f' style="object-position:{x:g}% {y:g}%;transform-origin:{x:g}% {y:g}%"'


def _capa_html(f: dict, j: int) -> str:
    tiempo = f'data-start="{f["t0"]:.3f}" data-duration="{f["t1"] - f["t0"]:.3f}"'
    sombra = (  # the cover's face keeps its light: only the band behind the figure darkens
        f'<div class="shade" style="background:{SOMBRA_PORTADA}"></div>'
        if f.get("capa") == "portada"
        else f'<div class="{_sombra(f)}"></div>'
    )
    if not f.get("video"):
        return (
            f'      <div id="{f["id"]}" class="clip ph" {tiempo} data-track-index="{2 + j}">'
            f'<img id="{f["id"]}-img" src="assets/t/{f.get("archivo", f["img"])}.jpg" alt=""{_foco(f)} />{sombra}</div>'
        )
    # Vídeo: el tiempo va en el <video> y NO en su contenedor (lint `video_nested_in_timed_element`:
    # con los dos, el extractor saca fotogramas desplazados). El contenedor, sin tiempo, es el que
    # se anima (zoom lento); la sombra es su propio clip con la misma ventana.
    return (
        f'      <div id="{f["id"]}" class="ph phv"><video id="{f["id"]}-img" class="clip" src="assets/v/{f["src"]}" '
        f'{tiempo} data-track-index="{2 + j}" muted playsinline></video></div>\n'
        f'      <div id="{f["id"]}-sh" class="clip ph" {tiempo} data-track-index="{80 + j}"><div class="{_sombra(f)}"></div></div>'
    )


def asegurar_desenfoques(proy: Path, p: dict, radio: float = 14) -> None:
    """Versión desenfocada (horneada, no filtro CSS por fotograma) de las imágenes usadas como
    fondo automático: separa el texto de la imagen como una profundidad de campo corta."""
    from PIL import Image, ImageFilter

    for f in p["fotos"]:
        if f.get("archivo", "").endswith("-desenfoque"):
            dst = proy / "assets" / "t" / f"{f['archivo']}.jpg"
            if not dst.exists():
                Image.open(proy / "assets" / "t" / f"{f['img']}.jpg").filter(
                    ImageFilter.GaussianBlur(radio)
                ).save(dst, quality=80)


def asegurar_parallax(proy: Path, p: dict) -> None:
    """Renderiza (una vez, cacheado por nombre) los clips 2.5D de las fotos: tools/profundidad.py."""
    usos = [
        f
        for f in p["fotos"]
        if f.get("p25d") and not (proy / "assets" / "v" / f["src"]).exists()
    ]
    if not usos:
        return
    import profundidad

    for f in usos:
        info = profundidad.video_2p5d(
            proy / "assets" / "t" / f"{f['img']}.jpg",
            proy / "assets" / "v" / f["src"],
            f["t1"] - f["t0"],
            f["mov"],
        )
        print(f"✓ 2.5D {f['img']} -> {f['src']} ({info['frames']} fotogramas)")


def localizar_pruebas(proy: Path, sb: dict) -> None:
    """OCR (tools/ocr_doc.py) sobre la MISMA imagen que se ve (assets/t/, duotono): la caja casa al
    píxel. Frase no encontrada = error: nunca se subraya a ciegas."""
    import ocr_doc
    from PIL import Image

    for x in sb["pruebas"]:
        img = proy / "assets" / "t" / f"{x['img']}.jpg"
        r = ocr_doc.buscar(img, x["texto"])
        if not r and (s := ocr_doc.sustituto(x["texto"], ocr_doc.lineas(img))):
            print(
                f"⚠ prueba {x['texto']!r} ilegible para el OCR en {x['img']}: subrayo {s['texto']!r}"
            )
            # into the file too: the critic's L1 reads the storyboard's texto, not this build's
            disco = json.loads((proy / "storyboard.json").read_text(encoding="utf-8"))
            for y in disco.get("pruebas") or []:
                if y.get("img") == x["img"] and y.get("texto") == x["texto"]:
                    y["texto"] = s["texto"]
            (proy / "storyboard.json").write_text(
                json.dumps(disco, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            x["texto"] = s["texto"]
            r = ocr_doc.buscar(img, x["texto"])
        if not r:
            raise StoryboardError(
                f"prueba {x['texto']!r}: el OCR no la encuentra en {x['img']} "
                f"(mira {img.with_suffix('.ocr.json').name} y usa el texto tal cual sale)"
            )
        W, H = Image.open(img).size
        a, b, c, d = r["caja"]
        x["_caja_n"], x["_aspecto"] = [a / W, b / H, c / W, d / H], H / W
        print(
            f'✓ prueba: "{r["texto"]}" en {x["img"]} (OCR {r["conf"]:.2f}, parecido {r["parecido"]:.2f})'
        )


def html_pruebas(p: dict) -> str:
    """The proof documents sit outside #cam (over the scenes): `.ppunch` takes the punch-ins too (E2)."""
    return "\n".join(
        f'      <div id="{pr["id"]}" class="clip prueba" data-start="{pr["t0"]:.3f}" data-duration="{pr["t1"] - pr["t0"]:.3f}" '
        f'data-track-index="{64 + j}"><div class="ppunch"><div id="{pr["id"]}-cam" class="pcam" style="transform-origin:{pr["foco"][0]:.0f}px {pr["foco"][1]:.0f}px">'
        f'<img src="assets/t/{pr["img"]}.jpg" alt="" style="left:{pr["doc"][0]}px;top:{pr["doc"][1]}px;width:{pr["doc"][2]}px;height:{pr["doc"][3]}px" />'
        f'<div id="{pr["id"]}-f" class="foco" style="left:{pr["caja"][0]}px;top:{pr["caja"][1]}px;width:{pr["caja"][2]}px;height:{pr["caja"][3]}px"></div>'
        f'<div id="{pr["id"]}-m" class="marca" style="left:{pr["caja"][0]}px;top:{pr["caja"][1]}px;width:{pr["caja"][2]}px;height:{pr["caja"][3]}px"></div>'
        f"</div></div></div>"
        for j, pr in enumerate(p.get("pruebas") or [])
    )


def lumas_gancho(proy: Path, sb: dict, p: dict, gancho_s: float) -> dict[str, float]:
    """Raw luma of the clips on screen in the hook (one ffmpeg per new clip, cached)."""
    decl = sb.get("clips") or {}
    usados = {
        f["clip"]
        for f in p.get("fotos") or []
        if f.get("clip") in decl and f["t0"] < gancho_s
    }
    return lumas_clips(proy, sb, usados)


def lumas_clips(proy: Path, sb: dict, usados) -> dict[str, float]:
    """Raw luma of declared clips, cached in assets/clips/luma.json. Only clips already on disk: a gate
    never downloads."""
    import broll

    decl = sb.get("clips") or {}
    usados = [c for c in usados if c in decl]
    if not usados:
        return {}
    carpeta = proy / "assets" / "clips"
    cache_p = carpeta / "luma.json"
    cache = json.loads(cache_p.read_text(encoding="utf-8")) if cache_p.exists() else {}
    clave = {c: f"{c}@{float(decl[c].get('desde', 0)):g}" for c in usados}
    # only clips already on disk (reviewed via their contact sheet): a gate never downloads
    faltan = [
        c for c in usados if clave[c] not in cache and (carpeta / f"{c}.src").exists()
    ]
    if faltan:
        for c in faltan:
            cache[clave[c]] = broll.luma(
                carpeta / f"{c}.src", float(decl[c].get("desde", 0))
            )
        cache_p.write_text(
            json.dumps(cache, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
    return {c: cache[clave[c]] for c in usados if clave[c] in cache}


def medir_detalle(proy: Path, sb: dict) -> None:
    """Antes del plan: cuánto detalle tiene cada clip (cacheado en assets/clips/detalle.json) para
    decidir qué fondos van nítidos y cuáles suaves. Medido, no a ojo."""
    import broll

    decl = sb["clips"]
    carpeta = proy / "assets" / "clips"
    cache_p = carpeta / "detalle.json"
    cache = json.loads(cache_p.read_text(encoding="utf-8")) if cache_p.exists() else {}
    faltan = [c for c in decl if f"{c}@{float(decl[c].get('desde', 0)):g}" not in cache]
    if faltan:
        crudos = broll.bajar({c: decl[c] for c in faltan}, carpeta)
        for c in faltan:
            cache[f"{c}@{float(decl[c].get('desde', 0)):g}"] = broll.detalle(
                crudos[c], float(decl[c].get("desde", 0))
            )
        cache_p.write_text(
            json.dumps(cache, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
    for c, d in decl.items():
        d["_detalle"] = cache[f"{c}@{float(d.get('desde', 0)):g}"]
    suaves = [c for c, d in decl.items() if d["_detalle"] > UMBRAL_DETALLE]
    if suaves:
        print(f"✓ fondos nítidos; suaves por exceso de detalle: {', '.join(suaves)}")


def asegurar_clips(proy: Path, sb: dict, p: dict) -> None:
    """Baja (tools/broll.py, licencia filtrada + créditos) y trata los clips de vídeo que falten."""
    usos = [
        f
        for f in p["fotos"]
        if f.get("clip") and not (proy / "assets" / "v" / f["src"]).exists()
    ]
    if not usos:
        return
    import broll

    decl = sb.get("clips") or {}
    crudos = broll.bajar(
        {f["clip"]: decl[f["clip"]] for f in usos}, proy / "assets" / "clips"
    )
    for f in usos:
        info = broll.preparar(
            crudos[f["clip"]],
            proy / "assets" / "v" / f["src"],
            f["desde"],
            f["t1"] - f["t0"],
            float(decl[f["clip"]].get("contraste", 1.15)),
            modo=f["modo"],
            fondo=f["fondo_vid"],
        )
        print(
            f"✓ clip {f['clip']} -> {f['src']} ({info['duracion']}s{', en bucle' if info['bucle'] else ''})"
        )


def lista_sfx(p: dict) -> list[tuple[str, float, float]]:
    """Every SFX of the video as (src relative to the project, start s, volume), before ducking."""
    vm = p.get("vol_motor") or VOL_MOTOR
    k_imp = (
        vm["impacto"] / VOL_MOTOR["impacto"]
    )  # los impactos de `impactos` escalan igual
    sfx = []
    if not p.get(
        "edicion"
    ):  # with edicion.py these are recordings chosen per video, in `sonidos`
        sfx = [
            ("whoosh.wav", t - 0.12, vm["whoosh"]) for t in p["cortes"]
        ]  # whoosh = transición visual (motor.js)
        sfx += [("impact.wav", g - 0.02, vm["impacto"]) for g in p["golpes"]] + [
            ("ding.wav", g, 0.5) for g in p["golpes"][1:2]
        ]
        sfx += [
            ("riser.wav", g - RISER_S, vm["riser"])
            for g in p["golpes"]
            if g - RISER_S >= 0.5
        ]
        sfx += [("impact.wav", t, round(0.45 * k_imp, 3)) for t in p["impactos"]]
    sfx = [(f"assets/_motor/{f}", t, v) for f, t, v in sfx]
    sfx += [
        (f"assets/sfx/{u['archivo']}", u["t"], u["vol"]) for u in p.get("sonidos") or []
    ]
    return sfx


def _html(p: dict) -> str:
    global _PLACA
    _PLACA = bool(p.get("placa"))
    try:
        return _pagina(p)
    finally:
        _PLACA = False


def _pagina(p: dict) -> str:
    tpl = (MOTOR / "plantilla.tpl").read_text(encoding="utf-8")
    esc_html = []
    for k, s in enumerate(p["escenas"]):
        a, b = s["t0"], s["t1"]
        scrim = (
            '<div class="scrim"></div>' if s["tipo"] not in ("foto", "portada") else ""
        )  # sombra local tras el texto
        esc_html.append(
            f'      <section id="s{k}" class="clip scene{" papel" if s.get("papel") else ""}" data-start="{a:.3f}" data-duration="{b - a:.3f}" '
            f'data-track-index="{30 + k}">{scrim}{MARKUP[s["tipo"]](s, f"s{k}")}</section>'
        )
    fotos = "\n".join(_capa_html(f, j) for j, f in enumerate(p["fotos"]))
    audio = [
        f'      <audio id="vo" src="assets/{"voice-mix.wav" if p.get("voz_mix") else "voice.mp3"}" data-start="0" data-track-index="20" data-volume="1"></audio>',
        f'      <audio id="music-bed" src="assets/music-bed.wav" data-start="0" data-track-index="19" data-volume="{p.get("musica_volumen", VOL_MUSICA)}"></audio>',
    ]
    sfx = p.get("sfx_mezcla") or lista_sfx(p)
    audio += [
        f'      <audio id="sfx{j}" src="{f}" data-start="{max(0, t):.3f}" data-track-index="{21 + j}" data-volume="{v}"></audio>'
        for j, (f, t, v) in enumerate(sfx)
    ]
    aviso = (
        '<span style="display:block">'
        + '</span><span style="display:block">'.join(
            html.escape(x) for x in p["aviso"]["lineas"]
        )
        + "</span>"
    )
    tiene3d = any(
        s["tipo"] == "contador3d" and s.get("monedas3d") for s in p["escenas"]
    )
    sr = p.get("serie")
    serie = f'<br><span class="ep">{html.escape(sr["texto"])}</span>' if sr else ""
    largo = p.get("tipo_video") == "largo"
    rep = {
        "__W__": str(p.get("W", 1080)),
        "__H__": str(p.get("H", 1920)),
        "__CSSANCHO__": "\n".join(
            (MOTOR / f).read_text(encoding="utf-8").rstrip()
            for f, si in (
                ("plantilla-ancho.css", largo),
                ("plantilla-placa.css", p.get("placa")),
            )
            if si
        ),
        "__PRUEBAS__": html_pruebas(p),
        "__TEMA__": f"{p['tema']} {p.get('aspecto', '')} tipo-{p['tipografia']}{' ancho' if largo else ''}".strip(),
        "__AVISOFIN__": (
            f'        <div id="avisofin"{estilo_avisofin(p["aviso"])}>{html.escape(p["aviso"]["completo"])}</div>'
            if p["aviso"].get("completo")
            else ""
        ),
        "__SERIE__": serie,
        "__END__": f"{p['D']}",
        "__AUDIO__": "\n".join(audio),
        "__FOTOS__": fotos,
        "__ESCENAS__": "\n".join(esc_html),
        "__AVISO__": aviso if p["aviso"]["lineas"] else "",
        "__AVISOESTILO__": estilo_aviso(p["aviso"]),
        "__PLAN__": json.dumps(p, ensure_ascii=False).replace("</", "<\\/"),
        "__MOTORJS__": (MOTOR / "motor.js").read_text(encoding="utf-8"),
        "__MOTOR3D__": (
            '    <script type="module">\n'
            + (MOTOR / "motor3d.js").read_text(encoding="utf-8")
            + "\n    </script>"
        )
        if tiene3d
        else "",
    }
    for k, v in rep.items():
        tpl = tpl.replace(k, v)
    return tpl


def _puertas(
    proy: Path, sb: dict, words: list[dict], sin_plan: bool, solo_validar: bool
) -> list[str]:
    """Gates that do not stop each other, so one run reports everything. Repetition and script only
    in --validar: a full build comes from producir.py, which already ran them."""
    errores = []
    exento = (
        proy.name in puertas.ANTERIORES
    )  # by folder: older storyboards have no `ref` or another one
    if not exento:
        errores += puertas.clips_sin_ver(sb, proy)
        errores += puertas.sin_portada(sb, proy)
        errores += puertas.apertura_sin_metraje(sb, proy)
    if not sin_plan:
        p = plan(sb, words)
        errores += [] if exento else puertas.errores(sb, p)
        if not exento:
            g = puertas.GANCHO_S
            errores += puertas.gancho_clip_oscuro(p, lumas_gancho(proy, sb, p, g), g)
        # gate triage (9-dec): variety against past videos and script style warn, never block
        if sb.get("_edicion"):
            for m in edicion.puerta(proy, p, sb):
                print(f"⚠ aviso: repite los últimos vídeos: {m}")
    elif not exento:
        errores += puertas.pronunciacion(sb)
    if solo_validar and not exento:
        import guionista
        import medir_parecido

        for ok, detalle in (
            medir_parecido.puerta_repeticion(proy),
            guionista.puerta_guion(proy),
        ):
            if not ok:
                print(f"⚠ aviso: {detalle}")
    return errores


def errores_contraste(proy: Path, reelegir: bool = False) -> list[str]:
    """WCAG AA needs the page: builds it (no music, no carve, no usado.json) and audits it."""
    import producir

    try:
        construir(
            proy, solo_html=True, con_musica=False, con_carve=False, reelegir=reelegir
        )
        ok, detalle = producir.auditar_contraste(proy, producir._entorno())
    except Exception as e:  # noqa: BLE001 -- an instrument that did not measure must not pass
        return [f"contraste: no medido ({e})"]
    return [] if ok else [f"contraste: {detalle}"]


def construir(
    proy: Path,
    *,
    solo_validar: bool = False,
    con_musica: bool = True,
    con_carve: bool = True,
    reelegir: bool = False,
    solo_html: bool = False,
    sin_contraste: bool = False,
) -> Path:
    proy = Path(proy).resolve()
    sb = json.loads((proy / "storyboard.json").read_text(encoding="utf-8"))
    words = json.loads((proy / "assets" / "words.json").read_text(encoding="utf-8"))
    if sb.get(
        "clips"
    ):  # before the gates: a stale credit would veto the clip that replaced it
        import broll

        # undeclared credits only go in a real build of a new video: validating must not rewrite a published one's
        huerfanos = not solo_validar and proy.name not in puertas.ANTERIORES
        for k in broll.purgar_cambiados(
            sb["clips"], proy / "assets" / "clips", huerfanos
        ):
            print(f"✓ clip {k}: origen nuevo, caché anterior borrada")
    errores = validar(sb, words)
    sin_plan = bool(
        errores
    )  # the other gates still report; only the plan needs valid anchors
    if not errores and edicion.preparar(proy, sb, reelegir) is not None:
        errores = errores_seleccion(sb, proy)
    # ventanas del aviso: anclas -> segundos (van aparte porque son pares, no claves `en`)
    av = sb.get("aviso") or {}
    if av.get("ventanas") and not sin_plan:
        av["ventanas_t"] = [
            [anclas.t(words, a), anclas.t(words, b)] for a, b in av["ventanas"]
        ]
    if sb.get("tipo_video") == "largo" and not sin_plan:
        errores += bajo_el_aviso(plan(sb, words))
    if not solo_html:
        errores += _puertas(proy, sb, words, sin_plan, solo_validar)
        if solo_validar and not sin_contraste:
            errores += (
                ["contraste: no medido, arregla antes los errores del storyboard"]
                if sin_plan
                else errores_contraste(proy, reelegir)
            )
    if errores:
        raise StoryboardError("storyboard inválido:\n  - " + "\n  - ".join(errores))
    if sb.get("fondos_nitidos", True) and sb.get("clips") and not solo_validar:
        medir_detalle(proy, sb)
    if sb.get("pruebas") and not solo_validar:
        asegurar_imagenes(proy, sb.get("imagenes") or {})
        localizar_pruebas(proy, sb)
    p = plan(sb, words)
    for aviso in huecos_estaticos(p):
        print(f"⚠ ritmo: {aviso}")
    for aviso in avisos_retencion(p):
        print(f"⚠ retención: {aviso}")
    if sb.get("_edicion"):
        motivos = edicion.puerta(proy, p, sb)
        if motivos:
            raise StoryboardError(
                "repite demasiado los últimos vídeos (P1, quita el override o usa --reelegir):"
                + "".join(f"{chr(10)}  - {m}" for m in motivos)
            )
        e = sb["_edicion"]
        print(
            f"✓ edición sin repetir: {len(p['cortes'])} transiciones ({', '.join(e['transiciones'])}), "
            f"cámara {', '.join(e['camara'])}, punch {e['punch']}, texto {e['texto']}"
        )
    if solo_validar:
        print(
            f"✓ storyboard válido: {len(p['escenas'])} escenas, {len(p['fotos'])} fotos, {p['D']}s"
        )
        return proy / "storyboard.json"
    asegurar_imagenes(proy, sb.get("imagenes") or {})
    asegurar_portada(proy, sb)
    asegurar_desenfoques(proy, p)
    asegurar_clips(proy, sb, p)
    asegurar_parallax(proy, p)
    if p["sonidos"]:
        import sfx_libre

        sfx_libre.asegurar(p["sonidos"], proy / "assets" / "sfx")
        print(
            f"✓ sonidos reales: {', '.join(sorted({u['sfx'] for u in p['sonidos']}))} ({len(p['sonidos'])} usos)"
        )
    dst = proy / "assets" / "_motor"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(MOTOR / "assets", dst)
    pista = (sb.get("musica") or {}).get("pista")
    if con_musica and pista:  # música REAL con licencia (tools/musica_libre.py)
        import musica_libre

        crudo = musica_libre.bajar(
            {"pista": pista["commons"]}, proy / "assets" / "musica"
        )["pista"]
        info = musica_libre.cama(
            crudo,
            proy / "assets" / "music-bed.wav",
            p["D"],
            float(pista.get("desde", 0)),
        )
        print(
            f"✓ música: {pista['commons'][5:]} ({info['duracion']}s{', en bucle' if info['bucle'] else ''})"
        )
    elif con_musica:
        import musica

        musica.generar(
            proy / "assets" / "music-bed.wav",
            p["D"],
            p["golpes"],
            tuple(p["oscuro"]) if p["oscuro"] else None,
            p["cta"],
        )
    arco = (sb.get("musica") or {}).get("arco")
    if con_musica and arco:
        hornear_arco(proy / "assets" / "music-bed.wav", arco, words)
    ride = (sb.get("voz") or {}).get("ride")
    if ride:  # voice.mp3 stays intact: it is the input of the alignment
        pts = [(round(anclas.t(words, x["en"]), 3), x["db"]) for x in ride]
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                str(proy / "assets" / "voice.mp3"),
                "-af",
                f"aresample=48000,asetnsamples=256,volume='pow(10,({_lerp(pts)})/20)':eval=frame",
                "-c:a",
                "pcm_s16le",
                str(proy / "assets" / "voice-mix.wav"),
            ],
            check=True,
        )
    sil = (sb.get("musica") or {}).get("silencio")
    if (
        con_musica and sil
    ):  # the bed must drop out with the voice: carve would raise it in a voice gap
        a, b = anclas.t(words, sil[0]), anclas.t(words, sil[1])
        bed, tmp = (
            proy / "assets" / "music-bed.wav",
            proy / "assets" / "music-bed.tmp.wav",
        )
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                str(bed),
                "-af",
                f"volume=enable='between(t,{a:.3f},{b:.3f})':volume=0",
                str(tmp),
            ],
            check=True,
        )
        tmp.replace(bed)
    out = proy / "index.html"
    if not solo_html:  # the contrast-only page has no audio to judge
        p["sfx_mezcla"] = duck_sfx(
            proy,
            lista_sfx(p),
            "voice-mix.wav" if p.get("voz_mix") else "voice.mp3",
            words,
        )
    out.write_text(_html(p), encoding="utf-8")
    _andamiaje(proy)
    if sb.get("_edicion") and not solo_html:
        edicion.registrar(proy, p, sb)
    print(
        f"✓ {out.relative_to(RAIZ)}  {len(p['escenas'])} escenas · {len(p['fotos'])} fotos · {p['D']}s"
    )
    if con_carve:
        _carve(out)
    return out


IGNORAR = (
    "renders/",
    "_tramo.html",  # producir's per-scene page (tramos.py), left behind only if a render is killed
    "snapshots/",
    ".hyperframes/",
    "node_modules/",
    "assets/_motor/",
    "assets/music-bed.wav",
    "assets/img/*.jpg",
    "assets/clips/*.src",
    "assets/clips/*.src.origen",
    "assets/clips/*.hoja.jpg",
    "assets/clips/*.hoja.txt",
    "assets/v/",
    "assets/t/*-desenfoque.jpg",
    "social/",
    "assets/musica/*.src",
    "assets/sfx/*.src",
    "assets/sfx/*.wav",
    "assets/clips/detalle.json",
    "assets/t/*.ocr.json",
)


def _andamiaje(proy: Path) -> None:
    """hyperframes.json / package.json / .gitignore mínimos si el proyecto es nuevo."""
    if not (proy / "hyperframes.json").exists():
        (proy / "hyperframes.json").write_text(
            json.dumps(
                {
                    "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
                    "paths": {
                        "blocks": "compositions",
                        "components": "compositions/components",
                        "assets": "assets",
                    },
                    "media": {"autoProxy": True},
                },
                indent=2,
            )
            + "\n"
        )
    if not (proy / "package.json").exists():
        (proy / "package.json").write_text(
            json.dumps(
                {
                    "name": proy.name,
                    "private": True,
                    "type": "module",
                    "scripts": {
                        "build": "python ../motor/construir.py .",
                        "lint": "npx --yes hyperframes@latest lint",
                        "render": f"npx --yes hyperframes@latest render --quality high --output renders/{proy.name}.mp4",
                    },
                },
                indent=2,
            )
            + "\n"
        )
    gi = proy / ".gitignore"  # lo regenerable no se versiona; se AÑADE lo que falte
    tiene = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    faltan = [x for x in IGNORAR if x not in tiene]
    if faltan:
        gi.write_text("".join(x + "\n" for x in tiene + faltan), encoding="utf-8")


# The upstream skill moved (Oct-2026): `hyperframes-audio/scripts` -> `media-use/audio/scripts`.
# Both are tried so an older install keeps working.
CARVE_RUTAS = (
    "media-use/audio/scripts/carve.mjs",
    "hyperframes-audio/scripts/carve.mjs",
)


def ruta_carve() -> str | None:
    if os.environ.get("HF_CARVE"):
        return os.environ["HF_CARVE"]
    return next(
        (
            str(c)
            for r in CARVE_RUTAS
            if (c := Path.home() / ".claude/skills" / r).exists()
        ),
        None,
    )


VOL_MUSICA = 0.5


# whoosh/riser: the critic had to lower them to about this level on #7, and all six later videos failed
# M1 at the old 0.38/0.3 (10-20 % of windows masked vs 5 % allowed; informes de 3-nov)
VOL_MOTOR = {"whoosh": 0.1, "impacto": 0.6, "riser": 0.08}
# the music bed also sits under the voice: an SFX alone stays this much further below the M1 limit
HOLGURA_SFX_DB = 3.0


def tope_vol(
    sfx, t: float, vol: float, voz, tramos, sr: int, lim_db: float, w: float = 0.5
) -> float:
    """Highest volume <= `vol` at which the SFX that starts at `t` stays `lim_db` + HOLGURA_SFX_DB
    under the voice in every window the critic measures (tools/medir_mezcla: 0.5 s grid from 0, voice
    band, >= half a window of speech). M1 'whoosh covers the voice' was 20 faults in 7 of 21 reports."""
    import medir_mezcla as M
    import numpy as np

    a0, n, tope = int(max(0.0, t) * sr), int(w * sr), float(vol)
    for i in range(a0 // n * n, a0 + len(sfx), n):
        t0 = i / sr
        if sum(max(0.0, min(b, t0 + w) - max(a, t0)) for a, b in tramos) < w / 2:
            continue
        s, v = np.zeros(n), np.zeros(n)
        lo, hi = max(i, a0), min(i + n, a0 + len(sfx))
        s[lo - i : hi - i] = sfx[lo - a0 : hi - a0]
        k = max(0, min(n, len(voz) - i))
        v[:k] = voz[i : i + k]
        es = M.energia_banda(s, sr)
        if es > 0:
            r = M.energia_banda(v, sr) / (es * 10 ** ((lim_db + HOLGURA_SFX_DB) / 10))
            tope = min(tope, float(np.sqrt(r)))
    return float(np.floor(tope * 1000) / 1000) if tope < vol else float(vol)


def duck_sfx(proy: Path, sfx: list, voz_rel: str, words: list[dict]) -> list:
    """`lista_sfx` with each volume capped by `tope_vol` against the voice that is actually mixed."""
    import medir_mezcla as M

    lim = json.loads((MOTOR / "rubrica.json").read_text(encoding="utf-8"))["criterios"][
        "M1"
    ]["voz_sobre_fondo_db"]
    voz, tramos, out = (
        M.decodificar(proy / "assets" / voz_rel),
        M.tramos_de_words(words),
        [],
    )
    for f, t, v in sfx:
        ruta = (
            MOTOR / "assets" / f.removeprefix("assets/_motor/")
            if f.startswith("assets/_motor/")
            else proy / f
        )
        try:
            x = M.decodificar(ruta)
        except Exception as e:  # noqa: BLE001 -- unreadable file: keep its volume, say so
            print(f"⚠ ducking: {f} no medido ({e})")
            out.append((f, t, v))
            continue
        nv = tope_vol(x, t, v, voz, tramos, M.SR, lim)
        if nv < v:
            print(f"  ducking: {f} @{t:.2f}s {v} -> {nv}")
        out.append((f, t, nv))
    return out


def volumen_motor(sb: dict) -> dict:
    """`mezcla.whoosh|impacto|riser` (0-1): volumen de los efectos que pone el MOTOR (transición de
    corte, golpe, subida). Por defecto los de siempre. Existe porque el crítico midió en el #7 que
    el whoosh de corte y el riser tapaban la voz y no había perilla para corregirlo (28-oct)."""
    m = sb.get("mezcla") or {}
    return {
        k: round(min(1.0, max(0.0, float(m.get(k, v)))), 3)
        for k, v in VOL_MOTOR.items()
    }


def volumen_musica(sb: dict) -> float:
    """`musica.volumen` (0.05-1, defecto 0.5): nivel de la cama ANTES del ducking de carve (que
    escribe sus dips y su automatización aparte y no toca data-volume). Es la perilla con la que el
    crítico baja la música cuando tapa la voz (tools/medir_mezcla.py)."""
    v = (sb.get("musica") or {}).get("volumen", VOL_MUSICA)
    return round(min(1.0, max(0.05, float(v))), 3)


def estilo_aviso(av: dict) -> str:
    """Estilo opcional del aviso YMYL. Por defecto (sin `placa` ni `tam`) no cambia nada.
    `placa`: fondo oscuro tras el texto y color pleno -> legible sobre metraje nítido (el #7 falló
    WCAG AA con 4,19:1 sobre el fondo nítido, 28-oct). `tam`: tamaño de letra en px (defecto 23)."""
    css = []
    if av.get("placa"):
        css.append(
            "background:rgba(10,26,20,0.86);padding:10px 18px;border-radius:12px;color:#f4f6f3"
        )
    if av.get("tam"):
        css.append(f"font-size:{int(av['tam'])}px")
    return f' style="{";".join(css)}"' if css else ""


def estilo_avisofin(av: dict) -> str:
    """The end card is 30 px (plantilla); a larger `tam` applies there too, or raising it fixed nothing
    (huang-exit: tam 31 -> 33 and "future results." still measured 34 px < 35)."""
    return f' style="font-size:{int(av["tam"])}px"' if (av.get("tam") or 0) > 30 else ""


def args_core(carve: str, core: str) -> list[str]:
    """media-use's carve.mjs bundles its own core since 9-dec and exits on `--core` (E32); older ones need it."""
    return (
        ["--core", core] if "--core" in Path(carve).read_text(encoding="utf-8") else []
    )


def _carve(out: Path) -> None:
    carve = ruta_carve()
    core = os.environ.get("HF_CORE")
    if carve and Path(carve).exists() and core:
        # carve and core must be the HyperFrames version this production renders with
        try:
            quiere = hfversion.version()
        except hfversion.VersionError as e:
            print(f"✗ carve falló: {e}")
            return
        hfversion.alinear_core(core)
        v_core, v_carve = hfversion.version_core(core), hfversion.version_carve(carve)
        if v_core != quiere or v_carve not in (None, quiere):
            print(
                f"✗ carve falló: versiones distintas (hyperframes {quiere}, core {v_core}, carve {v_carve}). "
                f"Actualiza HF_CORE (npm install --save-exact @hyperframes/core@{quiere}) y el checkout de carve."
            )
            return
        r = subprocess.run(
            ["node", carve, "--comp", str(out), "--bed", "music-bed", "--voice", "vo"]
            + args_core(carve, core),
            capture_output=True,
            text=True,
            check=False,
        )
        print(
            "✓ carve (ducking)"
            if r.returncode == 0
            else "✗ carve falló:\n" + r.stderr[-800:]
        )
    else:
        print(
            "⚠ SIN ducking: define HF_CORE (carpeta con @hyperframes/core de la misma versión que hyperframes) y la skill media-use (audio/carve.mjs). "
            "La música pisará la voz."
        )


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    try:
        construir(
            Path(sys.argv[1]),
            solo_validar="--validar" in sys.argv,
            reelegir="--reelegir" in sys.argv,
            sin_contraste="--sin-contraste" in sys.argv,
        )
    except (StoryboardError, anclas.AnclaError) as e:
        raise SystemExit(f"✗ {e}")


if __name__ == "__main__":
    main()
