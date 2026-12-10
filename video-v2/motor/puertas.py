"""Plan-level gates for what the older gates let through (first average-401k, 6-nov-2026): voice with no
text on screen, mispronounced finance terms, empty screens, text that vanishes, colliding captions.
All are pure functions over the storyboard or the plan, and return one error per defect."""

from __future__ import annotations

import itertools
import json
import re
import subprocess
from pathlib import Path

import trazabilidad

_U = json.loads((Path(__file__).parent / "rubrica.json").read_text(encoding="utf-8"))[
    "criterios"
]["E1"]

# Published before these gates: re-rendering them must keep working. Closed list, never add to it.
ANTERIORES = frozenset(
    {
        "aws-profit",
        "binance-heist",
        "fed-vs-card",
        "gdp-annualized",
        "grace-groner",
        "housing-turn",
        "interest-outran-defense",
        "interest-vs-defense",
        "midterm-rally",
        "poc-read-janitor",
        "read-janitor",
        "ronald-wayne",
        "saving-rate",
    }
)

# Past these gates but finished before clip sheets existed: only `clips_sin_ver` skips them. Closed list too.
ANTES_DE_VISTO = frozenset({"average-401k", "jesse-livermore"})
# Built before the cover scene (palanca A, 9-dic): only `sin_portada` skips them. Closed list, never add to it.
ANTES_DE_PORTADA = frozenset(
    {
        "anne-scheiber",
        "average-401k",
        "aws-profit",
        "berkshire-1999",
        "binance-heist",
        "bitcoin-quantum",
        "buffett-1942",
        "buffett-deficit",
        "buffett-wife",
        "fed-vs-card",
        "gdp-annualized",
        "grace-groner",
        "hetty-green",
        "holiday-debt",
        "hot-inflation",
        "housing-turn",
        "huang-exit",
        "huang-exit-largo",
        "huang-resigns",
        "interest-outran-defense",
        "interest-vs-defense",
        "james-howells",
        "jesse-livermore",
        "midterm-rally",
        "newton-bubble",
        "nvidia-weight",
        "oseola-mccarty",
        "read-janitor",
        "ronald-wayne",
        "saving-rate",
        "strategy-underwater",
    }
)
# Every `ref` built before the opening floor (G3, 9-dic): their pages stay byte-identical (cover cap, opening
# grade, toned cover) and G3 only warns on them. By `ref`, not folder: plan() never sees the folder.
# Closed list, never add to it.
ANTES_DE_APERTURA = frozenset(
    {
        "anne-scheiber",
        "average-401k",
        "aws-profit",
        "berkshire-1999",
        "binance-heist",
        "bitcoin-quantum",
        "buffett-1942",
        "buffett-deficit",
        "buffett-wife",
        "fed-vs-card",
        "gdp-annualized",
        "grace-groner-secretary-v2-2026-09",
        "hetty-green",
        "holiday-debt",
        "hot-inflation",
        "housing-turn",
        "huang-exit",
        "huang-exit-largo",
        "huang-resigns",
        "interest-outran-defense",
        "interest-vs-defense",
        "james-howells",
        "jesse-livermore",
        "laszlo-pizza",
        "leeson-1",
        "leeson-2",
        "midterm-rally",
        "newton-bubble",
        "nvidia-weight",
        "oseola-mccarty",
        "ronald-read-janitor-v2-2026-09",
        "ronald-wayne",
        "saving-rate",
        "stefan-mandel",
        "strategy-underwater",
        "sylvia-bloom",
        "volcker-cut",
    }
)


def apertura_nueva(sb: dict) -> bool:
    """New Short: opening built to the niche floor (construir.PORTADA_MAX_S, APERTURA_S) and G3 blocks."""
    return sb.get("ref") not in ANTES_DE_APERTURA and sb.get("tipo_video") != "largo"


