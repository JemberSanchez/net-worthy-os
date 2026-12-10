"""Compact spec -> storyboard.json, deterministic (docs/ESTADO.md, 9-dec "storyboard compilado").

    python video-v2/motor/compilar.py video-v2/<ref>                     # spec.json -> storyboard.json
    python video-v2/motor/compilar.py video-v2/<ref> --guion             # only guion/voz: start voz.py early
    python video-v2/motor/compilar.py video-v2/<ref> --desde-storyboard  # write spec.json from storyboard.json

Claude writes `spec.json`; everything mechanical is compiled, never hand-written:

    {"ref", "formato", "tema", "mood", "adn", "cifras", "aviso": [lines], "medios": {id: clip|imagen},
     "lineas": [{"t": "One sentence of the voice.", "giro": true, "oscuro": true,
                 "prueba": {"img", "texto", "marca": "<word>"},
                 "v": [<catalog scene (README) whose anchors are WORDS of this line>]}],
     "publicacion", "caption", ...any other storyboard key is copied as is}

Line 0 is the hook: one concrete, visible, odd situation (guionista G-GANCHO), never a thesis, ranking or news.
A new Short's line 0 opens with {"tipo": "portada", "img": <real face>, "cifra": {"texto": <figure the voice says
in its first 5 words>}} (no `en`: it starts at word 0); line 0's next scene needs its `en`.
A scene anchor in `v` is a word of its line ("fortune", "key$", "it#2" = 2nd in the line, "bills+0.3");
`en` defaults to the line start; "6" / "6:word" pass through untouched. A line without `v` keeps the previous
scene on screen. Compiled: `frase:palabra#n` anchors (sentence index of the VOICE, as anclas.frases splits
it), guion ids, subtitles, hot words, re-hook golpes on `giro` lines, sfx the last 3 videos did not use, music
mood, YMYL window, clips/imagenes, pruebas, carousel. Then the storyboard gates run on synthetic words (no
voice needed), plus the structure similarity against every previous video (< ESTRUCTURA_MAX).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

MOTOR = Path(__file__).resolve().parent
RAIZ = MOTOR.parents[1]
sys.path.insert(0, str(MOTOR))
sys.path.insert(0, str(RAIZ / "tools"))

import anclas

ESTRUCTURA_MAX = 0.6  # difflib ratio of the scene-type sequence vs any previous video
VOZ = {"motor": "kokoro", "voz": "am_adam", "speed": 0.95}
AVISO = {"final": True, "placa": True, "tam": 30}
ROLES_SFX = ("impacto", "tic", "monedas")
MAX_SONIDOS = 6
MAX_CALIENTES = 12
REGANCHO_PALABRAS = 28  # ~10 s at 165 wpm: a hit before rubrica G2's 12 s gap
ESTRELLA = re.compile(r"\*(.+?)\*")
CIFRA = re.compile(r"[$£€%\d]")
PALABRA = re.compile(r"^([^#$+]+?)(#\d+)?(\$)?([+-]\d+(?:\.\d+)?)?$")
NO_COPIAR = {"lineas", "medios", "mood", "caption"}


class SpecError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------
# sentences: the same split anclas.frases makes on the voice's words


def frases_por_linea(lineas: list[str]) -> list[list[tuple[int, list[str], list[str]]]]:
    """Per line: [(sentence index, tokens of that sentence in earlier lines, its tokens in this line)]."""
    out, k, cur = [], 0, []
    for texto in lineas:
        mias = []
        for tok in texto.split():
            if not mias or mias[-1][0] != k:
                mias.append((k, list(cur), []))
            mias[-1][2].append(tok)
            cur.append(tok)
            if anclas._FIN_FRASE.search(tok):
                k, cur = k + 1, []
        if not mias:
            raise SpecError(f"línea {len(out)} vacía")
        out.append(mias)
    if cur:
        raise SpecError("la última línea no termina en . ? !")
    return out


def palabras_sinteticas(lineas: list[str]) -> list[dict]:
    """words.json stand-in (0.3 s per token): anchors and their order validate before any voice."""
    toks = [t for x in lineas for t in x.split()]
    return [
        {"text": t, "start": round(i * 0.3, 2), "end": round(i * 0.3 + 0.25, 2)}
        for i, t in enumerate(toks)
    ]


def ancla(frases, valor, n: int) -> str:
    """'fortune' / 'it#2' / 'key$+0.2' of line `n` -> 'k:fortune[#m][$][+0.2]' (m counted in the sentence)."""
    v = str(valor).strip()
    if re.match(r"^\d+:", v):
        return v
    num = re.match(r"^(\d+)([+-]\d.*)?$", v)
    en_linea = {anclas.norm(t) for _, _, ts in frases for t in ts}
    if (
        num and num[1] not in en_linea
    ):  # "2009" is a word when the line says it, else a sentence index
        return v
    m = PALABRA.match(v)
    if not m:
        raise SpecError(f"línea {n}: ancla {v!r} mal escrita (palabra[#n][$][+s])")
    pal, nth = anclas.norm(m.group(1)), int((m.group(2) or "#1")[1:])
    vistos = 0
    for k, antes, toks in frases:
        for i, t in enumerate(toks):
            if anclas.norm(t) == pal and (vistos := vistos + 1) == nth:
                previas = sum(anclas.norm(x) == pal for x in antes + toks[:i])
                suf = f"#{previas + 1}" if previas else ""
                return f"{k}:{pal}{suf}{m.group(3) or ''}{m.group(4) or ''}"
    texto = " ".join(t for _, _, ts in frases for t in ts)
    raise SpecError(
        f"línea {n}: {m.group(1)!r} no está (o no {nth} veces) en «{texto}»"
    )


def inicio(frases, n: int) -> str:
    """Anchor of the line's first word: the bare sentence index when the line starts a sentence."""
    k, antes, toks = frases[0]
    return str(k) if not antes else ancla(frases, toks[0], n)


