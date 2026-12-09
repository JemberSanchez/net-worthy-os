"""Closed catalog of MECHANICAL fixes for gate failures, used by `producir.py --auto`.

Mechanical = the gate's own message says what to change and nothing is invented: an anchor naming a
word the script holds exactly once, a text shown too briefly entering earlier inside its own scene, a
document's `hasta` lengthened to its reading time, an ambient sound given the rest of its scene...
Everything else (a figure missing from `cifras`, the same opening as recent videos, a script too long,
two texts on one cine photo) comes back untouched in `pendientes`, for Claude.

The gates are never loosened here: thresholds are read from the same `puertas._U` / rubric, and
producir re-runs the SAME gates after every fix. A fix that does not satisfy its gate fails again.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import anclas
import construir
import critico
import puertas

MARGEN = 0.05  # s past each threshold: a fix must not land exactly on the limit


# ───────────────────────────── anchors ─────────────────────────────
def desplazar(ancla: str, d: float) -> str:
    """'6:shares$+0.2' moved by d seconds (offset merged, '+0' dropped)."""
    a = str(ancla).strip()
    m = anclas._ANCLA.match(a)
    if not m:
        raise anclas.AnclaError(f"ancla mal escrita: {ancla!r}")
    base = a[: m.start(5)] if m.group(5) else a
    off = round(float(m.group(5) or 0) + d, 2)
    return base + (f"{off:+g}" if off else "")


def ancla_de_palabra(words: list[dict], i: int, fin: bool = False) -> str:
    """Anchor 'frase:palabra[#n][$]' that resolves to word i."""
    fr = anclas.frases(words)
    k = next(k for k, idx in enumerate(fr) if i in idx)
    w = anclas.norm(words[i]["text"])
    n = sum(anclas.norm(words[j]["text"]) == w for j in fr[k] if j <= i)
    return f"{k}:{w}" + (f"#{n}" if n > 1 else "") + ("$" if fin else "")


def reancla(words: list[dict], ancla: str) -> str | None:
    """A broken anchor whose word is unambiguous: 'ninety' inside 'ninety-three' of the same sentence,
    a word the whole script says once (sentences renumbered), or 'K$' = end of sentence K."""
    a = str(ancla).strip()
    fr = anclas.frases(words)
    if m := re.fullmatch(r"(\d+)\$([+-]\d+(?:\.\d+)?)?", a):
        k = int(m.group(1))
        return (
            ancla_de_palabra(words, fr[k][-1], True) + (m.group(2) or "")
            if k < len(fr)
            else None
        )
    m = anclas._ANCLA.match(a)
    if (
        not m or m.group(2) is None or m.group(3)
    ):  # an explicit #n was counted by hand: no guessing
        return None
    k, obj = int(m.group(1)), anclas.norm(m.group(2))
    dentro = [
        i
        for i in (fr[k] if k < len(fr) else [])
        if obj in anclas.norm(words[i]["text"]).split("-")
    ]
    todas = [i for i, w in enumerate(words) if anclas.norm(w["text"]) == obj]
    if len(dentro) == 1:
        i = dentro[0]
    elif not dentro and len(todas) == 1:
        i = todas[0]
    else:
        return None
    return ancla_de_palabra(words, i, bool(m.group(4))) + (m.group(5) or "")


def _sustituir(o, viejo: str, nuevo: str) -> int:
    """Replaces every string == viejo (anchors live in dicts and in lists such as `golpes`)."""
    n = 0
    items = (
        o.items()
        if isinstance(o, dict)
        else enumerate(o)
        if isinstance(o, list)
        else []
    )
    for k, v in list(items):
        if k == "guion":
            continue
        if v == viejo:
            o[k], n = nuevo, n + 1
        else:
            n += _sustituir(v, viejo, nuevo)
    return n


def _sitios_ancla(sb: dict):
    """(container, key, is the end of a range) of every anchor of the storyboard, as validar reads them."""

    def walk(o):
        for k, v in (
            o.items()
            if isinstance(o, dict)
            else enumerate(o)
            if isinstance(o, list)
            else []
        ):
            if k == "guion":
                continue
            if isinstance(o, dict) and k in anclas.CLAVES and isinstance(v, str):
                yield o, k, False
            else:
                yield from walk(v)

    yield from walk(sb)
    for lst in (sb.get("golpes"), (sb.get("musica") or {}).get("oscuro")):
        yield from ((lst, i, False) for i in range(len(lst or [])))
    for par in (sb.get("aviso") or {}).get("ventanas") or []:
        yield from ((par, i, False) for i in range(len(par)))
    sub = sb.get("subtitulos") or []
    yield from ((sub, i, i == 1) for i in range(len(sub)))


def _de_entrada(sb: dict, words: list[dict], a: str, fin: bool) -> str | None:
    """Anchor 'K[:w[#n]][$][+s]' read with K = guion ENTRY (how 4 storyboards were written) -> sentence anchor."""
    m = anclas._ANCLA.match(str(a).strip())
    entradas, i = [], 0
    for g in sb.get("guion") or []:
        n = len(g["texto"].split())
        entradas.append(list(range(i, i + n)))
        i += n
    if not m or i != len(words) or int(m.group(1)) >= len(entradas):
        return None
    ws, off = entradas[int(m.group(1))], m.group(5) or ""
    if m.group(2) is None:
        k = next(
            k for k, f in enumerate(anclas.frases(words)) if ws[-1 if fin else 0] in f
        )
        return f"{k}{off}"
    hits = [j for j in ws if anclas.norm(words[j]["text"]) == anclas.norm(m.group(2))]
    n = int(m.group(3) or 1)
    return (
        ancla_de_palabra(words, hits[n - 1], bool(m.group(4))) + off
        if len(hits) >= n
        else None
    )


def frases_a_oraciones(sb: dict, words: list[dict]) -> str | None:
    """Anchors written by guion entry when an entry holds 2+ sentences (hot-inflation, oseola-mccarty, anne-scheiber,
    huang-exit: remapped by hand). Only when some anchor fails as a sentence anchor and EVERY one resolves as an entry
    anchor: one typo in a sentence-anchored storyboard does not resolve that way. Rewrites `sb` in place."""
    sitios = list(_sitios_ancla(sb))

    def falla(a):
        try:
            anclas.t(words, str(a))
            return False
        except anclas.AnclaError:
            return True

    nuevos = [_de_entrada(sb, words, str(c[k]), fin) for c, k, fin in sitios]
    if not any(falla(c[k]) for c, k, _ in sitios) or None in nuevos:
        return None
    cambios = 0
    for (c, k, _), n in zip(sitios, nuevos, strict=True):
        cambios += str(c[k]) != n
        c[k] = n
    return (
        f"anclas por entrada de guion -> por oración ({cambios} cambiadas)"
        if cambios
        else None
    )


# ───────────────────────────── helpers ─────────────────────────────
def _objetos(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _objetos(v)
    elif isinstance(o, list):
        for v in o:
            yield from _objetos(v)


def _t(words: list[dict], v, defecto: float) -> float:
    if isinstance(v, str):
        return anclas.t(words, v)
    return float(v) if isinstance(v, (int, float)) else defecto


# ───────────────────────────── one fixer per gate message ─────────────────────────────
# Each takes (sb, words, plan, match) and returns what it did, or None (not mechanical HERE).
def _ancla(sb, words, p, m):
    viejo = m.group(1)[1:-1]  # the gate prints anchors with repr(): '4$' -> 4$
    nuevo = reancla(words, viejo)
    if nuevo is None or _sustituir(sb, viejo, nuevo) == 0:
        return None
    return f"ancla {viejo!r} -> {nuevo!r}"


def _texto_breve(sb, words, p, m):
    k, txt = int(m.group(1)), m.group(2)
    s, ps = sb["escenas"][k], p["escenas"][k]
    minimo = puertas._U["texto_min_s"] + MARGEN
    for o in _objetos(s):
        if o.get("texto") != txt:
            continue
        en = _t(words, o.get("en"), ps["t0"])
        fin = min(_t(words, o.get("hasta"), ps["t1"]), ps["t1"])
        falta = minimo - (fin - en)
        if falta <= 0:
            continue
        alargar = min(falta, ps["t1"] - fin) if isinstance(o.get("hasta"), str) else 0.0
        adelantar = falta - alargar
        if adelantar > 0 and (
            not isinstance(o.get("en"), str) or en - adelantar < ps["t0"]
        ):
            return (
                None  # would leave its scene: the cut itself must move (not mechanical)
            )
        if alargar > 0:
            o["hasta"] = desplazar(o["hasta"], alargar)
        if adelantar > 0:
            o["en"] = desplazar(o["en"], -adelantar)
        return f'escena {k}: "{txt}" {minimo:.2f}s en pantalla'
    return None


def _pantalla_vacia(sb, words, p, m):
    k = int(m.group(1))
    s, ps = sb["escenas"][k], p["escenas"][k]
    con_texto = [
        o for o in _objetos(s) if o.get("texto") and isinstance(o["texto"], str)
    ]
    if not con_texto:
        return None
    o = min(con_texto, key=lambda o: _t(words, o.get("en"), ps["t0"]))
    objetivo = ps["t0"] + puertas._U["vacia_max_s"] - MARGEN
    en = _t(words, o.get("en"), ps["t0"])
    if not isinstance(o.get("en"), str) or en <= objetivo:
        return None
    o["en"] = desplazar(o["en"], objetivo - en)
    return f'escena {k}: "{o["texto"]}" entra {en - objetivo:.2f}s antes'


def _prueba_breve(sb, words, p, m):
    img, visto, desde, pide = (
        m.group(1),
        float(m.group(2)),
        float(m.group(3)),
        float(m.group(4)),
    )
    # the same document can be shown twice: the one the gate measured starts at `desde`
    x = next(
        (
            x
            for x in sb.get("pruebas") or []
            if x.get("img") == img and abs(anclas.t(words, x["en"]) - desde) < 0.06
        ),
        None,
    )
    if x is None:
        return None
    falta = pide - visto + MARGEN
    t0 = anclas.t(words, x["en"])
    if t0 + visto + falta > p["D"]:
        return None  # capped by the end of the video: lengthening cannot help
    x["hasta"] = (
        desplazar(x["hasta"], falta)
        if x.get("hasta")
        else desplazar(x["en"], round(visto + falta, 2))
    )
    return f"prueba {img}: hasta {x['hasta']!r}"


def _sfx_dur(sb, words, p, m):
    j = int(m.group(1))
    x = sb["sonidos"][j]
    t = anclas.t(words, x["en"])
    fin = next((s["t1"] for s in p["escenas"] if s["t0"] <= t < s["t1"]), None)
    if fin is None:
        return None
    x["dur"] = round(max(1.0, fin - t), 2)  # an ambient bed lasts its scene
    return f"sonidos[{j}] ({x['sfx']}): dur {x['dur']}s"


def _duotono(sb, words, p, m):
    v = (sb.get("imagenes") or {}).get(m.group(1))
    if v is None or v.get("color") or v.get("archivo"):
        return None
    v["color"] = (
        True  # `archivo` would claim a provenance nobody checked; colour claims nothing
    )
    return f"imagenes.{m.group(1)}: color"


def _solapados(sb, words, p, m):
    k, ta, tb = int(m.group(1)), m.group(2), m.group(3)
    rs = sb["escenas"][k].get("rotulos") or []
    a = next((r for r in rs if r.get("texto") == ta), None)
    b = next((r for r in rs if r.get("texto") == tb), None)
    if a is None or b is None or not isinstance(b.get("en"), str):
        return None
    if _t(words, a.get("en"), 0) > _t(words, b.get("en"), 0):
        a, b = b, a
    if not isinstance(b.get("en"), str):
        return None
    a["hasta"] = b["en"]  # the first one leaves when the second one enters
    return f'escena {k}: "{a["texto"]}" hasta {b["en"]!r}'


def _sin_subtitulo(sb, words, p, m):
    """Uncaptioned voice on a scene with no text of its own: widen `subtitulos` to its sentences.
    A `limpio` scene hides captions anyway (removing `limpio` is a design call: not mechanical)."""
    k, t0, t1 = int(m.group(1)), float(m.group(2)), float(m.group(3))
    sub = sb.get("subtitulos")
    if (
        sb["escenas"][k].get("limpio")
        or not sub
        or not all(str(x).isdigit() for x in sub)
    ):
        return None
    ks = [
        j
        for j, f in enumerate(anclas.frases(words))
        if any(
            t0 - MARGEN <= (words[i]["start"] + words[i]["end"]) / 2 <= t1 + MARGEN
            for i in f
        )
    ]
    if not ks:
        return None
    nuevo = [str(min(int(sub[0]), ks[0])), str(max(int(sub[1]), ks[-1]))]
    if nuevo == [str(x) for x in sub]:
        return None
    sb["subtitulos"] = nuevo
    return f"subtitulos {sub} -> {nuevo}"


def _contador(sb, words, p, m):
    k = int(m.group(1))
    s, ps = sb["escenas"][k], p["escenas"][k]
    valor = float(m.group(2).replace(",", ""))
    voz = puertas._voz_dice(
        p["words"], valor, ps["t0"] - puertas._U["contador_ventana_s"]
    )
    i = next((i for i, w in enumerate(words) if w["start"] == voz), None)
    if voz is None or i is None:
        return None
    ancla = ancla_de_palabra(words, i)
    if s.get("contador") and float(s["contador"].get("valor", -1)) == valor:
        s["contador"]["en"] = ancla
    elif ((s.get("flujo") or {}).get("contador") or {}).get("valor") == valor:
        s["flujo"]["en"] = desplazar(
            ancla, -0.5
        )  # plan(): the count starts at flujo.en + 0.5
    elif s.get("tipo") == "contador3d" and float(s.get("valor", -1)) == valor:
        s["en"] = (
            ancla  # plan(): counts from en - PRE + 0.05, inside the gate's tolerance
        )
    else:
        return None
    return f"escena {k}: contador de {m.group(2)} anclado a {ancla!r}"


def _aspecto_cine(sb, words, p, m):
    """A cine photo carries its one text as a caption, in the look this storyboard's captions already
    have (most common `pos` and `estilo`). Two texts would need a layout decision: not mechanical."""
    k = int(m.group(1))
    s = sb["escenas"][k]
    campos = [c for c in ("kicker", "titulo", "sub") if s.get(c)]
    otros = [
        (e.get("pos"), r.get("estilo"))
        for e in sb["escenas"]
        if e is not s and e.get("pos")
        for r in e.get("rotulos") or []
    ]
    if len(campos) != 1 or s.get("rotulos") or not otros:
        return None
    pos, estilo = max(set(otros), key=otros.count)
    v = s.pop(campos[0])
    r = dict(v) if isinstance(v, dict) else {"texto": v}
    s["rotulos"] = [
        {**({"estilo": estilo} if estilo else {}), **r}
    ]  # the author's own style wins
    s.setdefault("pos", pos)
    return f"escena {k}: {campos[0]} -> rotulos (pos {s['pos']})"


def _historia(sb, words, p, m):
    """Story cut mid-sentence or past 14 s: back to the end of the last finished sentence before it."""
    h = (sb.get("social") or {}).get("historia") or {}
    try:
        t = anclas.t(words, h["hasta"])
    except (anclas.AnclaError, KeyError):
        return None
    tope = min(t + 0.01, 14.0 - 0.35)  # the same limits puertas.historia_corte checks
    fin = [
        i
        for i, w in enumerate(words)
        if w["end"] <= tope and re.search(r"[.?!][\"')\]]*$", w["text"])
    ]
    if not fin:
        return None
    h["hasta"] = ancla_de_palabra(words, fin[-1], fin=True)
    return f"historia: corte al final de la frase anterior ({h['hasta']})"


def _fondo_social(sb, words, p, m):
    """A slide whose background hides its text (OCR at the edge or title unread, E3/E4): the next declared background not already in the carousel, reviewed clips first, never a proof
    document. Cyclic from the failing one, so a second failure moves on instead of coming back."""
    car = (sb.get("social") or {}).get("carrusel") or []
    k = int(m.group(1)) - 1
    if not 0 <= k < len(car):
        return None
    docs = {pr.get("img") for pr in sb.get("pruebas") or []}
    cands = [
        f"clip:{c}@1"
        for c, v in (sb.get("clips") or {}).items()
        if v.get("visto") is True
    ]
    cands += [f"img:{i}" for i in sb.get("imagenes") or {} if i not in docs]
    viejo = str(car[k].get("fondo", ""))
    claves = [c.split("@")[0] for c in cands]
    i = claves.index(viejo.split("@")[0]) + 1 if viejo.split("@")[0] in claves else 0
    usados = {str(d.get("fondo", "")).split("@")[0] for d in car}
    nuevo = next(
        (c for c in cands[i:] + cands[:i] if c.split("@")[0] not in usados), None
    )
    if nuevo is None:
        return None
    car[k]["fondo"] = nuevo
    return f"diapositiva {k + 1}: fondo {viejo} -> {nuevo}"


CATALOGO = [
    (
        re.compile(
            r'^diapositiva (\d+): (?:".*" toca el borde|el título .* no se lee en la imagen)'
        ),
        _fondo_social,
    ),
    (re.compile(r"^historia: (el corte en|`hasta` en) [\d.]+s"), _historia),
    (
        re.compile(r"^escena (\d+): con aspecto cine el texto va en `rotulos`"),
        _aspecto_cine,
    ),
    (re.compile(r"^ancla ('[^']*'|\"[^\"]*\"): '[^']*' aparece \d+ vez/veces"), _ancla),
    (re.compile(r"^ancla mal escrita: ('[^']*'|\"[^\"]*\")"), _ancla),
    (re.compile(r'^escena (\d+): "(.*)" se ve solo [\d.]+s desde'), _texto_breve),
    (re.compile(r"^escena (\d+) \(\w+\): pantalla vacía"), _pantalla_vacia),
    (
        re.compile(
            r"^prueba (.+?): se ve ([\d.]+)s desde ([\d.]+)s .* pide ([\d.]+)s: alarga"
        ),
        _prueba_breve,
    ),
    (re.compile(r"^sonidos\[(\d+)\]: '[^']*' es ambiente: lleva `dur`"), _sfx_dur),
    (re.compile(r"^imagenes\.(.+?): duotono solo para archivo real"), _duotono),
    (re.compile(r'^escena (\d+): "(.*)" y "(.*)" se solapan'), _solapados),
    (re.compile(r"^escena (\d+): el contador de ([\d,.]+) arranca"), _contador),
    (
        re.compile(r"^escena (\d+): voz sin subtítulo ([\d.]+)-([\d.]+)s"),
        _sin_subtitulo,
    ),
]
_SIN_PLAN = {
    _ancla,
    _duotono,
    _aspecto_cine,
    _historia,
    _fondo_social,
}  # the rest read scene times from the plan


def arreglar_storyboard(
    sb: dict, words: list[dict], errores: list[str]
) -> tuple[dict, list[str], list[str]]:
    """(new storyboard, what was fixed, what is left for Claude). Never mutates `sb`."""
    nuevo = copy.deepcopy(sb)
    hechos, pendientes, hecho = [], [], {}
    if any(e.strip().startswith("ancla ") for e in errores) and (
        r := frases_a_oraciones(nuevo, words)
    ):  # one cause behind every broken anchor: they are re-measured next round
        hechos.append(r)
        errores = [e for e in errores if not e.strip().startswith("ancla ")]
    sb = nuevo
    p = None  # broken anchors: only the plan-free fixers can run this round
    # sounds do not move scenes, and a malformed one (ambient without `dur`) crashes plan()
    for intento in (sb, {**sb, "sonidos": []}):
        try:
            p = construir.plan(copy.deepcopy(intento), words)
            break
        except (anclas.AnclaError, KeyError, ValueError, TypeError, IndexError):
            continue
    for e in (x.strip() for x in errores):
        fn, m = next(
            ((fn, m) for rx, fn in CATALOGO if (m := rx.match(e))), (None, None)
        )
        clave = (fn, m.groups()) if m else None
        if (
            clave in hecho
        ):  # two rules on the same target (two texts at one slide's edge): one fix
            r = hecho[clave]
        else:
            r = (
                fn(nuevo, words, p, m)
                if fn and (p is not None or fn in _SIN_PLAN)
                else None
            )
            if clave:
                hecho[clave] = r
        if r:
            hechos.append(r)
        else:
            pendientes.append(e)
    return nuevo, list(dict.fromkeys(hechos)), pendientes


# ───────────────────────────── gates after the build / render ─────────────────────────────
def _ventanas(proy: Path):
    return critico.ventanas(
        critico.plan_de_html((proy / "index.html").read_text(encoding="utf-8"))
    )


def _fondo_oscuro(proy: Path, sb: dict, k: int) -> str | None:
    """Text still unread with the background at critico.OPACIDAD_MIN: the darkest reviewed clip under it, the fix done
    by hand in anne-scheiber (revelacion 3, 'apt' luma 168 -> 'vela' 42). Only a clip darker than the current one."""
    e = (sb.get("escenas") or [])[k] if k < len(sb.get("escenas") or []) else {}
    o = e.get("fondo") if isinstance(e.get("fondo"), dict) else None
    if e.get("tipo") == "foto" or ("fondo" in e and not (o and o.get("clip"))):
        return None  # a photo, an image or a "clip:x@n" string background is a choice: not mechanical
    try:
        if _ventanas(proy)[k][0] < puertas.GANCHO_S:
            return None  # the hook wants a BRIGHT clip (E1, _gancho_claro): never darken it
    except (OSError, IndexError):
        return None
    vistos = [c for c, v in (sb.get("clips") or {}).items() if v.get("visto") is True]
    lu = construir.lumas_clips(proy, sb, vistos)
    actual = (o or {}).get("clip")
    oscuro = min((c for c in lu if c != actual), key=lu.get, default=None)
    if oscuro is None or (actual in lu and lu[oscuro] >= lu[actual]):
        return None
    if o is None:
        e["fondo"] = {"clip": oscuro}
    else:
        o["clip"] = oscuro
    return f"escena {k}: fondo al clip más oscuro '{oscuro}' (luma {lu[oscuro]:g}{f', antes {actual}' if actual else ''})"


def _aplicar_parches(
    sb: dict, fallos: list[dict], proy: Path | None = None
) -> tuple[dict, list[str], list[str]]:
    """The critic's own closed catalog (critico.aplicar), one failure at a time so a patch that
    changes nothing (fondo_suave on a photo, opacity already at its floor) stays pending."""
    hechos, pendientes = [], []
    for f in fallos:
        nuevo, h = critico.aplicar(sb, [f["parche"]]) if f.get("parche") else (sb, [])
        p = f.get("parche") or {}
        if h:
            sb, hechos = nuevo, hechos + h
        elif (
            proy is not None
            and p.get("op") == "fondo_suave"
            and isinstance(p.get("escena"), int)
            and (r := _fondo_oscuro(proy, sb, p["escena"]))
        ):
            hechos.append(r)
        else:
            pendientes.append(critico.linea(f))
    return sb, list(dict.fromkeys(hechos)), pendientes


def fallos_contraste(proy: Path, sb: dict, detalle: str) -> list[dict]:
    qa = {
        "puertas": [{"puerta": "contraste", "ok": False, "detalle": detalle}],
        "_aviso": (sb.get("aviso") or {}).get("lineas") or [],
    }
    return critico.fallos_de_qa(qa, _ventanas(proy))


def fallos_ritmo(proy: Path, words: list[dict], detalle: str) -> list[dict]:
    m = re.search(r"([\d.]+) s \(desde t≈([\d.]+) s\)", detalle)
    if not m:
        return []
    rr = {"max_s": float(m.group(1)), "desde_s": float(m.group(2))}
    rub = critico.cargar_rubrica(proy)
    u = {k: v for c in rub["criterios"].values() for k, v in c.items() if k != "nombre"}
    plan = critico.plan_de_html((proy / "index.html").read_text(encoding="utf-8"))
    return critico.revisar_ritmo(
        rr, words, critico.ventanas(plan), u, plan.get("golpes") or []
    )


GANCHO_RX = re.compile(r"^gancho: clip '([^']+)' luma")


def _gancho_claro(proy: Path, sb: dict, words: list[dict], malo: str) -> str | None:
    """E10: a dark clip in the hook -> the brightest reviewed (`visto`) clip of this storyboard whose raw
    luma clears puertas.GANCHO_CLIP_LUMA_MIN, in the hook scenes only. Nothing measured bright: Claude."""
    try:
        p = construir.plan(copy.deepcopy(sb), words)
    except (anclas.AnclaError, KeyError, ValueError, TypeError, IndexError):
        return None
    vistos = [
        c
        for c, v in (sb.get("clips") or {}).items()
        if v.get("visto") is True and c != malo
    ]
    lu = construir.lumas_clips(proy, sb, vistos)
    claros = [c for c in lu if lu[c] >= puertas.GANCHO_CLIP_LUMA_MIN]
    if not claros:
        return None
    nuevo = max(claros, key=lu.get)
    n = 0
    for k, s in enumerate(p["escenas"]):
        if s["t0"] >= puertas.GANCHO_S:
            continue
        e = sb["escenas"][k]
        for o in (e, e.get("fondo")):
            if isinstance(o, dict) and o.get("clip") == malo:
                o["clip"], n = nuevo, n + 1
    return f"gancho: clip '{malo}' -> '{nuevo}' (luma {lu[nuevo]:g})" if n else None


def arreglar(
    proy: Path,
    fallidas: dict[str, str],
    informe: dict | None = None,
    bloquean: tuple[str, ...] = ("alta",),
) -> tuple[list[str], list[str], bool]:
    """One --auto round over producir's failed gates ({name: full detail}) and the critic's last
    round. Writes the storyboard when something changed. Returns (fixed, pending, re-synth voice)."""
    ruta = proy / "storyboard.json"
    original = ruta.read_text(encoding="utf-8")
    sb = json.loads(original)
    words = json.loads((proy / "assets" / "words.json").read_text(encoding="utf-8"))
    hechos, pendientes, voz = [], [], False
    for nombre, detalle in fallidas.items():
        if nombre in ("storyboard", "social"):
            errores = [
                e.strip()
                for e in re.findall(r"^\s+- (.+)$", detalle, re.MULTILINE) or [detalle]
            ]
            gancho = [e for e in errores if GANCHO_RX.match(e)]
            sb, h, pend = arreglar_storyboard(
                sb, words, [e for e in errores if e not in gancho]
            )
            for e in gancho:
                r = _gancho_claro(proy, sb, words, GANCHO_RX.match(e).group(1))
                (h if r else pend).append(r or e)
        elif nombre == "contraste":
            sb, h, pend = _aplicar_parches(
                sb, fallos_contraste(proy, sb, detalle), proy
            )
            pend = pend or ([] if h else [f"contraste: {detalle.strip()}"])
        elif nombre == "ritmo":
            sb, h, pend = _aplicar_parches(sb, fallos_ritmo(proy, words, detalle))
            pend = pend or ([] if h else [f"ritmo: {detalle.strip()}"])
        else:
            h, pend = [], [f"{nombre}: {detalle.strip()}"]
        hechos += h
        pendientes += pend
    if informe:
        for f in informe["rondas"][-1]["fallos"]:
            if f["severidad"] not in bloquean:
                continue
            if f.get("parche"):
                sb, h, pend = _aplicar_parches(sb, [f], proy)
                hechos, pendientes = hechos + h, pendientes + pend
            elif (
                f["criterio"] in ("V1", "A1")
                and (
                    " dentro de frase " in f["detalle"]
                    or "re-sintetiza" in f["detalle"]
                )
            ):  # since the 9-dec triage only the `alta` broken take / misread word gets here
                voz = True  # the critic's own advice: re-synthesise, not the storyboard
                pendientes.append(
                    critico.linea(f)
                )  # still failing until a re-run measures it
            else:
                pendientes.append(critico.linea(f))
    if hechos:
        ruta.write_text(critico.volcar(sb, original), encoding="utf-8")
    return hechos, pendientes, voz
