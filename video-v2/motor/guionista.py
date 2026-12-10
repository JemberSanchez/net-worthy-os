"""Crítico de GUION (bloque 1.1 del PLAN): elige entre alternativas ANTES de renderizar nada.

    python video-v2/motor/guionista.py video-v2/<proyecto>            # elige y escribe el guion
    python video-v2/motor/guionista.py video-v2/<proyecto> --ciego    # + par A/B (texto + voz Kokoro)

Lee `<proyecto>/guiones.json`:
    {"estructuras": [{"id", "nombre", "frases": [{"id", "texto", "giro"?}]}],   # 2-3 completas
     "ganchos":     [{"id", "texto"}],                                          # 3-5, sustituyen la 1.ª frase
     "juicio":      {"<id candidato>": {"una_idea": 1-5, "bucle_abierto": 1-5, "giro": 1-5, "nota": ""}}}

Dos etapas: 1) gana una estructura; 2) gana un gancho sobre esa estructura (ids "estructura+gN").
Orden: primero las PUERTAS medibles (menos fallos gana), luego el juicio (lo que no se mide).
Las puertas de retención (G-GANCHO, G-PORTADA, G-TU, G-CIFRAS, G-COMODIN, G-CIERRE) y su evidencia:
docs/mejora/guion/. `producir.py` las aplica solo a guiones nuevos (puerta_guion).
Si falta juicio de algún candidato, lo lista con sus puertas y sale con código 2: se rellena y se repite.
Sale con `guiones.md` (ganador + descartadas y por qué) y el `guion` del storyboard. PROVISIONAL:
umbrales sin calibrar con notas a ciegas del usuario (docs/RUBRICA.md).
"""

from __future__ import annotations

import itertools
import json
import random
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import NoReturn

import serie as motor_serie

RAIZ = Path(__file__).resolve().parents[2]

PALABRAS_MIN, PALABRAS_MAX = 85, 110  # producir.md: 85-110 palabras ≈ 27-35 s
PALABRAS_POR_S = 3.1  # medido 26-sep con Kokoro: 85 palabras = 27,5 s
HUECO_GIRO_MAX_S = 10.0  # re-gancho cada ~8-10 s
CRITERIOS = ("una_idea", "bucle_abierto", "giro")
# PROVISIONAL thresholds (docs/mejora/guion/linea_base.md): 10 scripts, 5 with >=30 measured views.
TU_PALABRA_MAX = 19  # second 6 at 3.1 words/s; measured: median 19 words before 6 s (words.json, n=10)
CIFRAS_MAX = 3
PORTADA_PALABRAS = 5  # the cover's figure and face, said before ~1.6 s at 3.1 words/s
# long-form (tipo_video "largo", decision 6 of F1): 8-10 min, chapters, the promise inside 30 s, no figure cap;
# the per-chapter creative structure only warns (docs/POLITICA.md: creative issues do not block)
LARGO_PALABRAS = (1300, 1600)
LARGO_TU_MAX = int(30 * PALABRAS_POR_S)
LARGO_CAPITULOS_MIN = 3
LARGO_SOLO_AVISO = ("G-GIRO", "G-BUCLE", "G-CIERRE")
CIERRE_VENTANA = 3  # a close type cannot repeat within the last N published videos
# Script v3 (docs/GUION-V3.md): refs median 4.2 connectors/100 words, first at word 17; ours 1.8 and 41.
CONECTORES = {
    "but",
    "so",
    "then",
    "until",
    "because",
    "instead",
    "however",
    "since",
    "yet",
}
CADENA_MIN = 3.5
ARRANQUE_MAX = 30
# Specific teasers point at an event; generic ones ("you won't believe") stay banned in COMODINES.
ADELANTOS = (
    "but then",
    "then came",
    "what came next",
    "what he did next",
    "what she did next",
    "did something",
    "one mistake",
    "one problem",
    "that's when",
    "turns out",
    "somehow",
    "nothing was the same",
    "no one saw",
    "nobody saw",
)
COMPARACIONES = (
    r"\bmore than\b",
    r"\bless than\b",
    r"\bas \w+ as\b",
    r"\btimes (?:bigger|more|larger|faster|richer)\b",
    r"\bthe price of\b",
    r"\bworth (?:more|less)\b",
)