def _anclar(obj, frases, n: int):
    if isinstance(obj, list):
        return [_anclar(x, frases, n) for x in obj]
    if not isinstance(obj, dict):
        return obj
    return {
        k: ancla(frases, v, n)
        if k in anclas.CLAVES and isinstance(v, str)
        else _anclar(v, frases, n)
        for k, v in obj.items()
    }


# ---------------------------------------------------------------------------------------------
# generated parts


def _textos(obj) -> list[str]:
    if isinstance(obj, dict):
        return [
            t
            for k, v in obj.items()
            for t in ([v] if k == "texto" and isinstance(v, str) else _textos(v))
        ]
    if isinstance(obj, list):
        return [t for x in obj for t in _textos(x)]
    return []


def calientes(escenas: list[dict], guion: set[str]) -> list[str]:
    """Starred on-screen words the voice says (≥ 4 letters): the subtitle's gold words."""
    out = []
    for t in _textos(escenas):
        for frase in ESTRELLA.findall(t):
            out += [
                w for w in map(anclas.norm, frase.split()) if len(w) >= 4 and w in guion
            ]
    return list(dict.fromkeys(out))[:MAX_CALIENTES]


def ancla_fuerte(frases, linea: dict, n: int) -> str:
    """Re-hook anchor of a twist line: the first starred word on screen that the voice says, else its longest."""
    voz = [anclas.norm(t) for _, _, ts in frases for t in ts]
    for t in _textos(linea.get("v") or []):
        for w in (anclas.norm(x) for f in ESTRELLA.findall(t) for x in f.split()):
            if len(w) >= 4 and w in voz:
                return ancla(frases, w, n)
    return ancla(frases, max(voz, key=len), n)


def recientes(raiz: Path, ref: str, n: int = 3) -> set[str]:
    """Effect recordings of the last `n` registered videos (usado.json): the repetition gate's window."""
    f = raiz / "usado.json"
    vids = json.loads(f.read_text(encoding="utf-8"))["videos"] if f.exists() else []
    previos = [v for v in vids if v.get("ref") != ref][-n:]
    return {x for v in previos for x in (v.get("firma") or {}).get("efectos") or []}