# Kokoro's G2P (misaki) reads the digits as a plain number, measured 6-nov: "401k" -> fˈɔɹ hˈʌndɹəd wˈʌn kˈA.
# shortcut: closed list of measured terms, add one when the G2P is measured to misread it
PRONUNCIACION = (
    (re.compile(r"\b401\s?\(?k\b\)?", re.IGNORECASE), "four-oh-one-k"),
    (re.compile(r"\b403\s?\(?b\b\)?", re.IGNORECASE), "four-oh-three-b"),
    (re.compile(r"\b457\s?\(?b\b\)?", re.IGNORECASE), "four-fifty-seven-b"),
    (re.compile(r"(?<![$\d])\b529 plan", re.IGNORECASE), "five twenty-nine plan"),
)
TIPOS_CON_FONDO = ("titulo", "cta", "revelacion")

# Storyboards written before the scene-mix gate (11-nov): re-rendering them must keep working. Closed list.
ANTES_DE_VARIEDAD = frozenset(
    {
        "average-401k",
        "buffett-deficit",
        "holiday-debt",
        "jesse-livermore",
        "newton-bubble",
        "nvidia-weight",
    }
)
# PROVISIONAL, set by eye (user complaint 11-nov: every video looks like the same pattern). Measured that
# day: `foto` + `titulo` were 87 % of 223 scenes and no video was under 76 %. Not shown to raise views.
PAR_MAX = 0.70
TIPOS_MIN = 4


def pronunciacion(sb: dict) -> list[str]:
    return [
        f'guion {f.get("id", k)}: "{m.group(0)}" suena mal en la voz: escribe "{bien}"'
        for k, f in enumerate(sb.get("guion") or [])
        for mal, bien in PRONUNCIACION
        for m in mal.finditer(f.get("texto", ""))
    ]


def voz_sin_subtitulo(p: dict) -> list[str]:
    """`limpio` hides the captions (motor.js), and outside `subtitulos` only the scene's own text is left."""
    c0, c1 = p["subtitulos"]
    mudos: dict[int, list[dict]] = {}
    for i, w in enumerate(p["words"]):
        medio = (w["start"] + w["end"]) / 2
        for k, s in enumerate(p["escenas"]):
            if s["t0"] <= medio < s["t1"]:
                if s.get("limpio") or (not c0 <= i <= c1 and not s["texto_visible"]):
                    mudos.setdefault(k, []).append(w)
                break
    return [
        f"escena {k}: voz sin subtítulo {ws[0]['start']:.1f}-{ws[-1]['end']:.1f}s "
        f'("{" ".join(w["text"] for w in ws)[:40]}"): quita `limpio` o añade texto'
        for k, ws in mudos.items()
    ]


def _textos(s: dict) -> list[tuple[str, float, float]]:
    """Every designed text of a scene as (text, enters, leaves), whatever the scene type calls it."""
    out = []

    def caminar(o):
        if isinstance(o, dict):
            if o.get("texto") and isinstance(o["texto"], str):
                en = o.get("en")
                en = en if isinstance(en, (int, float)) else s["t0"]
                hasta = o.get("hasta")
                hasta = hasta if isinstance(hasta, (int, float)) else s["t1"]
                out.append((o["texto"], en, min(hasta, s["t1"])))
            for v in o.values():
                caminar(v)
        elif isinstance(o, list):
            for v in o:
                caminar(v)

    caminar(s)
    return out


def pantalla_vacia(p: dict) -> list[str]:
    """A title card lives on its text: until it enters there is a faint background (or nothing)."""
    out = []
    for k, s in enumerate(p["escenas"]):
        f = s.get("fondo")
        nitido = isinstance(f, dict) and f.get("opacidad", 0) > _U["fondo_tenue_max"]
        textos = _textos(s)
        if s["tipo"] not in TIPOS_CON_FONDO or nitido or not textos:
            continue
        vacia = min(t[1] for t in textos) - s["t0"]
        if vacia > _U["vacia_max_s"]:
            out.append(
                f"escena {k} ({s['tipo']}): pantalla vacía {vacia:.1f}s desde {s['t0']:.1f}s "
                f"(> {_U['vacia_max_s']}): adelanta el primer texto"
            )
    return out


