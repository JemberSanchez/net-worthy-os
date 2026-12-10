"""Aggregate renders/corridas.jsonl of every Short: failed runs, minutes, and WHICH rule fails most.

    python tools/resumen_corridas.py [--desde AAAA-MM-DD] [--top 10]

Runs logged before 13-nov only carry the gate name ("puertas fallidas: storyboard"); later ones carry
`reglas` (exact failing rules per gate) and `pendientes` (what --auto could not fix). Rules are counted
after `clase()` strips numbers and quoted values, so "escena 3" and "escena 7" add up."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def clase(regla: str) -> str:
    """'escena 3: cifra '$1.2M' sin fuente' -> 'escena N: cifra '…' sin fuente'."""
    s = re.sub(r"(['\"“]).*?(['\"”])", r"\1…\2", regla)
    return re.sub(r"\d+(?:[.,]\d+)?", "N", s)[:120]


def resumir(lineas: list[dict]) -> dict:
    malas = [x for x in lineas if x.get("fallo")]
    puertas, reglas = Counter(), Counter()
    for x in malas:
        m = re.search(r"puertas fallidas: (.+)|puerta '([^']+)' fallida", x["fallo"])
        if m:
            puertas.update(p.strip() for p in (m.group(1) or m.group(2)).split(","))
        for p, rs in (x.get("reglas") or {}).items():
            reglas.update(f"{p}: {clase(r)}" for r in rs)
        reglas.update(f"auto: {clase(r)}" for r in x.get("pendientes") or [])
    return {
        "corridas": len(lineas),
        "fallidas": len(malas),
        "min_fallidas": round(sum(x.get("s", 0) for x in malas) / 60),
        "min_total": round(sum(x.get("s", 0) for x in lineas) / 60),
        "puertas": puertas,
        "reglas": reglas,
    }


# earliest stage that can see each failure: texto (storyboard, before the voice), voz (words.json),
# maqueta (page layout / one capture per scene, no video), pixeles (frames or mix of a rendered video)
ETAPAS = ("texto", "voz", "maqueta", "pixeles")
ETAPA_PUERTA = {
    **dict.fromkeys(("storyboard", "repeticion", "guion", "fuentes"), "texto"),
    **dict.fromkeys(("voz", "pausas"), "voz"),
    **dict.fromkeys(
        ("build", "lint", "contraste", "hoja", "texto", "gancho", "social", "ritmo"),
        "maqueta",
    ),
    **dict.fromkeys(("render", "loudnorm", "loudness"), "pixeles"),
}
ETAPA_CODIGO = {
    **dict.fromkeys(("D1", "P1", "G2"), "texto"),
    **dict.fromkeys(("V1", "A1", "S1", "G1"), "voz"),
    **dict.fromkeys(("C2", "L1", "J6", "R1", "E1"), "maqueta"),
    **dict.fromkeys(("C1", "M1", "G3"), "pixeles"),
}
# only the shipped MP4 has them: no earlier stage (boceto included) can fail them for the final
SOLO_FINAL = {"render", "loudnorm", "loudness"}
CRITICO_RX = re.compile(r"\[\w+\] (?:QA puerta '(\w+)'|([A-Z]+\d+))")


def fallos(x: dict) -> list[tuple[str, str]]:
    """(rule id, stage) of every failure a run logged: the critic's code, else the gate's name."""

    def de_puerta(p: str, r: str) -> tuple[str, str]:
        if "negro" in r:  # the story's black frames are cut from a rendered video
            return "historia negro", "pixeles"
        return (p, ETAPA_PUERTA[p]) if p in ETAPA_PUERTA else ("storyboard", "texto")

    out = [de_puerta(p, r) for p, rs in (x.get("reglas") or {}).items() for r in rs]
    for r in x.get("pendientes") or []:
        if m := CRITICO_RX.match(r):
            et = ETAPA_PUERTA.get(m[1]) or ETAPA_CODIGO.get(m[2], "pixeles")
            out.append((m[1] or m[2], et))
        else:  # "<gate>…: …" lines of autoarreglo; storyboard rules carry no gate
            out.append(de_puerta((r.split(":")[0].split() or [""])[0], r))
    if not out and x.get("fallo"):  # pre-13-nov runs: only the gate names
        m = re.search(r"puertas fallidas: (.+)|puerta '([^']+)' fallida", x["fallo"])
        for p in (m and (m[1] or m[2]).split(",")) or []:
            out.append((p.strip(), ETAPA_PUERTA.get(p.strip(), "texto")))
    return list(dict.fromkeys(out))


def render_completo(x: dict) -> bool:
    """The run reached the full render: `loudness` is measured only on the final MP4. Runs logged before the
    per-gate seconds: a non-preview run of more than 5 min (a full render alone takes >5 min)."""
    if "puertas" in x:
        return "loudness" in x["puertas"]
    return (
        not (x.get("previo") or x.get("rapido") or x.get("boceto"))
        and x.get("s", 0) > 300
    )


def etapas(lineas: list[dict]) -> dict:
    """Base and after for 'a Short passes on its FIRST full render'. `cazables`: failed full renders whose
    every failure an earlier stage can see (the flow that renders only all green would have stopped there)."""
    por_regla: Counter = Counter()
    for x in lineas:
        if x.get("fallo"):
            por_regla.update(fallos(x))
    completos = [x for x in lineas if render_completo(x)]
    malos = [x for x in completos if x.get("fallo")]
    primeros: dict = {}
    for x in sorted(completos, key=lambda x: x.get("t", 0)):
        primeros.setdefault(x.get("ref"), x)
    sin_datos = [x for x in malos if not fallos(x)]
    cazables = [
        x for x in malos if (f := fallos(x)) and not any(r in SOLO_FINAL for r, _ in f)
    ]
    return {
        "por_regla": por_regla,
        "completos": len(completos),
        "completos_mal": len(malos),
        "shorts": len(primeros),
        "primero_ok": sum(not x.get("fallo") for x in primeros.values()),
        "cazables": len(cazables),
        "sin_datos": len(sin_datos),
        "primeros_cazables": sum(x in cazables for x in primeros.values()),
    }


# gate triage (9-dec): storyboard lines that construir now prints as warnings (variety, script style)
AVISO_SB = re.compile(
    r"repite los últimos vídeos|mismo final|misma apertura|pantalla repite|parecido \w+ \d|"
    r"guion repite|misma música|G-[A-Z]+:|falta `formato`"
)
SEV_RX = re.compile(
    r"\[(alta|media|baja)\] ([A-Z]+\d*) (?:t=\S+ )?(?:escena \S+ · )?(.*)"
)


def bloquea(puerta: str, regla: str) -> bool:
    """Would this logged rule still stop a run under the 9-dec triage (critico.triaje + PUERTAS_AVISO)?"""
    sys.path.insert(0, str(RAIZ / "video-v2" / "motor"))
    import critico
    import producir

    if m := SEV_RX.search(regla):
        sev, cod, det = m.groups()
        if cod == "QA":
            g = re.search(r"puerta '(\w+)'", det)
            return not (g and g[1] in producir.PUERTAS_AVISO)
        return critico.triaje(cod, sev, det) == "alta"
    if "V1 queda" in regla:  # re-synth after a mid-phrase V1 that no longer blocks
        return False
    if (
        puerta == "auto"
        and (g := re.match(r"(\w+):", regla))
        and g[1] in producir.PUERTAS_AVISO
    ):
        return False  # "<gate>: detail" pending line of an advisory gate
    if puerta in producir.PUERTAS_AVISO:
        return False
    if puerta == "pausas":  # it held the speed check too, now its own advisory gate
        return "palabras/min" not in regla
    if puerta in ("storyboard", "auto") or puerta not in ETAPA_PUERTA:
        return not AVISO_SB.search(regla)
    return True


def triaje(lineas: list[dict]) -> dict:
    """Failed runs re-read through the new triage: rule classes that block vs warn, and runs whose every
    logged failure is advisory (they would not have stopped THERE; later stages of a run were never seen)."""
    clases: dict = {}
    pasan, sin_reglas = 0, 0
    for x in lineas:
        if not x.get("fallo"):
            continue
        rs = [(p, r) for p, v in (x.get("reglas") or {}).items() for r in v]
        rs += [("auto", r) for r in x.get("pendientes") or []]
        if not rs:
            sin_reglas += 1
            continue
        b = [bloquea(p, r) for p, r in rs]
        pasan += not any(b)
        for (p, r), bl in zip(rs, b, strict=True):
            m = SEV_RX.search(r)
            k = f"{m[2]} [{m[1]}]" if m else f"{p}: {clase(r.split(': ', 1)[-1])[:60]}"
            c = clases.setdefault(k, [0, bl])
            c[0] += 1
    return {"clases": clases, "pasan": pasan, "sin_reglas": sin_reglas}


def leer_lineas() -> list[dict]:
    """Every Short's runs, worktrees included; a run copied into several checkouts counts once."""
    vistas = {}
    # run from a worktree: the main checkout is three levels up and holds every worktree
    base = RAIZ.parents[2] if RAIZ.parent.name == "worktrees" else RAIZ
    for f in sorted(base.glob("video-v2/*/renders/corridas.jsonl")) + sorted(
        base.glob(".claude/worktrees/*/video-v2/*/renders/corridas.jsonl")
    ):
        ref = f.parent.parent.name
        for s in f.read_text(encoding="utf-8").splitlines():
            if s.strip():
                x = json.loads(s)
                vistas[(ref, x.get("t"))] = {**x, "ref": ref}
    return list(vistas.values())