def elegir_sfx(cat: dict, usados: set[str], ref: str, n: int) -> list[str]:
    """`n` one-hit effects whose recording the last videos did not use, in an order fixed by the ref."""

    def archivo(k):
        return (cat[k].get("commons") or k).removeprefix("File:")

    cand = [
        k
        for k, v in cat.items()
        if isinstance(v, dict)
        and v.get("tipo") == "golpe"
        and v.get("rol") in ROLES_SFX
        and not v.get("capa")
    ]
    libres = [k for k in cand if archivo(k) not in usados] or cand
    libres.sort(key=lambda k: hashlib.sha1(f"{ref}:{k}".encode()).hexdigest())
    return libres[:n]


def carrusel(escenas: list[dict], lineas: list[dict]) -> list[dict]:
    """One slide per scene with real media and a text (max 6): the video's own beats, in order."""
    out = []
    for e in escenas:
        f = e.get("fondo") if isinstance(e.get("fondo"), dict) else {}
        media = (
            (e.get("clip") and f"clip:{e['clip']}@2")
            or (e.get("img") and f"img:{e['img']}")
            or (f.get("clip") and f"clip:{f['clip']}@2")
            or (f.get("img") and f"img:{f['img']}")
        )
        textos = [
            t
            for t in _textos({k: v for k, v in e.items() if k != "kicker"})
            if t.strip()
        ]
        if media and textos:
            k = (
                e["kicker"].get("texto", "")
                if isinstance(e.get("kicker"), dict)
                else ""
            )
            out.append(
                {
                    "fondo": media,
                    "kicker": k,
                    "titulo": textos[-1],
                    "texto": lineas[e["_linea"]]["t"][:170],
                }
            )
    return out[:6]


# ---------------------------------------------------------------------------------------------


def compilar(spec: dict, raiz: Path) -> dict:
    import construir

    ls = spec.get("lineas") or []
    if not ls:
        raise SpecError("spec sin `lineas`")
    frases = frases_por_linea([x["t"] for x in ls])
    ultima = frases[-1][-1][0]
    primera = min(
        frases[0][-1][0] + 1, ultima
    )  # first sentence the hook line does not touch
    escenas, pruebas, golpes, oscuro = [], [], [], []
    sin_golpe = 0
    for n, (x, fr) in enumerate(zip(ls, frases, strict=True)):
        vs = [x["v"]] if isinstance(x.get("v"), dict) else x.get("v") or []
        for j, e in enumerate(vs):
            if "en" not in e and j:
                raise SpecError(
                    f"línea {n}: su escena {j + 1} necesita `en` (una palabra de la línea)"
                )
            escenas.append({**_anclar({"en": inicio(fr, n), **e}, fr, n), "_linea": n})
        if p := x.get("prueba"):
            pruebas.append(_anclar({"en": inicio(fr, n), **p}, fr, n))
        propio = any(
            e.get("golpe") or e.get("tipo") == "contador3d"
            for e in escenas
            if e["_linea"] == n
        )
        sin_golpe = 0 if propio else sin_golpe + len(x["t"].split())
        # revelacion/contador3d bring their own hit (never twice); twists and long stretches get one
        if not propio and (x.get("giro") or sin_golpe >= REGANCHO_PALABRAS) and n:
            golpes.append(ancla_fuerte(fr, x, n))
            sin_golpe = 0
        if x.get("oscuro") and not oscuro:
            oscuro = [str(fr[0][0]), str(min(fr[-1][0] + 1, ultima))]
    if not escenas or escenas[0]["_linea"] != 0:
        raise SpecError("la línea 0 necesita su escena (`v`): el gancho no hereda nada")
    medios = spec.get("medios") or {}
    es_clip = {
        k: bool(
            m.get("pexels")
            or re.search(r"\.(webm|ogv|mp4)$", str(m.get("commons", "")))
        )
        for k, m in medios.items()
    }
    sitios = golpes + [
        e["items"][0]["en"]
        for e in escenas
        if e.get("tipo") == "lista" and e.get("items")
    ]
    sfx = elegir_sfx(
        construir.catalogo_sfx(), recientes(raiz, spec["ref"]), spec["ref"], MAX_SONIDOS
    )
    sb = {
        "ref": spec["ref"],
        "guion": [
            {
                "id": f"f{n + 1}",
                "texto": x["t"],
                **({"giro": True} if x.get("giro") else {}),
                **({"cierre": x["cierre"]} if x.get("cierre") else {}),
            }
            for n, x in enumerate(ls)
        ],
        "voz": VOZ,
        **{k: v for k, v in spec.items() if k not in NO_COPIAR},
        "adn": {**(spec.get("adn") or {}), "renderer_version": "v2-hyperframes"},
        # from the first sentence the hook line does not touch (a hook ending mid-sentence shares it)
        "subtitulos": [str(primera), str(ultima)],
        "calientes": calientes(
            escenas, {anclas.norm(t) for x in ls for t in x["t"].split()}
        ),
        "golpes": golpes,
        "sonidos": [
            {"sfx": s, "en": a}
            for s, a in zip(sfx, dict.fromkeys(sitios), strict=False)
        ],
        "musica": spec.get("musica")
        or {
            "pista": {"mood": spec.get("mood") or "tension"},
            **({"oscuro": oscuro} if oscuro else {}),
        },
        "clips": {k: m for k, m in medios.items() if es_clip[k]},
        "imagenes": {k: m for k, m in medios.items() if not es_clip[k]},
        "escenas": [{k: v for k, v in e.items() if k != "_linea"} for e in escenas],
    }
    if isinstance(spec.get("aviso"), list):
        # the YMYL line shows over the first figure after the hook
        s = next(
            (
                fr[0][0]
                for x, fr in list(zip(ls, frases, strict=True))[1:]
                if CIFRA.search(x["t"])
            ),
            1,
        )
        sb["aviso"] = {
            "lineas": spec["aviso"],
            # a figure in the last sentence: the window ends there instead of collapsing to zero
            "ventanas": [
                [str(max(s - 1, primera)), str(s)]  # never over the hook/cover
                if s == ultima
                else [str(s), str(min(s + 1, ultima))]
            ],
            **AVISO,
        }
    if pruebas:
        sb["pruebas"] = pruebas
    sb["social"] = spec.get("social") or {
        "carrusel": carrusel(escenas, ls),
        "caption": spec.get("caption", ""),
    }
    return sb