NUMEROS = {
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
    "hundred",
    "thousand",
    "million",
    "billion",
    "trillion",
    "percent",
    "half",
    "double",
    "triple",
}
RELLENO = (
    "so basically",
    "basically",
    "you see",
    "let me tell you",
    "in this video",
    "today we",
    "actually",
    "literally",
    "kind of",
    "sort of",
    "you know",
)
# Closed list. Measured: "here's the part nobody tells you" in 7 of 10 scripts, a variant in an 8th.
COMODINES = (
    "here's the part",
    "here's the thing",
    "here's the catch",
    "here's the kicker",
    "here's the twist",
    "here's the crazy part",
    "here's the uncomfortable part",
    "here's the problem",
    "here's the truth",
    "here's what nobody",
    "here's what they",
    "nobody tells you",
    "nobody talks about",
    "no one tells you",
    "no one talks about",
    "what they don't tell you",
    "they don't want you to know",
    "most people don't know",
    "most people don't realize",
    "let that sink in",
    "think about that",
    "the truth is",
    "the real question is",
    "but wait",
    "and that's not all",
    "you won't believe",
)
CONTRASTE = {"but", "and", "yet", "while", "still", "instead", "than", "you", "your"}
TU = {
    "you",
    "your",
    "you're",
    "you'll",
    "you've",
    "yours",
    "yourself",
}
# Bare "anyone" is not a stake: "Wall Street wasn't cheering for anyone" (midterm-rally) was a false hit.
TU_FRASES = {"most people", "almost everyone", "anyone who"}
# Closed list of names a global English-speaking viewer needs no explanation for.
CONOCIDOS = {
    "America",
    "American",
    "Americans",
    "Amazon",
    "Apple",
    "Bitcoin",
    "Congress",
    "Dow",
    "Fed",
    "Google",
    "Microsoft",
    "Street",
    "Tesla",
    "Trump",
    "Wall",
    "Walmart",
    "AI",
    "CEO",
    "IRS",
    "US",
    "USA",
    "January",
    "February",
    "March",
    "April",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
}
PRONOMBRES = {"he", "she", "it", "they", "that", "those", "these"}
# Hook = a concrete, VISIBLE odd situation ("If you put a speed camera on the road..."), never a thesis told in
# hindsight, a ranking, a backstory or news (docs/INVESTIGACION-VISTAS-MASIVAS.md §2.3). Cheap veto, fit on the
# 76 transcribed hooks of research/vistas_masivas.json (in-sample, PROVISIONAL): fires on 10, 8 of them flops.
ABSTRACTO = (
    (
        r"\b(solved|outsmarted|outwitted|revolutioni[sz]ed|changed (the world|history|everything))\b",
        "tesis en retrospectiva",
    ),
    (r"\b(no ?one|nobody) believed\b", "tesis en retrospectiva"),
    (
        r"\b(created|invented|built|founded) an? (invention|empire|company|fortune)\b",
        "tesis en retrospectiva",
    ),
    (
        r"\b(biggest|greatest) \w+ (in|of) (history|the world|all time)\b|\bin history\b",
        "superlativo",
    ),
    (r"^(top \d+|the \d+ \w+est)\b|\bhere are \d+\b|\bat number \d+\b", "ranking"),
    (r"\b(had long been|was born|grew up|came across)\b", "biografía"),
    (
        r"\b(just (announced|cut|raised|reported)|breaking news|this week)\b",
        "noticia",
    ),
    (r"\b(is dead|everybody wants to know|the truth about|the secret to)\b", "tesis"),
)
IMPERATIVOS = {
    "add",
    "ask",
    "check",
    "compare",
    "count",
    "don't",
    "find",
    "look",
    "open",
    "own",
    "pull",
    "read",
    "remember",
    "run",
    "send",
    "share",
    "start",
    "stop",
    "tag",
    "try",
    "watch",
    "write",
}
UNIDADES = {"dollar", "dollars", "cent", "cents", "percent", "points", "bucks"}
MAGNITUDES = {"hundred", "thousand", "million", "billion", "trillion"}
PEQUENAS = {
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
}
# Stock phrases ("here's", "nobody") no longer count as a re-hook: see G-COMODIN.
GIROS = (
    "but",
    "instead",
    "that's not",
    "the catch",
    "turns out",
    "except",
    "until",
)
VACIAS = {
    "this",
    "that",
    "what",
    "they",
    "them",
    "with",
    "have",
    "from",
    "your",
    "will",
    "would",
    "there",
    "their",
    "then",
    "than",
    "just",
    "into",
    "about",
    "were",
    "been",
    "when",
    "which",
    "think",
    "does",
    "these",
    "those",
    "only",
    "some",
    "more",
    "most",
    "very",
    "here",
    "it's",
    "that's",
    "here's",
}


class FaltaJuicio(Exception):
    def __init__(self, faltan: list[str]):
        super().__init__(f"falta juicio de: {', '.join(faltan)}")
        self.faltan = faltan


def _tokens(texto: str) -> list[str]:
    return re.findall(r"[a-z0-9$%.']+(?:-[a-z0-9]+)*", texto.lower())


def tiene_cifra(texto: str) -> bool:
    if re.search(r"\d", texto):
        return True
    return any(p in NUMEROS for t in _tokens(texto) for p in t.split("-"))


def _contiene(texto: str, frase: str) -> bool:
    return (
        re.search(rf"(?<![a-z']){re.escape(frase)}(?![a-z'])", texto.lower())
        is not None
    )


def _frases_guion(frases: list[dict]) -> list[dict]:
    """Frases para el storyboard. `giro` se conserva: producir.py repite G-GIRO sobre este guion."""
    return [
        {
            "id": f["id"],
            "texto": f["texto"],
            **({"giro": True} if f.get("giro") else {}),
            **({"cierre": f["cierre"]} if f.get("cierre") else {}),
        }
        for f in frases
    ]


def _sin_cola(fs: list) -> list:
    """The script without the series tail (follow CTA / closing question): the remate is before it."""
    return [f for f in fs if not (isinstance(f, dict) and f.get("cierre"))] or fs


def _es_giro(f: dict) -> bool:
    return (
        bool(f.get("giro"))
        or tiene_cifra(f["texto"])
        or any(_contiene(f["texto"], g) for g in GIROS)
    )


def _raiz(t: str) -> str:
    t = t.strip(".'")
    return t[:-1] if len(t) > 4 and t.endswith("s") else t


def _contenido(texto: str) -> set[str]:
    return {
        _raiz(t)
        for t in _tokens(texto)
        if len(t) >= 4 and t not in VACIAS and not tiene_cifra(t)
    }


def _normal(texto: str) -> str:
    return texto.lower().replace("’", "'")


def _es_num(t: str) -> bool:
    if re.fullmatch(r"\$?\d[\d,]*(?:\.\d+)?%?", t):
        return True
    validos = NUMEROS - UNIDADES - {"half", "double", "triple"}
    return all(p in validos for p in t.split("-"))


