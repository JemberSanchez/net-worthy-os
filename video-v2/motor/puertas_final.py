"""Gates over the final MP4 that the plan cannot see: audio against the script, frames, rendered text boxes,
voice lost in the mix, pauses in the middle of a clause. Called once from critico.revisar; every failure comes
back with its second. Measured costs and per-video results: docs/CERO-ERRORES.md. All PROVISIONAL."""

from __future__ import annotations

import re
from pathlib import Path

import medir_cuadros as mc
import medir_guion_audio as mga
import medir_texto

MARCA = "Net Worthy"  # #brand in plantilla.tpl, on every frame
PUNTUACION = re.compile(r"[,:;—–\-.?!][\"')\]]*$")


def revisar_audio(
    sb: dict, mp4: Path, voz: Path, rm: dict | None, vs, u: dict, fallo, escena_en
) -> list[dict]:
    """Whisper also slips on correct audio, so a difference only blocks when a second measure agrees: the clean
    voice says it too (wrong take, A1), or the voice is under the background right there (masked, M1)."""
    guion = " ".join(g["texto"] for g in sb["guion"])
    res = mga.comparar(guion, mga.transcribir(mp4))
    out = []
    if not res["grave"] and not res["leve"]:
        return out
    limpia = mga.comparar(guion, mga.transcribir(voz))
    en_voz = {(d["guion"], d["oido"]) for d in limpia["grave"]} | {
        d["guion"] for d in limpia["grave"]
    }
    ventanas = (rm or {}).get("ventanas") or []
    lim = u["voz_sobre_fondo_db"]

    def db_en(t: float) -> float | None:
        c = [w["db"] for w in ventanas if w["t"] - 0.5 <= t < w["t"] + 0.5]
        return min(c) if c else None

    for d in res["grave"]:
        db = db_en(d["t"])
        if d["guion"] in en_voz or (d["guion"], d["oido"]) in en_voz:
            out.append(
                fallo(
                    "A1",
                    "alta",
                    f'la voz dice "{d["oido"]}" donde el guion dice "{d["guion"]}" (también en la voz limpia): re-sintetiza',
                    t=d["t"],
                    escena=escena_en(d["t"], vs),
                    evidencia="tools/medir_guion_audio.py",
                )
            )
        elif db is not None and db < lim:
            out.append(
                fallo(
                    "M1",
                    "alta",
                    f'no se oye "{d["guion"]}" en la mezcla ({db} dB < {lim}) y en la voz limpia sí',
                    t=d["t"],
                    escena=escena_en(d["t"], vs),
                    evidencia="tools/medir_guion_audio.py + tools/medir_mezcla.py",
                )
            )
        else:
            out.append(_a_escuchar(d, vs, fallo, escena_en))
    claros = {d["guion"] for d in limpia["leve"]}
    en_limpia = [x["t"] for x in limpia["leve"] + limpia["grave"]]
    for d in res["leve"]:
        db = db_en(d["t"])
        if not d["guion"] and not any(abs(t - d["t"]) <= 0.5 for t in en_limpia):
            # an extra word only the mix hears is Whisper, not the take: 2 of 2 verified false
            # (stefan-mandel "that", grace-groner "device"); with the clean voice agreeing it stays `media`
            out.append(_a_escuchar(d, vs, fallo, escena_en, "baja"))
            continue
        if not d["oido"] and d["guion"] not in claros and db is not None and db < lim:
            out.append(
                fallo(
                    "M1",
                    "alta",
                    f'se pierde "{d["guion"]}" en la mezcla ({db} dB < {lim}) y en la voz limpia se oye',
                    t=d["t"],
                    escena=escena_en(d["t"], vs),
                    evidencia="tools/medir_guion_audio.py + tools/medir_mezcla.py",
                )
            )
        else:
            out.append(_a_escuchar(d, vs, fallo, escena_en))
    return out


def _a_escuchar(d: dict, vs, fallo, escena_en, severidad: str = "media") -> dict:
    return fallo(
        "A1",
        severidad,
        f'escuchar: guion "{d["guion"]}", transcrito "{d["oido"]}" (una sola medida, puede ser error del reconocedor)',
        t=d["t"],
        escena=escena_en(d["t"], vs),
        evidencia="tools/medir_guion_audio.py",
    )


def pausas_sin_puntuacion(rv: dict, vs, u: dict, fallo, escena_en) -> list[dict]:
    """A pause after a comma is how Kokoro reads a comma (p90 0.48 s in 11 videos); with no punctuation the p99 is
    0.15 s, so a gap there is a broken take. Same limit as V1: the comma case stays `media` and does not block."""
    out = []
    for p in rv["pausas"]:
        if (
            p["tipo"] == "dentro"
            and p["dur"] > u["pausa_dentro_s"]
            and not PUNTUACION.search(p["tras"])
        ):
            out.append(
                fallo(
                    "V1",
                    "alta",
                    f'silencio de {p["dur"]}s sin puntuación tras "{p["tras"]}": toma rota, re-sintetiza',
                    t=p["t"],
                    t_fin=p["t"] + p["dur"],
                    escena=escena_en(p["t"], vs),
                )
            )
    return out