def estructura(
    sb: dict, proy: Path, excluir: tuple[str, ...] = ()
) -> tuple[float, str]:
    """Max structure similarity (medir_parecido.comparar) against every other storyboard of the brand."""
    import medir_parecido

    best = (0.0, "-")
    for f in sorted(proy.parent.glob("*/storyboard.json")):
        if f.parent.resolve() == proy.resolve() or f.parent.name in excluir:
            continue
        try:
            otro = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if otro.get("marca") == sb.get("marca"):
            best = max(
                best, (medir_parecido.comparar(sb, otro)["estructura"], f.parent.name)
            )
    return best


def errores(sb: dict, proy: Path, excluir: tuple[str, ...] = ()) -> list[str]:
    """The storyboard gates that need no voice, on synthetic words, plus the structure similarity."""
    import construir
    import puertas
    import social
    import trazabilidad

    words = palabras_sinteticas([g["texto"] for g in sb["guion"]])
    pub = sb.get("publicacion") or {}
    textos = {k: pub[k] for k in ("titulo", "descripcion") if pub.get(k)}
    textos["caption"] = (sb.get("social") or {}).get("caption", "")
    out = construir.validar(json.loads(json.dumps(sb)), words)
    out += construir.errores_seleccion(sb, proy)
    out += trazabilidad.sin_fuente(sb) + trazabilidad.sin_fuente_publicacion(sb, textos)
    out += social.validar(sb) + puertas.variedad_escenas(sb)
    out += puertas.sin_portada(sb, proy)
    if (e := estructura(sb, proy, excluir))[0] >= ESTRUCTURA_MAX:
        out.append(
            f"estructura {e[0]} con {e[1]} (≥ {ESTRUCTURA_MAX}): cambia el tipo de alguna escena"
        )
    return out