def cifras_protagonistas(texto: str) -> list[str]:
    """Distinct figures said aloud: contiguous number words are one; years and bare small counts are none."""
    toks = re.findall(
        r"\$?\d[\d,]*(?:\.\d+)?%?|[a-z]+(?:-[a-z]+)*|[^\sa-z0-9]", _normal(texto)
    )
    grupos, i = [], 0
    while i < len(toks):
        if not _es_num(toks[i]):
            i += 1
            continue
        g = [toks[i]]
        i += 1
        while i < len(toks):
            sig = toks[i + 1] if i + 1 < len(toks) else ""
            if (
                _es_num(toks[i])
                or toks[i] in UNIDADES
                or toks[i] == "point"
                or toks[i] == "and"
                and _es_num(sig)
            ):
                g.append(toks[i])
            elif not (toks[i] == "," and _es_num(sig) and g[-1] in MAGNITUDES):
                break  # the comma case: "seven million, two hundred thousand" is one spoken figure
            i += 1
        grupos.append(g)

    out: list[str] = []
    for g in grupos:
        nums = [t for t in g if t not in UNIDADES and t != "and"]
        anio = re.fullmatch(r"(?:19|20)\d\d", g[0]) is not None or (
            len(g) == 2
            and g[0] in ("nineteen", "twenty")
            and g[1] not in MAGNITUDES | UNIDADES
        )
        cuenta = (len(g) == 1 and g[0] in PEQUENAS) or nums == ["one"]
        # "a hundred and eighty" and "one hundred and eighty" are the same figure
        clave = " ".join(nums[1:] if nums[:2] == ["one", "hundred"] else nums)
        if not anio and not cuenta and clave not in out:
            out.append(clave)
    return out


def _gancho(fs: list[dict]) -> str:
    """Text up to the first sentence end, even if it spans several script phrases."""
    texto = " ".join(f["texto"].strip() for f in fs)
    return re.split(r"(?<=[.?!])\s", texto, maxsplit=1)[0]


def _nombres_sin_explicar(gancho: str, guion: str) -> list[str]:
    out = []
    aposicion = r",\s+(?:a|an|the|its|one|who|which|[A-Z][a-z]+'s)\b"
    for m in re.finditer(r"\b[A-Z][A-Za-z]*(?:\s+[A-Z][A-Za-z]*)*", gancho):
        palabras = m.group().split()
        if m.group() == "I":
            continue
        # shortcut: a lone capitalised first word counts only if it reappears mid-sentence;
        # a name used once as the very first word escapes. Upgrade with a dictionary if it bites.
        solo_al_inicio = (
            m.start() == 0
            and len(palabras) == 1
            and not re.fullmatch(r"[A-Z]{2,}", palabras[0])
        )
        if solo_al_inicio and not re.search(
            rf"[a-z,]\s{re.escape(palabras[0])}\b", guion
        ):
            continue
        if all(p in CONOCIDOS for p in palabras):
            continue
        if not re.match(aposicion, gancho[m.end() :]):
            out.append(m.group())
    return out


def es_mecanismo(proy: Path) -> bool:
    """A topic of the money-mechanism lane (video-v2/mecanismos.json, cola.turno)."""
    f = RAIZ / "video-v2" / "mecanismos.json"
    banco = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    return proy.name in {m["ref"] for m in banco}


def gancho_abstracto(gancho: str) -> str | None:
    """Kind of abstract opener in the hook's first sentence (ABSTRACTO), or None."""
    s = re.split(r"(?<=[.?!])\s", gancho.strip(), maxsplit=1)[0].lower()
    return next((k for p, k in ABSTRACTO if re.search(p, s)), None)


def _puerta_gancho(fs: list[dict]) -> dict:
    g = _gancho(fs)
    toks = [t.strip(".,:;?!'") for t in _normal(g).split()]
    nombres = _nombres_sin_explicar(g, " ".join(f["texto"] for f in fs))
    motivos = []
    if toks and _es_num(toks[0]) and not CONTRASTE & set(toks):
        motivos.append("cifra sola: empieza por el número, sin sujeto ni contraste")
    if nombres:
        motivos.append(f"nombre sin explicar: {', '.join(nombres)}")
    if toks and toks[0] in PRONOMBRES:
        motivos.append(f"pronombre sin referente: {toks[0]}")
    if abstracto := gancho_abstracto(g):
        motivos.append(
            f"{abstracto}: abre con una situación concreta y visible, no con una tesis"
        )
    return {
        "id": "G-GANCHO",
        "ok": not motivos,
        "detalle": "; ".join(motivos) or "se entiende sin contexto",
    }


def _protagonista(palabras: list[str], guion: str) -> str | None:
    """A capitalised name. A sentence's first word counts only if CONOCIDOS has it ("America"), inside a name
    ("Hetty Green") or if the script capitalises it mid-sentence too: "This" or "One" open sentences anyway."""
    for i, w in enumerate(palabras):
        w = re.sub(r"'s$", "", w.strip(".,:;?!\"'"))
        if not w[:1].isupper() or w == "I" or w.lower() in VACIAS | PRONOMBRES:
            continue
        if (
            w not in CONOCIDOS
            and (i == 0 or palabras[i - 1].endswith((".", "?", "!")))
            and not (i + 1 < len(palabras) and palabras[i + 1][:1].isupper())
            and not re.search(rf"[a-z,]\s{re.escape(w)}\b", guion)
        ):
            continue
        return w
    return None