def imprimir_etapas(e: dict) -> None:
    print("| etapa más temprana | regla | fallos |\n|---|---|---|")
    for (r, et), n in sorted(
        e["por_regla"].items(), key=lambda kv: (ETAPAS.index(kv[0][1]), -kv[1])
    ):
        print(f"| {et} | {r} | {n} |")
    for et in ETAPAS:
        print(
            f"| **{et}** | total | {sum(n for (_, x), n in e['por_regla'].items() if x == et)} |"
        )
    print(
        f"\nRender completo: {e['completos']} corridas, {e['completos_mal']} fallaron · "
        f"{e['primero_ok']}/{e['shorts']} Shorts pasan en el primero\n"
        f"Cazables antes del render completo: {e['cazables']}/{e['completos_mal']} renders fallidos "
        f"({e['primeros_cazables']} de ellos primeros), {e['sin_datos']} sin reglas registradas · "
        f"primero OK si se cazan: "
        f"{e['primero_ok'] + e['primeros_cazables']}/{e['shorts']}"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--desde")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument(
        "--etapas", action="store_true", help="tabla por etapa más temprana"
    )
    ap.add_argument(
        "--triaje",
        action="store_true",
        help="historial releído con el triaje del 9-dic",
    )
    a = ap.parse_args()
    t0 = datetime.fromisoformat(a.desde).timestamp() if a.desde else 0
    lineas = [x for x in leer_lineas() if x.get("t", 0) >= t0]
    if a.etapas:
        imprimir_etapas(etapas(lineas))
        return 0
    if a.triaje:
        t = triaje(lineas)
        malas = sum(bool(x.get("fallo")) for x in lineas)
        print("| regla | veces | con el triaje |\n|---|---|---|")
        for k, (n, bl) in sorted(
            t["clases"].items(), key=lambda kv: (not kv[1][1], -kv[1][0])
        ):
            print(f"| {k} | {n} | {'BLOQUEA' if bl else 'aviso'} |")
        print(
            f"\n{malas}/{len(lineas)} corridas fallidas · {t['pasan']} solo con avisos (no paran ahí) · "
            f"{t['sin_reglas']} sin reglas registradas · {malas - t['pasan']} siguen bloqueadas"
        )
        return 0
    r = resumir(lineas)
    print(
        f"{r['fallidas']}/{r['corridas']} corridas fallidas · {r['min_fallidas']} de {r['min_total']} min en fallidas"
    )
    print(
        "Puertas:",
        ", ".join(f"{p} {n}" for p, n in r["puertas"].most_common(a.top)) or "-",
    )
    print(
        "Reglas:"
        + (
            "".join(f"\n  {n:3d}  {x}" for x, n in r["reglas"].most_common(a.top))
            or " (sin datos aún)"
        )
    )
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
