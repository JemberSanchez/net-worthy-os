"""The umbrella series (follow engine): every new Short is an episode of SERIE.

    python video-v2/motor/serie.py video-v2/<proy> [video-v2/<proy2> ...]   # publish plan (dry run)

Episode, part and alternation come from the series storyboards already in video-v2/ (published or
produced and waiting), never typed by hand: guionista.py writes `serie` into the storyboard once.
Alternation for measurement: a story in 2 parts, then one in one piece, then 2 parts... A Part 1
without its Part 2 makes the next project that Part 2 ("Part 2 tomorrow" is a promise), unless that
project is a bank topic (mecanismos.json/personajes.json): then it is a one-piece episode.
`omega.cli publicar` checks the number against what is actually published (production_video).
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

SERIE = "The Money Files"  # chosen by the user 9-dec-2026, same on YouTube, Facebook, Instagram
PALABRAS_POR_S = 3.1  # same measure as guionista.PALABRAS_POR_S (Kokoro am_adam)
CTA_MAX = int(3 * PALABRAS_POR_S)  # Part 1 follow CTA and closing question: <= 3 s
RECAP_MAX = int(2 * PALABRAS_POR_S)  # Part 2 opening recap: <= 2 s
AUXILIARES = {
    "would",
    "should",
    "could",
    "do",
    "did",
    "does",
    "is",
    "are",
    "was",
    "were",
    "will",
    "can",
    "have",
    "has",
    "had",
}


def leer_sb(proy: Path) -> dict:
    ruta = proy / "storyboard.json"
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}


def historial(raiz: Path, salvo: Path | None = None) -> list[tuple[str, dict]]:
    """[(folder, serie)] of SERIE storyboards under `raiz`, by (episode, part)."""
    out = []
    for f in raiz.glob("*/storyboard.json"):
        if salvo is not None and f.parent.resolve() == salvo.resolve():
            continue
        sr = json.loads(f.read_text(encoding="utf-8")).get("serie") or {}
        if sr.get("nombre") == SERIE and isinstance(sr.get("ep"), int):
            out.append((f.parent.name, sr))
    return sorted(out, key=lambda x: (x[1]["ep"], x[1].get("parte") or 0))


def _refs_de_banco(raiz: Path) -> set[str]:
    """Refs of the topic banks (mecanismos.json, personajes.json) under video-v2/."""
    refs: set[str] = set()
    for nombre in ("mecanismos.json", "personajes.json"):
        f = raiz / nombre
        if f.exists():
            refs |= {
                m["ref"]
                for m in json.loads(f.read_text(encoding="utf-8"))
                if isinstance(m, dict) and m.get("ref")
            }
    return refs


def siguiente(proy: Path) -> dict:
    """The `serie` of this project: the one it already has, else the next one (see module doc)."""
    propio = leer_sb(proy).get("serie") or {}
    if propio.get("nombre") == SERIE:
        return propio
    h = historial(proy.parent, salvo=proy)
    eps: dict[int, set] = {}
    for _, sr in h:
        eps.setdefault(sr["ep"], set()).add(sr.get("parte"))
    pendiente = [ep for ep, ps in eps.items() if 1 in ps and 2 not in ps]
    # a bank topic (mechanism/character, own ref) is its own story, never another one's Part 2
    if pendiente and proy.name not in _refs_de_banco(proy.parent):
        return {"nombre": SERIE, "ep": min(pendiente), "parte": 2, "partes": 2}
    ep = max(eps, default=0) + 1
    # the series opens with a 2-part story, then alternates; no second promise while a Part 2 is owed
    dos = not pendiente and (not h or not h[-1][1].get("partes"))
    return {"nombre": SERIE, "ep": ep, **({"parte": 1, "partes": 2} if dos else {})}


def otra_parte(proy: Path) -> Path | None:
    """The project with the other part of the same episode."""
    sr = leer_sb(proy).get("serie") or {}
    if not sr.get("parte"):
        return None
    for nombre, o in historial(proy.parent, salvo=proy):
        if o["ep"] == sr["ep"] and o.get("parte") == 3 - sr["parte"]:
            return proy.parent / nombre
    return None


def etiqueta(sr: dict) -> str:
    """'The Money Files #7' or 'The Money Files #7 · Part 1/2'."""
    parte = f" · Part {sr['parte']}/{sr['partes']}" if sr.get("parte") else ""
    return f"{sr['nombre']} #{sr['ep']}{parte}"


def chip(sr: dict) -> str:
    """On-screen chip in the brand area."""
    parte = f" · {sr['parte']}/{sr['partes']}" if sr.get("parte") else ""
    return f"{sr['nombre']} · EP {sr['ep']}{parte}"


def titulo(base: str, sr: dict | None, limite: int = 100) -> str:
    """YouTube title with the series suffix; the story title gives way, never the suffix."""
    if not sr:
        return base[:limite]
    suf = f" | {etiqueta(sr)}"
    if len(base) + len(suf) > limite:
        base = base[: limite - len(suf) - 1].rstrip() + "…"
    return base + suf


def cta_tipo(sr: dict | None) -> str | None:
    """production_dna.cta_type of a series Short: what its close asks for."""
    if not sr:
        return None
    return "follow_part2" if sr.get("parte") == 1 else "binary_question"


def adn(sr: dict | None) -> dict:
    """Series fields for adn.json / production_dna (empty outside the series)."""
    if not sr or sr.get("nombre") != SERIE:
        return {}
    return {
        "serie": sr["nombre"],
        "episodio": sr["ep"],
        "parte": sr.get("parte"),
        "cta_type": cta_tipo(sr),
    }


def es_binaria(texto: str) -> bool:
    """A question answerable in one word: yes/no ("Would you have sold?") or A-or-B."""
    t = texto.strip()
    if not t.endswith("?"):
        return False
    pal = re.findall(r"[a-z']+", t.lower())
    return bool(pal) and (pal[0] in AUXILIARES or "or" in pal)


def _palabras(texto: str) -> int:
    return len(texto.split())


def puerta(fs: list[dict], sr: dict | None, es_giro) -> dict | None:
    """G-SERIE: the close the series asks for. `fs` = script sentences, `es_giro` = guionista._es_giro.
    Part 1: twist, then the follow CTA tail {"cierre": "seguir"} <= 3 s. Otherwise: binary question
    tail {"cierre": "pregunta"} <= 3 s. Part 2 also opens with a recap <= 2 s."""
    if not sr or sr.get("nombre") != SERIE:
        return None
    motivos = []
    cola = fs[-1] if fs and fs[-1].get("cierre") else None
    cuerpo = [f for f in fs if not f.get("cierre")]
    if sr.get("parte") == 1:
        t = (cola or {}).get("texto", "").lower()
        if not cola or cola["cierre"] != "seguir":
            motivos.append('falta la cola {"cierre": "seguir"} al final')
        elif "part 2" not in t or "follow" not in t:
            motivos.append(f"la cola no dice «part 2» + «follow»: {cola['texto']}")
        if cuerpo and not es_giro(cuerpo[-1]):
            motivos.append('Part 1 no termina en el giro (marca "giro": true o cifra)')
    elif not cola or cola["cierre"] != "pregunta":
        motivos.append('falta la cola {"cierre": "pregunta"} al final')
    elif not es_binaria(cola["texto"]):
        motivos.append(f"la pregunta no se contesta con una palabra: {cola['texto']}")
    if cola and _palabras(cola["texto"]) > CTA_MAX:
        motivos.append(
            f"cola de {_palabras(cola['texto'])} palabras (≤{CTA_MAX} ≈ 3 s)"
        )
    if sr.get("parte") == 2 and fs and _palabras(fs[0]["texto"]) > RECAP_MAX:
        motivos.append(
            f"resumen de {_palabras(fs[0]['texto'])} palabras (≤{RECAP_MAX} ≈ 2 s)"
        )
    modo = f"parte {sr['parte']}/{sr['partes']}" if sr.get("parte") else "una pieza"
    return {
        "id": "G-SERIE",
        "ok": not motivos,
        "detalle": "; ".join(motivos) or f"{etiqueta(sr)}: cierre de {modo} OK",
    }


def reglas(proy: Path) -> str:
    """What guionista --reglas announces for this project's episode."""
    sr = siguiente(proy)
    pregunta = (
        f'cola {{"cierre": "pregunta"}}: pregunta binaria ≤{CTA_MAX} palabras que se contesta con una palabra '
        '("Would you have sold?", "Genius or fool?"), para que comenten.'
    )
    if sr.get("parte") == 1:
        modo = (
            "PARTE 1 de 2: cuenta hasta el giro y para ahí (bucle abierto, sin desenlace); la última frase del cuerpo "
            f'es el giro. Cola {{"cierre": "seguir"}} ≤{CTA_MAX} palabras: "Part 2 tomorrow. Follow so you don\'t miss it."'
        )
    elif sr.get("parte") == 2:
        p1 = next(
            (
                n
                for n, o in historial(proy.parent, proy)
                if o["ep"] == sr["ep"] and o.get("parte") == 1
            ),
            "?",
        )
        modo = (
            f"PARTE 2 de 2 (Parte 1: {p1}): 1.ª frase = resumen ≤{RECAP_MAX} palabras que sirve de gancho, luego el "
            f"desenlace; {pregunta} No repitas frases de la Parte 1."
        )
    else:
        modo = f"UNA PIEZA: {pregunta}"
    return (
        f'{etiqueta(sr)}. Cola = última frase con "cierre"; G-BUCLE, G-CIERRE y P-FINAL miran el remate ANTES de la cola.'
        f"\n           {modo}\n           Cada parte es una historia propia (gancho, giro, remate): YouTube castiga "
        "la plantilla con el mismo final, no la serie."
    )