# Raw clip luma under which the hook comes out dark (E1 in errores.json). Measured 18-nov on 9 hooks: the final
# hook keeps 0.38-0.68 (median 0.5) of the raw clip's luma; failed hooks had clips of 16.5 and 50 (hook 8.2, 24.2),
# passed ones 76-171 (hook >= 41). gancho_luma_min 30 / 0.5 = 60. PROVISIONAL (n = 9).
GANCHO_CLIP_LUMA_MIN = 60
GANCHO_S = json.loads(
    (Path(__file__).parent / "rubrica.json").read_text(encoding="utf-8")
)["criterios"]["C1"]["gancho_s"]


def gancho_clip_oscuro(p: dict, lumas: dict[str, float], gancho_s: float) -> list[str]:
    """A clip on screen in the first `gancho_s` seconds too dark for the hook: caught before the render."""
    malos = {
        f["clip"]: lumas[f["clip"]]
        for f in p.get("fotos") or []
        if f.get("clip") in lumas
        and f["t0"] < gancho_s
        and lumas[f["clip"]] < GANCHO_CLIP_LUMA_MIN
    }
    return [
        f"gancho: clip '{c}' luma {lu:g} (mín. {GANCHO_CLIP_LUMA_MIN}) en los primeros {gancho_s:g} s: "
        "el gancho saldrá oscuro, pon un clip más claro"
        for c, lu in malos.items()
    ]


def texto_breve(p: dict) -> list[str]:
    return [
        f'escena {k}: "{txt}" se ve solo {fin - en:.2f}s desde {en:.1f}s (< {_U["texto_min_s"]}): '
        "retrasa el corte o adelanta el texto"
        for k, s in enumerate(p["escenas"])
        for txt, en, fin in _textos(s)
        if fin - en < _U["texto_min_s"]
    ]


def rotulos_solapados(p: dict) -> list[str]:
    """Captions are absolute at the scene's `pos` (plantilla.tpl): same height + same time = on top of each other."""
    out = []
    for k, s in enumerate(p["escenas"]):
        for a, b in itertools.combinations(s.get("rotulos") or [], 2):
            fin_a, fin_b = a.get("hasta", s["t1"]), b.get("hasta", s["t1"])
            if a.get("top") == b.get("top") and max(a["en"], b["en"]) < min(
                fin_a, fin_b
            ):
                out.append(
                    f'escena {k}: "{a["texto"]}" y "{b["texto"]}" se solapan '
                    f"(misma altura desde {max(a['en'], b['en']):.1f}s): un solo rótulo, `hasta` o `top`"
                )
    return out


ANCHO_UTIL = (
    1080 - 2 * 72
)  # the motor's side margin (#aviso, #avisofin, editorial titles)


def contador_ancho(sb: dict) -> list[str]:
    """A contador3d wider than the frame: .money is Anton 172 px (plantilla) and motor.js writes the prefix plus
    the value with thousands separators. huang-exit: "$70,000,000,000" is 1137 px, seen only on the contact sheet."""
    from PIL import ImageFont

    fuente = ImageFont.truetype(
        str(Path(__file__).resolve().parent / "assets" / "fonts" / "anton.woff2"), 172
    )
    out = []
    for k, e in enumerate(sb.get("escenas") or []):
        if e.get("tipo") != "contador3d" or not isinstance(
            e.get("valor"), (int, float)
        ):
            continue
        t = f"{e.get('prefijo', '$')}{round(e['valor']):,}"
        if (w := fuente.getlength(t)) > ANCHO_UTIL:
            out.append(
                f'escena {k}: el contador "{t}" mide {w:.0f}px (> {ANCHO_UTIL}): pon el valor en millones/miles de '
                'millones ("valor": 70) y la unidad en `pill` ("billion"), con el dato así en `cifras`'
            )
    return out