def revisar_cuadros(
    fr, frames: list[dict], vs, u: dict, fallo, escena_en
) -> list[dict]:
    """Black, frozen, flat and dark frames. Flat only counts if the OCR finds no text during it."""
    out = []
    for x in mc.negros(fr, u):
        out.append(
            fallo(
                "C1",
                "alta",
                "cuadros en negro",
                t=x["t"],
                t_fin=x["t_fin"],
                escena=escena_en(x["t"], vs),
            )
        )
    for x in mc.congelados(fr, u):
        out.append(
            fallo(
                "C1",
                "alta",
                "imagen congelada",
                t=x["t"],
                t_fin=x["t_fin"],
                escena=escena_en(x["t"], vs),
            )
        )
    g = mc.gancho(fr, u)
    if g["luma"] < u["gancho_luma_min"] or g["contraste"] < u["gancho_contraste_min"]:
        out.append(
            fallo(
                "C1",
                "alta",
                f"gancho oscuro o plano: luma {g['luma']} (mín. {u['gancho_luma_min']}), "
                f"contraste {g['contraste']} (mín. {u['gancho_contraste_min']})",
                t=0,
                escena=0,
            )
        )
    b = mc.banda_vacia(fr, u)
    if b:
        out.append(
            fallo(
                "C1",
                "alta",
                f"franja vacía {b['lado']} en el {b['pct']} % del vídeo: la maqueta se ha descolocado",
                t=0,
            )
        )
    for x in mc.planos(fr, u):
        if all(mc.sin_texto(f, u) for f in frames if x["t"] <= f["t"] <= x["t_fin"]):
            out.append(
                fallo(
                    "C1",
                    "alta",
                    "pantalla vacía en el MP4: sin texto y sin imagen visible",
                    t=x["t"],
                    t_fin=x["t_fin"],
                    escena=escena_en(x["t"], vs),
                )
            )
    return out


def revisar_apertura(m: dict, u: dict, fallo, sev: str = "alta") -> list[dict]:
    """The first 3 s against the niche's FLOPS (luma, colour, first-second motion, a cut): under that floor the
    thumb does not stop. Our 14 published measured 0/14 over it (docs/INVESTIGACION-VISTAS-MASIVAS.md 2.4).
    `sev` "media" for Shorts built before it (puertas.ANTES_DE_APERTURA): they warn, never block."""
    import medir_apertura

    b = medir_apertura.bajo_suelo(m, u)
    if not b:
        return []
    return [
        fallo(
            "G3",
            sev,
            "apertura bajo el suelo del nicho: "
            + ", ".join(f"{k} {v} (mín. {lim})" for k, v, lim in b),
            t=0,
            t_fin=medir_apertura.CORTES_HASTA_S,
            escena=0,
            evidencia="tools/medir_apertura.py",
        )
    ]


def revisar_cajas(
    frames: list[dict],
    diseno: list[dict],
    plan: dict,
    vs,
    u: dict,
    fallo,
    escena_en,
) -> list[dict]:
    """Rendered text boxes: designed text on designed text, against the frame edge, captions over a document."""
    es = lambda texto, t: medir_texto.es_disenado(texto, t, diseno)
    out = []
    for c in mc.colisiones(frames, es, u):
        out.append(
            fallo(
                "C2",
                "alta",
                f'"{c["a"]}" y "{c["b"]}" se pisan en pantalla',
                t=c["t"],
                t_fin=c["t_fin"],
                escena=escena_en(c["t"], vs),
                evidencia="OCR, cajas de texto reales",
            )
        )
    for c in mc.cortados(frames, es, u):
        out.append(
            fallo(
                "C2",
                "baja",  # a warning, never a re-render: 0 of 5 measured hits were designed text cut (stefan-mandel, 3-dec)
                f'"{c["texto"]}" toca el borde según el OCR: mira si está cortado (OCR infla las cajas o lee el documento recortado por el zoom; 0 de 5 avisos medidos eran un rótulo cortado)',
                t=c["t"],
                t_fin=c["t_fin"],
                escena=escena_en(c["t"], vs),
                evidencia="OCR, cajas de texto reales",
            )
        )
    return out + sobre_documento(frames, diseno, plan, vs, u, fallo, escena_en)


def sobre_documento(
    frames: list[dict], diseno: list[dict], plan: dict, vs, u: dict, fallo, escena_en
) -> list[dict]:
    """In jesse-livermore this named the NYT headline as the caption and the brand as the document: the document's
    own phrase counted as design and the brand did not. Same test, both the right way round."""
    puesto = [d for d in diseno if not d.get("doc")] + [{"texto": MARCA}]
    es = lambda texto, t: medir_texto.es_disenado(texto, t, puesto)
    out = []
    for pr in plan.get("pruebas") or []:
        for c in mc.subtitulo_sobre_documento(
            [f for f in frames if pr["t0"] <= f["t"] < pr["t1"]], es, u
        ):
            out.append(
                fallo(
                    "C2",
                    "alta",
                    f'"{c["a"]}" encima del texto del documento "{c["b"]}"',
                    t=c["t"],
                    t_fin=c["t_fin"],
                    escena=escena_en(c["t"], vs),
                    evidencia="OCR, cajas de texto reales",
                )
            )
    return out