def enlazar(desc: str, sr: dict, vid_otra: str | None) -> str:
    """Puts 'Part N: https://youtu.be/<id>' under the series line (idempotent)."""
    if not vid_otra or not sr.get("parte"):
        return desc
    linea = f"Part {3 - sr['parte']}: https://youtu.be/{vid_otra}"
    if linea in desc:
        return desc
    cab, _, resto = desc.partition("\n")
    return f"{cab}\n{linea}\n{resto}" if resto else f"{cab}\n{linea}"


def plan(proy: Path, video_ids: dict[str, str] | None = None) -> list[str]:
    """Publish dry run of one series Short: title, description head, playlist, links, pinned comment.
    `video_ids` {folder: youtube id} of what is already uploaded."""
    import producir  # same folder; heavy imports stay out of guionista

    video_ids = video_ids or {}
    sb = leer_sb(proy)
    sr = sb.get("serie")
    if not sr:
        return [f"{proy.name}: sin serie"]
    pub = sb.get("publicacion") or {}
    otra = otra_parte(proy)
    vid = video_ids.get(otra.name) if otra else None
    desc = enlazar(producir.descripcion(sb, proy), sr, vid)
    ls = [
        f"{proy.name} · {etiqueta(sr)}",
        f"  título: {titulo(pub.get('titulo', proy.name), sr)}",
        "  descripción (inicio):",
        *[f"    {x}" for x in desc.splitlines()[:5]],
        f"  lista: «{sr['nombre']}» (se crea si falta y se añade al aprobar: `programar`)",
    ]
    if otra is not None and sr.get("parte") == 2:
        ls.append(
            f"  Parte 1 ({otra.name}): "
            + (
                "enlazada; al subir esta, a la Parte 1 se le añade «Part 2: https://youtu.be/<id>»"
                if vid
                else "AÚN NO SUBIDA: publica antes la Parte 1"
            )
        )
    elif otra is not None:
        ls.append(
            f"  Parte 2 ({otra.name}): "
            + (
                "ya subida"
                if vid
                else "su enlace se añade a esta descripción cuando se suba"
            )
        )
    ls.append(
        f"  comentario a fijar (1 min, a mano en Studio): {producir.comentario(sb)}"
    )
    return ls


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from omega import config

    ids: dict[str, str] = {}
    if config.DB_PATH.exists():
        con = sqlite3.connect(f"{config.DB_PATH.as_uri()}?mode=ro", uri=True)
        try:
            ids = dict(
                con.execute(
                    "SELECT production_ref, video_id FROM production_video WHERE platform='youtube'"
                ).fetchall()
            )
        except sqlite3.Error:
            pass  # a base without the table: the plan still shows titles
        finally:
            con.close()
    print("PLAN (no se envía nada)")
    for a in sys.argv[1:]:
        print("\n".join(plan(Path(a).resolve(), ids)))


if __name__ == "__main__":
    main()