def contador_adelantado(p: dict) -> list[str]:
    """A counter that runs before the voice says the figure spoils it: first average-401k started 0.69 s early
    (corrected: 0.09 s). A figure the voice never says has nothing to be early for: `sin_fuente` still sees it."""
    out = []
    ws = p["words"]
    for k, s in enumerate(p["escenas"]):
        fl = s.get("flujo") or {}
        cuentas = []
        if s["tipo"] == "contador3d":
            cuentas.append((s["t0"] + 0.05, s["valor"]))
        if s.get("contador"):
            cuentas.append((s["contador"]["en"], s["contador"]["valor"]))
        if fl.get("contador"):
            cuentas.append((fl["en"] + 0.5, fl["contador"]["valor"]))
        for ini, valor in cuentas:
            voz = _voz_dice(ws, valor, s["t0"] - _U["contador_ventana_s"])
            if voz is not None and voz - ini > _U["contador_antes_max_s"]:
                out.append(
                    f"escena {k}: el contador de {valor:,} arranca {voz - ini:.2f}s antes de que la voz diga la cifra "
                    f"(> {_U['contador_antes_max_s']}): ancla el contador a la cifra"
                )
    return out


def _voz_dice(ws: list[dict], valor: float, desde: float) -> float | None:
    """Second the voice starts saying `valor`, at the precision it says it."""
    for i, w in enumerate(ws):
        if w["start"] < desde:
            continue
        for j in range(i + 1, min(i + 9, len(ws)) + 1):
            frase = " ".join(x["text"].strip(".,?!") for x in ws[i:j])
            r = trazabilidad.de_palabras(frase) + trazabilidad.de_digitos(frase)
            if (
                len(r) == 1
                and frase.lower().startswith(r[0]["texto"].split()[0])
                and trazabilidad.casa(r[0], [valor])
            ):
                return w["start"]
    return None


def prueba_breve(sb: dict, p: dict) -> list[str]:
    """A document only proves something if it can be read: entry + the highlighted phrase at 3 words/s."""
    out = []
    pruebas = {x.get("img"): x for x in sb.get("pruebas") or []}
    for pr in p.get("pruebas") or []:
        n = len(str(pruebas.get(pr.get("img"), {}).get("texto") or "").split())
        minimo = _U["prueba_entrada_s"] + n / _U["prueba_palabras_s"]
        if pr["t1"] - pr["t0"] < minimo:
            out.append(
                f"prueba {pr.get('img')}: se ve {pr['t1'] - pr['t0']:.2f}s desde {pr['t0']:.1f}s y su frase de {n} palabras "
                f"pide {minimo:.2f}s: alarga `hasta`"
            )
    return out


_FORMAS_HABLADAS = tuple(
    re.compile(
        re.escape(b).replace(r"\ ", "[ -]").replace(r"\-", "[ -]"), re.IGNORECASE
    )
    for _, b in PRONUNCIACION
)


def forma_hablada_escrita(sb: dict, p: dict | None = None) -> list[str]:
    """What is respelled for the voice must never be read: "four-oh-one-k" on screen or in a caption."""
    textos = [(d, t) for d, t in trazabilidad._textos_pantalla(sb)] + list(
        _textos_publicacion(sb).items()
    )
    if p:
        c0, c1 = p["subtitulos"]
        textos.append(
            ("subtítulos", " ".join(w["text"] for w in p["words"][c0 : c1 + 1]))
        )
    return [
        f'{d}: "{m.group(0)}" es la forma para la voz; escrito va "401(k)" o similar'
        for d, t in textos
        for f in _FORMAS_HABLADAS
        for m in f.finditer(t)
    ]


def _textos_publicacion(sb: dict) -> dict[str, str]:
    pub, so = sb.get("publicacion") or {}, sb.get("social") or {}
    out = {
        "título": pub.get("titulo") or "",
        "descripción": pub.get("descripcion") or "",
        "caption": so.get("caption") or "",
    }
    for k, d in enumerate(so.get("carrusel") or []):
        for c in ("kicker", "titulo", "texto"):
            out[f"carrusel {k + 1} {c}"] = d.get(c) or ""
    return {k: v for k, v in out.items() if v}