def spec_de(sb: dict) -> dict:
    """Spec from an existing storyboard (migration and tests): scenes keep their fields, an anchor becomes a
    bare word when that is unambiguous; everything compilar() generates is dropped."""
    ls = [
        {
            "t": g["texto"],
            **({"giro": True} if g.get("giro") else {}),
            **({"cierre": g["cierre"]} if g.get("cierre") else {}),
        }
        for g in sb["guion"]
    ]
    frases = frases_por_linea([x["t"] for x in ls])
    linea_de: dict[int, int] = {}
    for n, fr in enumerate(frases):
        for k, _, _ in fr:
            linea_de.setdefault(k, n)
    entera = {k for fr in frases for k, antes, _ in fr if not antes} - {
        k for fr in frases[1:] for k, antes, _ in fr[:1] if antes
    }

    def a_palabra(v: str, n: int):
        m = re.match(r"^(\d+):([^#$+]+?)([$].*|[+-]\d.*)?$", v)
        if not (m and int(m[1]) in entera and linea_de[int(m[1])] == n):
            return v
        veces = sum(anclas.norm(t) == anclas.norm(m[2]) for t in ls[n]["t"].split())
        return m[2] + (m[3] or "") if veces == 1 else v

    def suelta(obj, n):
        if isinstance(obj, list):
            return [suelta(x, n) for x in obj]
        if not isinstance(obj, dict):
            return obj
        return {
            k: a_palabra(v, n)
            if k in anclas.CLAVES and isinstance(v, str)
            else suelta(v, n)
            for k, v in obj.items()
        }

    def linea(a) -> int:
        return linea_de[int(re.match(r"\d+", str(a)).group())]

    for e in sb.get("escenas") or []:
        n = linea(e["en"])
        v = suelta(e, n)
        if v["en"] == inicio(frases[n], n):
            del v["en"]
        ls[n].setdefault("v", []).append(v)
    for p in sb.get("pruebas") or []:
        ls[linea(p["en"])]["prueba"] = suelta(p, linea(p["en"]))
    fuera = {"guion", "escenas", "pruebas", "subtitulos", "calientes", "golpes", "sonidos",
             "musica", "clips", "imagenes", "aviso", "social", "voz", "adn"}  # fmt: skip
    return {
        **{k: v for k, v in sb.items() if k not in fuera},
        "adn": {
            k: v for k, v in (sb.get("adn") or {}).items() if k != "renderer_version"
        },
        "mood": ((sb.get("musica") or {}).get("pista") or {}).get("mood") or "tension",
        "medios": {**(sb.get("imagenes") or {}), **(sb.get("clips") or {})},
        "aviso": (sb.get("aviso") or {}).get("lineas") or [],
        "caption": (sb.get("social") or {}).get("caption", ""),
        "lineas": ls,
    }


def main(argv: list[str]) -> int:
    if not argv:
        raise SystemExit(__doc__)
    proy = Path(argv[0]).resolve()
    f_spec, f_sb = proy / "spec.json", proy / "storyboard.json"
    if "--desde-storyboard" in argv:
        spec = spec_de(json.loads(f_sb.read_text(encoding="utf-8")))
        f_spec.write_text(
            json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"✓ {f_spec} ({f_spec.stat().st_size} B)")
        return 0
    spec = json.loads(f_spec.read_text(encoding="utf-8"))
    if (
        "--guion" in argv
    ):  # only what voz.py reads: the voice starts while the scenes are written
        sb = json.loads(f_sb.read_text(encoding="utf-8")) if f_sb.exists() else {}
        sb.update(
            ref=spec["ref"],
            guion=[
                {"id": f"f{n + 1}", "texto": x["t"]}
                for n, x in enumerate(spec["lineas"])
            ],
            voz=spec.get("voz") or VOZ,
            pronuncia_ok=spec.get("pronuncia_ok") or [],
        )
        f_sb.write_text(json.dumps(sb, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"✓ guion de {len(sb['guion'])} líneas en {f_sb.name}: lanza voz.py")
        return 0
    try:
        sb = compilar(spec, proy.parent)
    except SpecError as e:
        print(f"✗ spec: {e}")
        return 1
    if errs := errores(sb, proy):
        print(
            "✗ storyboard compilado inválido (corrige spec.json):\n  - "
            + "\n  - ".join(errs)
        )
        return 1
    f_sb.write_text(json.dumps(sb, ensure_ascii=False, indent=1), encoding="utf-8")
    e = estructura(sb, proy)
    print(
        f"✓ {f_sb.name}: {f_sb.stat().st_size} B desde spec de {f_spec.stat().st_size} B · "
        f"{len(sb['escenas'])} escenas · estructura máx. {e[0]} ({e[1]})"
    )
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