def _puerta_portada(fs: list[dict]) -> dict:
    """The cover (palanca A, 9-dic) shows a real face and one figure from frame 0: the voice must say both
    in its first PORTADA_PALABRAS words, or picture and voice tell two stories."""
    cinco: list[str] = " ".join(f["texto"] for f in fs).split()[:PORTADA_PALABRAS]
    cifra = cifras_protagonistas(" ".join(cinco))
    quien = _protagonista(cinco, " ".join(f["texto"] for f in fs))
    falta = [x for x, ok in (("cifra", cifra), ("protagonista", quien)) if not ok]
    return {
        "id": "G-PORTADA",
        "ok": not falta,
        "detalle": f"sin {' ni '.join(falta)} en las {PORTADA_PALABRAS} primeras palabras: «{' '.join(cinco)}»"
        if falta
        else f"{quien} + {cifra[0]} en «{' '.join(cinco)}»",
    }


def _puerta_tu(fs: list[dict], tope: int = TU_PALABRA_MAX) -> dict:
    ps = [w.strip('.,:;?!"') for f in fs for w in _normal(f["texto"]).split()]
    pos = next(
        (
            i + 1
            for i, w in enumerate(ps)
            if w in TU or (i > 0 and f"{ps[i - 1]} {w}" in TU_FRASES)
        ),
        None,
    )
    return {
        "id": "G-TU",
        "ok": pos is not None and pos <= tope,
        "detalle": f"espectador en la palabra {pos} (≤{tope})"
        if pos
        else "nunca habla del espectador",
    }


def tipo_cierre(frases: list) -> str:
    """Close type of the last sentence before the series tail: dicotomia, pregunta, imperativo, dato
    or afirmacion."""
    frases = _sin_cola(frases)
    ult = frases[-1]["texto"] if isinstance(frases[-1], dict) else frases[-1]
    ult = re.split(r"(?<=[.?!])\s+", ult.strip())[-1]
    if ult.endswith("?"):
        return "dicotomia" if re.search(r"\bor\b", ult.lower()) else "pregunta"
    if _normal(ult).split()[0].strip(".,:;") in IMPERATIVOS:
        return "imperativo"
    return "dato" if cifras_protagonistas(ult) else "afirmacion"