def publicacion(sb: dict) -> list[str]:
    """Written figures out of `cifras`."""
    if not sb.get("publicacion") and not sb.get("social"):
        return []
    return trazabilidad.sin_fuente_publicacion(sb, _textos_publicacion(sb))


def historia_corte(sb: dict, words: list[dict]) -> list[str]:
    """The story is the hook cut at `hasta`: 14 s max (social.py). It must end on a finished sentence."""
    h = (sb.get("social") or {}).get("historia") or {}
    if not h.get("hasta"):
        return []
    import anclas

    try:
        t = anclas.t(words, h["hasta"])
    except anclas.AnclaError as e:
        return [f"historia: `hasta`: {e}"]
    previas = [w for w in words if w["end"] <= t + 0.01]
    ult = previas[-1]["text"] if previas else ""
    if t + 0.35 > 14.0:
        return [
            f"historia: `hasta` en {t:.1f}s se corta a 14 s en medio de una frase: elige una frase anterior"
        ]
    if not re.search(r"[.?!][\"')\]]*$", ult):
        return [
            f'historia: el corte en {t:.1f}s cae tras "{ult}", sin terminar la frase: ancla al final de una frase'
        ]
    return []


def g2p_dudosas(sb: dict, python: Path, script: Path) -> list[str]:
    """Before synthesis, in the Kokoro venv: words its lexicon does not know (espeak guesses them) and acronyms
    read as a word ("AWS" -> "oz", published that way in aws-profit). `pronuncia_ok`: heard and accepted."""
    texto = " ".join(g["texto"] for g in sb.get("guion") or [])
    r = subprocess.run(
        [str(python), str(script)],
        input=texto.encode("utf-8"),
        capture_output=True,
        check=False,
    )
    if r.returncode:
        return [f"g2p no midió ({r.stderr.decode('utf-8', 'replace')[-200:]})"]
    return filtrar_g2p(
        json.loads(r.stdout.decode("utf-8").splitlines()[-1]),
        sb.get("pronuncia_ok") or [],
    )


def filtrar_g2p(d: dict, aceptadas: list[str]) -> list[str]:
    out = [
        f'"{w}" no está en el léxico de Kokoro y espeak adivina /{f}/: escríbela como suena o escúchala y añádela a `pronuncia_ok`'
        for w, f in d["desconocidas"].items()
        if w not in aceptadas
    ]
    # a spelled acronym stresses every letter ("IOU" 3 marks); fewer marks = read as a word
    out += [
        f'"{w}" se lee como palabra /{f}/, no letra a letra: escribe "A-W-S" o similar, o añádela a `pronuncia_ok`'
        for w, f in d["siglas"].items()
        if w not in aceptadas and f.count("ˈ") + f.count("ˌ") < len(w)
    ]
    return out


def tema_valido(sb: dict) -> list[str]:
    """`tema` is a CSS class, not the topic: "average 401(k) vs median" shifted every frame down 300 px on the
    published average-401k. `cine` only exists on top of `editorial` (plantilla.tpl)."""
    t = sb.get("tema")
    if t not in (None, "", "claro", "editorial"):
        return [
            f"`tema` {t!r} no existe (claro, editorial): el asunto del vídeo no va ahí, descoloca toda la maqueta"
        ]
    if sb.get("aspecto") == "cine" and t != "editorial":
        return ['`aspecto: cine` necesita `tema: "editorial"`']
    return []


def variedad_escenas(sb: dict) -> list[str]:
    """Clip + big text, clip + big text: the pattern that makes every video look machine-made."""
    if sb.get("ref") in ANTES_DE_VARIEDAD:
        return []
    tipos = [e.get("tipo") for e in sb.get("escenas") or []]
    if not tipos:
        return []
    par = sum(t in ("foto", "titulo") for t in tipos) / len(tipos)
    out = []
    if par > PAR_MAX:
        out.append(
            f"variedad: `foto` + `titulo` son el {par:.0%} de las escenas (≤{PAR_MAX:.0%}): cambia alguna por"
            " `grafica`, `puntos`, `lista`, `anios`, `revelacion` o `contador3d` donde haya un dato real"
        )
    if len(set(tipos)) < TIPOS_MIN:
        out.append(
            f"variedad: {len(set(tipos))} tipos de escena distintos (≥{TIPOS_MIN})"
        )
    return out