def refs_publicadas() -> list[str]:
    """Published refs, newest first (data/omega.sqlite; empty when the base is missing)."""
    ruta = RAIZ / "data" / "omega.sqlite"
    if not ruta.exists():
        return []
    con = sqlite3.connect(f"{ruta.as_uri()}?mode=ro", uri=True)
    try:
        filas = con.execute(
            "SELECT production_ref, publish_at, recorded_at FROM production_video"
            " WHERE platform = 'youtube'"
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()

    def cuando(f: tuple) -> float:
        if f[1]:
            return datetime.fromisoformat(f[1]).timestamp()
        return float(f[2] or 0)

    return [f[0] for f in sorted(filas, key=cuando, reverse=True)]


def cierres_previos(proy: Path, publicados: list[str] | None = None) -> list[str]:
    """Close types of earlier videos, newest first. Without a base: storyboard mtime of the siblings."""
    return [tipo_cierre(g) for g in guiones_previos(proy, publicados)]


def guiones_previos(proy: Path, publicados: list[str] | None = None) -> list[list]:
    """Scripts (`guion`) of earlier videos, newest first, in the order cierres_previos uses."""
    orden = refs_publicadas() if publicados is None else publicados
    if not orden:
        # shortcut: mtime order, a fresh clone scrambles it; same limit as medir_parecido.puerta_repeticion
        sbs = proy.parent.glob("*/storyboard.json")
        orden = [
            s.parent.name
            for s in sorted(sbs, key=lambda s: s.stat().st_mtime, reverse=True)
        ]
    out = []
    for ref in orden:
        ruta = proy.parent / ref / "storyboard.json"
        if ref == proy.name or not ruta.exists():
            continue
        guion = json.loads(ruta.read_text(encoding="utf-8")).get("guion")
        if guion:
            out.append(guion)
    return out


def puerta_guion(proy: Path, publicados: list[str] | None = None) -> tuple[bool, str]:
    """Gate for producir.py: new scripts only, so re-rendering a published video keeps working."""
    pub = refs_publicadas() if publicados is None else publicados
    if proy.name in pub or list((proy / "renders").glob("*-final.mp4")):
        return True, "exento: vídeo anterior a la puerta o ya publicado"
    sb = json.loads((proy / "storyboard.json").read_text(encoding="utf-8"))
    gs = guiones_previos(proy, pub)
    sr = sb.get("serie")
    ps = puertas(
        sb["guion"],
        previos=[tipo_cierre(g) for g in gs],
        guiones=gs,
        tipo_video=sb.get("tipo_video", "short"),
        capitulos=sb.get("capitulos"),
        serie=sr,
        portada=not es_mecanismo(proy),
    )
    fallan = [f"{p['id']}: {p['detalle']}" for p in ps if not p["ok"]]
    if (
        sb.get("tipo_video", "short") == "short"
        and (sr or {}).get("nombre") != motor_serie.SERIE
    ):
        fallan.append(
            f"G-SERIE: falta `serie` {motor_serie.SERIE} (la escribe guionista.py)"
        )
    if not sb.get(
        "formato"
    ):  # edicion.preparar exempts it from the repetition gate otherwise
        fallan.append(
            "G-FORMATO: falta `formato`, sin él no pasa por la puerta de edición"
        )
    return not fallan, " · ".join(fallan) or f"{len(ps)} puertas de guion OK"


def _puerta_repite(fs: list[dict], guiones: list[list]) -> dict:
    """E8: the repetition gate's 4-word phrases (medir_parecido), at script time instead of after the storyboard."""
    sys.path.insert(0, str(RAIZ / "tools"))
    import medir_parecido as mp

    def cuatro(g: list) -> set[str]:
        return mp._cuatrigramas(
            {"guion": [x if isinstance(x, dict) else {"texto": x} for x in g]}
        )

    propio = cuatro(fs)
    comun = sorted(
        {q for g in guiones[: mp.VENTANA_FRASES] for q in propio & cuatro(g)}
    )
    return {
        "id": "G-REPITE",
        "ok": not comun,
        "detalle": f"repite de los últimos {mp.VENTANA_FRASES} guiones: «{'», «'.join(comun[:3])}»"
        if comun
        else "sin frases de 4 palabras repetidas",
    }


def _puerta_capitulos(caps: list[dict] | None, n_frases: int) -> dict:
    desde = [c.get("desde") for c in caps or []]
    ok = (
        len(desde) >= LARGO_CAPITULOS_MIN
        and desde[0] == 0
        and all(isinstance(d, int) and d < n_frases for d in desde)
        and desde == sorted(set(desde))
        and all((c.get("titulo") or "").strip() for c in caps or [])
    )
    return {
        "id": "G-CAPITULOS",
        "ok": ok,
        "detalle": f"{len(desde)} capítulos desde {desde} (≥{LARGO_CAPITULOS_MIN}, 1.º en 0, crecientes, con título)",
    }


def puertas(
    frases: list,
    previos: list[str] | None = None,
    tipo_video: str = "short",
    capitulos: list[dict] | None = None,
    guiones: list[list] | None = None,
    serie: dict | None = None,
    portada: bool = True,
) -> list[dict]:
    """Criterios que se miden sin juicio. `frases`: textos o dicts {texto, giro?, cierre?}.
    `previos`: close types of earlier videos, newest first (None = no history, nothing vetoed).
    `guiones`: their scripts, newest first (G-REPITE; None = not checked).
    `tipo_video` "largo": long-form limits; `capitulos` [{titulo, desde: index in `frases`}].
    `serie`: the storyboard's series episode (G-SERIE: the close it asks for).
    `portada` False: no G-PORTADA (a mechanism Short has no protagonist to name, `es_mecanismo`)."""
    fs = [f if isinstance(f, dict) else {"texto": f} for f in frases]
    n = [len(f["texto"].split()) for f in fs]
    total = sum(n)
    largo = tipo_video == "largo"
    pmin, pmax = LARGO_PALABRAS if largo else (PALABRAS_MIN, PALABRAS_MAX)
    out = []

    out.append(_puerta_gancho(fs))
    if not largo and portada:
        out.append(_puerta_portada(fs))
    if guiones is not None:
        out.append(_puerta_repite(fs, guiones))
    out.append(_puerta_tu(fs, LARGO_TU_MAX if largo else TU_PALABRA_MAX))
    if largo:
        out.append(_puerta_capitulos(capitulos, len(fs)))
    # the series tail ("Part 2 tomorrow") is serie.py's fixed text, not a story figure
    cifras = cifras_protagonistas(" ".join(f["texto"] for f in _sin_cola(fs)))
    out.append(
        {
            "id": "G-CIFRAS",
            "ok": largo or len(cifras) <= CIFRAS_MAX,
            "detalle": f"{len(cifras)} cifras dichas (≤{CIFRAS_MAX}): {'; '.join(cifras)}",
        }
    )
    comodines = sorted(
        {
            c
            for f in fs
            for c in COMODINES
            if _contiene(_normal(f["texto"]).replace("here is", "here's"), c)
        }
    )
    out.append(
        {
            "id": "G-COMODIN",
            "ok": not comodines,
            "detalle": ", ".join(comodines) or "sin frases comodín",
        }
    )
    tipo = tipo_cierre(fs)
    vetado = tipo in (previos or [])[:CIERRE_VENTANA]
    out.append(
        {
            "id": "G-CIERRE",
            "ok": not vetado,
            "detalle": f"cierre «{tipo}»"
            + (f" ya usado en los últimos {CIERRE_VENTANA} vídeos" if vetado else ""),
        }
    )
    out.append(
        {
            "id": "G-LARGO",
            "ok": pmin <= total <= pmax,
            "detalle": f"{total} palabras ({pmin}-{pmax}) ≈ {total / PALABRAS_POR_S:.1f} s",
        }
    )

    hallado = sorted({r for f in fs for r in RELLENO if _contiene(f["texto"], r)})
    out.append(
        {
            "id": "G-RELLENO",
            "ok": not hallado,
            "detalle": ", ".join(hallado) or "sin relleno",
        }
    )

    # inicio estimado de cada frase giro (la 1.ª siempre cuenta: es el gancho) + el final del guion
    marcas, acum = [], 0
    for i, f in enumerate(fs):
        if i == 0 or _es_giro(f):
            marcas.append(acum / PALABRAS_POR_S)
        acum += n[i]
    marcas.append(total / PALABRAS_POR_S)
    huecos = [b - a for a, b in itertools.pairwise(marcas)]
    peor = max(huecos, default=0.0)
    out.append(
        {
            "id": "G-GIRO",
            "ok": peor <= HUECO_GIRO_MAX_S,
            "detalle": f"hueco máx. sin giro {peor:.1f} s (≤{HUECO_GIRO_MAX_S:.0f} s)",
        }
    )

    cuerpo = _sin_cola(fs)
    comun = (
        sorted(_contenido(cuerpo[0]["texto"]) & _contenido(cuerpo[-1]["texto"]))
        if len(cuerpo) > 1
        else []
    )
    out.append(
        {
            "id": "G-BUCLE",
            "ok": bool(comun),
            "detalle": f"enlaza por: {', '.join(comun)}"
            if comun
            else "la última frase no retoma la primera",
        }
    )
    if g_serie := motor_serie.puerta(fs, serie, _es_giro):
        out.append(g_serie)
    if largo:  # creative structure warns only
        out = [
            {**p, "ok": True, "detalle": f"aviso: {p['detalle']}"}
            if p["id"] in LARGO_SOLO_AVISO and not p["ok"]
            else p
            for p in out
        ]
    return out


def patrones_v3(frases: list) -> list[dict]:
    """Narration patterns of 6 money-story Shorts with >1M views from <1M-sub channels vs our
    25 scripts (docs/GUION-V3.md). PROVISIONAL (n=6): they rank candidates, they do not block."""
    fs = [f if isinstance(f, dict) else {"texto": f} for f in frases]
    texto = _normal(" ".join(f["texto"] for f in fs))
    toks = _tokens(texto)
    n = max(len(toks), 1)
    con = [i for i, t in enumerate(toks) if t.strip(".") in CONECTORES]
    adelantos = [a for a in ADELANTOS if _contiene(texto, a)]
    comparas = [c for c in COMPARACIONES if re.search(c, texto)]
    cierre = tipo_cierre(fs)
    return [
        {
            "id": "P-CADENA",
            "ok": 100 * len(con) / n >= CADENA_MIN,
            "detalle": f"{100 * len(con) / n:.1f} conectores/100 palabras (≥{CADENA_MIN}; refs 4,2, nuestros 1,8)",
        },
        {
            "id": "P-ARRANQUE",
            "ok": bool(con) and con[0] < ARRANQUE_MAX,
            "detalle": f"1.er but/so/then en la palabra {con[0] + 1 if con else '-'} (≤{ARRANQUE_MAX}; refs 17, nuestros 41)",
        },
        {
            "id": "P-ADELANTO",
            "ok": bool(adelantos),
            "detalle": ", ".join(adelantos)
            or "sin adelanto concreto (refs: 4 de 6; nuestros: 0 de 25)",
        },
        {
            "id": "P-FINAL",
            "ok": cierre not in ("pregunta", "dicotomia"),
            "detalle": f"cierre «{cierre}» (refs: 0 de 6 acaban en pregunta)",
        },
        {
            "id": "P-COMPARA",
            "ok": bool(comparas),
            "detalle": f"{len(comparas)} comparación(es) con algo cotidiano o conocido",
        },
    ]


def candidatos_gancho(estructura: dict, ganchos: list[dict]) -> list[dict]:
    """La estructura tal cual + una variante por gancho (sustituye la 1.ª frase). No muta la entrada."""
    out = [{"id": estructura["id"], "frases": [dict(f) for f in estructura["frases"]]}]
    for g in ganchos:
        frases = [dict(f) for f in estructura["frases"]]
        frases[0] = {**frases[0], "texto": g["texto"]}
        out.append({"id": f"{estructura['id']}+{g['id']}", "frases": frases})
    return out


def _nota(j: dict) -> int:
    for c in CRITERIOS:
        if not isinstance(j.get(c), int) or not 1 <= j[c] <= 5:
            raise ValueError(f"juicio.{c} debe ser un entero 1-5 (es {j.get(c)!r})")
    return sum(j[c] for c in CRITERIOS)


def elegir(cands: list[dict], juicio: dict) -> tuple[dict, list[dict]]:
    """Menos fallos de puerta primero; luego más patrones v3 medidos; a igualdad, más juicio."""
    faltan = [c["id"] for c in cands if c["id"] not in juicio]
    if faltan:
        raise FaltaJuicio(faltan)
    ranking = sorted(
        cands, key=lambda c: (c["fallos"], -c.get("v3", 0), -_nota(juicio[c["id"]]))
    )
    return ranking[0], ranking


def evaluar(
    cands: list[dict],
    previos: list[str] | None = None,
    guiones: list[list] | None = None,
    serie: dict | None = None,
    portada: bool = True,
) -> list[dict]:
    for c in cands:
        c["puertas"] = puertas(
            c["frases"], previos, guiones=guiones, serie=serie, portada=portada
        )
        c["fallos"] = sum(not p["ok"] for p in c["puertas"])
        c["patrones"] = patrones_v3(c["frases"])
        c["v3"] = sum(p["ok"] for p in c["patrones"])
    return cands


def par_ciego(
    dir_: Path,
    plantilla: list[str],
    elegido: list[str],
    semilla: int | None = None,
    audio: bool = True,
) -> dict:
    """A/B sin etiquetas: A.txt/B.txt (+ A.mp3/B.mp3 con Kokoro). La correspondencia va en .clave.json."""
    dir_.mkdir(parents=True, exist_ok=True)
    lados = [("plantilla", plantilla), ("elegido", elegido)]
    random.Random(semilla).shuffle(lados)
    clave = {}
    for letra, (nombre, frases) in zip("AB", lados):
        clave[nombre] = letra
        (dir_ / f"{letra}.txt").write_text("\n".join(frases), encoding="utf-8")
        if audio:
            sys.path.insert(0, str(RAIZ / "tools"))
            import generar_voz as gv

            muestras, sr = gv.sintetizar_kokoro(" ".join(frases), gv.VOZ_KOKORO_DEFECTO)
            gv.guardar(muestras, sr, dir_ / f"{letra}.mp3")
    (dir_ / ".clave.json").write_text(json.dumps(clave), encoding="utf-8")
    return clave


def _fila(c: dict, juicio: dict) -> str:
    j = juicio.get(c["id"], {})
    fallan = ", ".join(p["id"] for p in c["puertas"] if not p["ok"]) or "—"
    nota = _nota(j) if j else "?"
    return f"| `{c['id']}` | {c['fallos']} ({fallan}) | {c.get('v3', '?')}/5 | {nota}/15 | {j.get('nota', '')} |"


def informe(etapas: list[tuple[str, list[dict]]], juicio: dict, ganador: dict) -> str:
    ls = [
        "# Guiones — crítico de guion (PROVISIONAL)",
        "",
        f"**Ganador:** `{ganador['id']}`",
        "",
        *[f"> {f['texto']}" for f in ganador["frases"]],
        "",
    ]
    for titulo, ranking in etapas:
        ls += [
            f"## {titulo}",
            "",
            "| candidato | fallos de puerta | patrones v3 | juicio | por qué |",
            "|---|---|---|---|---|",
            *[_fila(c, juicio) for c in ranking],
            "",
        ]
    ls += [
        "## Puertas del ganador",
        "",
        *[
            f"- {'✓' if p['ok'] else '✗'} {p['id']}: {p['detalle']}"
            for p in ganador["puertas"] + ganador.get("patrones", [])
        ],
        "",
        "## Descartadas (texto completo)",
        "",
    ]
    vistos = {ganador["id"]}
    for _, ranking in etapas:
        for c in ranking:
            if c["id"] in vistos:
                continue
            vistos.add(c["id"])
            ls += [
                f"### `{c['id']}`",
                "",
                *[f"> {f['texto']}" for f in c["frases"]],
                "",
            ]
    return "\n".join(ls)


def _pedir_juicio(e: FaltaJuicio, cands: list[dict]) -> NoReturn:
    print(f"Falta juicio (1-5: {', '.join(CRITERIOS)}) en guiones.json para:")
    for c in cands:
        if c["id"] in e.faltan:
            print(f"\n- {c['id']}  ({c['fallos']} fallos de puerta)")
            for p in c["puertas"]:
                print(f"    {'✓' if p['ok'] else '✗'} {p['id']}: {p['detalle']}")
    raise SystemExit(2)


def frase_mitad(frases: list) -> str:
    """The sentence being spoken when half of the words have been said."""
    fs = [f if isinstance(f, dict) else {"texto": f} for f in frases]
    mitad, acum = sum(len(f["texto"].split()) for f in fs) / 2, 0
    for f in fs:
        acum += len(f["texto"].split())
        if acum > mitad:
            return f["texto"]
    return fs[-1]["texto"]


def retencion_mitad() -> dict[str, float]:
    """{ref: YouTube relative retention at 50 %} from data/omega.sqlite (empty without a base)."""
    ruta = RAIZ / "data" / "omega.sqlite"
    if not ruta.exists():
        return {}
    con = sqlite3.connect(f"{ruta.as_uri()}?mode=ro", uri=True)
    try:
        filas = con.execute(
            "SELECT production_ref, relative FROM production_retention r WHERE relative IS NOT"
            " NULL AND ABS(t_ratio - 0.5) = (SELECT MIN(ABS(t_ratio - 0.5)) FROM"
            " production_retention WHERE production_ref = r.production_ref)"
        ).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    return {ref: float(rel) for ref, rel in filas}


def _mitades(proy: Path, curvas: dict[str, float]) -> str:
    """Best 2 and worst 2 videos by retention at 50 %, with the sentence that was playing."""
    filas = []
    for ref, rel in sorted(curvas.items(), key=lambda x: -x[1]):
        ruta = proy.parent / ref / "storyboard.json"
        if not ruta.exists():
            continue
        guion = json.loads(ruta.read_text(encoding="utf-8")).get("guion")
        if guion:
            filas.append(f'{ref} {rel:.2f} "{frase_mitad(guion)}"')
    if not filas:
        return "sin curvas medidas"
    n = min(2, len(filas) // 2)
    return f"aguantan: {'; '.join(filas[: max(n, 1)])} · caen: {'; '.join(filas[-n:]) if n else '-'}"


def reglas(
    proy: Path,
    publicados: list[str] | None = None,
    curvas: dict[str, float] | None = None,
) -> str:
    """Everything the gates will check, with today's vetoes, BEFORE writing: the same gates failed
    in 3 of 4 sessions (11-nov) and each failed run is a full-context turn. Also what the audience
    did at mid-video: G-GIRO passed both videos that collapsed there (13-nov), so the writer sees
    the measured result instead of a lexical proxy."""
    pub = refs_publicadas() if publicados is None else publicados
    mitades = _mitades(proy, retencion_mitad() if curvas is None else curvas)
    vetados = cierres_previos(proy, pub)[:CIERRE_VENTANA]
    libres = [
        c
        for c in ("pregunta", "dicotomia", "imperativo", "dato", "afirmacion")
        if c not in vetados
    ]
    previos = []
    for ref in [r for r in pub if r != proy.name][:3]:
        try:
            adn = json.loads(
                (proy.parent / ref / "adn.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            continue
        previos.append(
            f"{ref} ({adn.get('story_type')}, gancho {adn.get('hook_type')})"
        )
    p10 = int(HUECO_GIRO_MAX_S * PALABRAS_POR_S)
    cierres = f"{', '.join(vetados) or 'ninguno'}. Libres: {', '.join(libres)}"
    return f"""\
G-LARGO    {PALABRAS_MIN}-{PALABRAS_MAX} palabras en total.
G-GANCHO   1.ª oración: no empieza por número solo ni pronombre; nombre propio poco conocido con aposición ("Ronald Wayne, a ...").
           Y es UNA situación concreta y VISIBLE, rara pero de cualquiera, que se filma en un plano ("If you put a speed
           camera on the road, drivers slam on the brakes", "This guy called the FBI because his grass was too green");
           nunca tesis en retrospectiva ("solved the biggest problem", "outsmarted a billion-dollar company"), ranking,
           biografía ni noticia: esas las veta la puerta.
G-PORTADA  en las {PORTADA_PALABRAS} primeras palabras, el protagonista por su nombre y una cifra ("Hetty Green had $100 million ..."): es lo que enseña la portada.
           Con G-GANCHO a la vez: "Hetty Green, worth $100 million, ate her oatmeal cold to save on heating it". Temas de mecanismo: no aplica.
G-TU       you/your (o "most people") antes de la palabra {TU_PALABRA_MAX}.
G-GIRO     un giro cada ≤{p10} palabras. Cuenta como giro: frase con cifra, o "giro": true (solo si de verdad gira).
G-CIFRAS   ≤{CIFRAS_MAX} cifras protagonistas dichas en todo el guion (los años cuentan).
G-BUCLE    la última frase comparte una palabra de contenido (≥4 letras, no cifra) con la 1.ª.
G-CIERRE   tipos vetados (últimos {CIERRE_VENTANA} vídeos): {cierres}.
G-COMODIN  prohibido: {", ".join(COMODINES)}.
G-RELLENO  prohibido: {", ".join(RELLENO)}.
G-SERIE    {motor_serie.reglas(proy)}
Últimos publicados (no repetir estructura ni gancho): {"; ".join(previos) or "sin datos"}
MITAD      retención relativa de YouTube al 50 % y la frase que sonaba (PROVISIONAL, n bajo).
           {mitades}
           Aguantan los que a mitad avanzan una historia (pasa algo) o responden la pregunta del gancho; caen los que explican una estadística.
FORMATO V3 (docs/GUION-V3.md, puntúa y desempata, no bloquea): narrador con personalidad que CUENTA una
           historia real, nunca aconseja. Cadena causa-efecto: cada frase empuja la siguiente con but/so/then/because
           (P-CADENA ≥{CADENA_MIN}/100 palabras; P-ARRANQUE el 1.º antes de la palabra {ARRANQUE_MAX}). La 2.ª frase es una ACCIÓN o
           un conflicto, nunca biografía, contexto o estadística (ahí se fue la gente en ronald-wayne y average-401k).
           P-ADELANTO: un adelanto concreto ("but then he did something", "one mistake"), no "you won't believe".
           P-COMPARA: compara la cifra con algo cotidiano o famoso ("less than a used car", "more than Tim Cook").
           P-FINAL: remate (ironía, dato absurdo, frase del protagonista o vuelta al gancho), no pregunta (la cola de G-SERIE va después).
           Ironía/humor: 1-2 apartes secos del narrador sobre lo absurdo; cada frase con un sustantivo filmable.
COMPARTIR  (experimento) la última o penúltima frase da algo que mandar a alguien: una cifra difícil de creer, comparación con quien mira, o pregunta que pide opinión. Se mide en shares/alcance de Meta.
guiones.json: estructuras[2-3]{{id,nombre,frases[{{id,texto,giro?,cierre?}}]}}, ganchos[3-5]{{id,texto}}, juicio{{<id>: {{una_idea,bucle_abierto,giro: 1-5, nota}}}}.
Rellena ya el juicio de cada estructura; el de <estructura>+gN solo para la que gane (2 corridas en total)."""


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # consola de Windows en cp1252: ✓/✗/≈
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    proy = Path(sys.argv[1]).resolve()
    if "--reglas" in sys.argv:
        print(reglas(proy))
        return
    datos = json.loads((proy / "guiones.json").read_text(encoding="utf-8"))
    juicio = datos.get("juicio") or {}
    gs = guiones_previos(proy)
    previos = [tipo_cierre(g) for g in gs]
    sb_ruta = proy / "storyboard.json"
    sb: dict = (
        json.loads(sb_ruta.read_text(encoding="utf-8"))
        if sb_ruta.exists()
        else {"ref": proy.name}
    )
    # every new Short is an episode: assigned once here, kept on re-runs
    sr = None if sb.get("tipo_video") == "largo" else motor_serie.siguiente(proy)

    portada = not es_mecanismo(proy)
    ests = evaluar(
        [{"id": e["id"], "frases": e["frases"]} for e in datos["estructuras"]],
        previos,
        gs,
        sr,
        portada,
    )
    try:
        mejor_est, rank1 = elegir(ests, juicio)
    except FaltaJuicio as e:
        _pedir_juicio(e, ests)
    est = next(e for e in datos["estructuras"] if e["id"] == mejor_est["id"])
    variantes = evaluar(
        candidatos_gancho(est, datos.get("ganchos") or []), previos, gs, sr, portada
    )
    try:
        ganador, rank2 = elegir(variantes, juicio)
    except FaltaJuicio as e:
        _pedir_juicio(e, variantes)

    (proy / "guiones.md").write_text(
        informe(
            [
                ("Etapa 1 — estructura", rank1),
                (f"Etapa 2 — gancho sobre `{est['id']}`", rank2),
            ],
            juicio,
            ganador,
        ),
        encoding="utf-8",
    )
    sb["guion"] = _frases_guion(ganador["frases"])
    if sr:
        sb["serie"] = sr
    sb_ruta.write_text(
        json.dumps(sb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"✓ ganador {ganador['id']} ({ganador['fallos']} fallos de puerta) → {sb_ruta.name}, guiones.md"
        + (f" · {motor_serie.etiqueta(sr)}" if sr else "")
    )

    if "--ciego" in sys.argv:
        base = json.loads((proy / "guion_plantilla.json").read_text(encoding="utf-8"))[
            "guion"
        ]
        par_ciego(
            proy / "renders" / "ciego",
            [f["texto"] for f in base],
            [f["texto"] for f in ganador["frases"]],
        )
        print(
            "✓ par ciego en renders/ciego/ (A/B .txt + .mp3; la clave en .clave.json, no la abras)"
        )


if __name__ == "__main__":
    main()