def clips_sin_ver(sb: dict, proy: Path) -> list[str]:
    """Polish banknotes and a crypto chart in jesse-livermore: clips picked from their description. The sheet is
    deleted when the source changes (broll.purgar_cambiados), so an old `visto` does not cover a new clip."""
    if proy.name in ANTES_DE_VISTO:
        return []
    out = []
    for n, v in (sb.get("clips") or {}).items():
        if v.get("visto") is not True:
            out.append(
                f'clips.{n}: sin ver. Corre `python tools/broll.py lote <proyecto>`, mira su hoja y su texto, y pon `"visto": true`'
            )
        elif not (proy / "assets" / "clips" / f"{n}.hoja.jpg").exists():
            out.append(
                f"clips.{n}: `visto` sin hoja (origen cambiado o sin bajar). Corre `python tools/broll.py lote <proyecto>` y mírala"
            )
    return out


def pide_portada(sb: dict, proy: Path) -> bool:
    return proy.name not in ANTES_DE_PORTADA and sb.get("tipo_video") != "largo"


def sin_portada(sb: dict, proy: Path) -> list[str]:
    """Frame 0 decides the scroll: 29 published Shorts opened dark, empty and still ("se quedaron" median 0.36).
    docs/DECISIONES-INVESTIGADAS.md (2-dic): real face close up + one figure. Shorts only."""
    if (
        not pide_portada(sb, proy)
        or (sb.get("escenas") or [{}])[0].get("tipo") == "portada"
    ):
        return []
    return [
        'escena 0: tiene que ser `portada` ({"tipo": "portada", "en": "0", "img": <cara real>, "cifra": {"texto": ...}})'
    ]


def apertura_sin_metraje(sb: dict, proy: Path) -> list[str]:
    """Scene 1 takes the cut inside the first second (construir.PORTADA_MAX_S): real footage in action, in
    colour. A still or a title card there left 0/14 published Shorts over the niche's opening floor (G3)."""
    esc = sb.get("escenas") or []
    if not (pide_portada(sb, proy) and apertura_nueva(sb)) or len(esc) < 2:
        return []
    e1 = esc[1]
    clip = (sb.get("clips") or {}).get(e1.get("clip")) or {}
    if e1.get("tipo") == "foto" and clip and not clip.get("duotono"):
        return []
    return [
        "escena 1: tiene que ser `foto` con `clip` (metraje real de una persona u objeto en acción, en color, sin "
        + 'duotono): `python tools/broll.py buscar pexels "<consulta>"`'
    ]


def portada_sola(p: dict) -> list[str]:
    """The figure is the only text on the cover: no caption over it."""
    e0, ws = p["escenas"][0], p["words"]
    sub = p.get("subtitulos") or [0, len(ws) - 1]
    if e0["tipo"] != "portada" or not ws or ws[sub[0]]["start"] >= e0["t1"] - 0.05:
        return []
    w = ws[sub[0]]
    return [
        f'subtítulos sobre la portada (desde "{w["text"]}", {w["start"]:.2f}s < {e0["t1"]:.2f}s): empiézalos en la frase siguiente'
    ]


def errores(sb: dict, p: dict) -> list[str]:
    if sb.get("ref") in ANTERIORES:
        return []
    return (
        tema_valido(sb)
        + variedad_escenas(sb)
        + pronunciacion(sb)
        + voz_sin_subtitulo(p)
        + portada_sola(p)
        + pantalla_vacia(p)
        + texto_breve(p)
        + rotulos_solapados(p)
        + contador_adelantado(p)
        + contador_ancho(sb)
        + prueba_breve(sb, p)
        + forma_hablada_escrita(sb, p)
        + publicacion(sb)
        + historia_corte(sb, p["words"])
        + trazabilidad.sin_fuente(sb)
    )
