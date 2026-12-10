"""Batch ("lote", docs/PLAN-VELOCIDAD.md §C): one command YOU launch, N daily packages, no one watching.

    python video-v2/motor/lote.py [--dias N] [--largo] [--sin-guardar] # N packages (default 1), pipelined
    python video-v2/motor/lote.py --hoy               # "haz lo de hoy": the oldest package not yet reviewed
    python video-v2/motor/lote.py --revisado <nombre> # mark it reviewed (after approving / publishing)

A package = ONE topic: a Short (carousel and story included); with --largo also a long-form on the same topic.
The topic follows cola.turno (characters and money mechanisms alternate, news after 3 of them), counting
unreviewed packages as made. With N > 1, package k+1 is written while package k renders (one render at a time).
1. `claude -p` (your subscription) runs /producir steps 0-3: topic from the turn, scripts,
   storyboards, voices. It writes video-v2/lote/<nombre>.json with the projects, Short first.
2. `producir.py --sin-subir` (--auto: boceto rounds + critic, one final render, carousel, story) per project.
3. `claude -p` writes the critic's judgment on every final that exists (/producir step 10).
Whatever fails goes to `pendientes` in video-v2/lote/<nombre>.md and never stops the next project or day; advisory
findings (gate triage, 9-dec) go to `avisos`, and `tiempos` keeps the wall seconds of every stage.
--sin-guardar skips step 11 of the judgment (estado-subir, produccion-guardar): a trial run that pushes nothing.
Nothing is uploaded or published: that waits for the user's approval in chat.
"""

from __future__ import annotations

import datetime
import json
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MOTOR = Path(__file__).resolve().parent
REPO = (
    MOTOR.parent.parent
)  # RAIZ is swapped by tests; the bank and omega always live here
sys.path.insert(0, str(REPO))
from omega import cola, config

RAIZ = REPO
LOTES = RAIZ / "video-v2" / "lote"
PY = sys.executable
_LOCK = threading.Lock()  # the renderer thread writes packages while the writer reads them (pendientes)
HORAS_CLAUDE = 4  # shortcut: a hung `claude -p` costs up to 4 h of the batch; lower it once writing is measured

ESCRIBIR = """Batch mode (video-v2/motor/lote.py), nobody is watching: never ask, decide and note why.
Follow .claude/commands/producir.md steps 0-3 (state, topic, script, the spec that
video-v2/motor/compilar.py compiles into the storyboard, voice) for ONE topic and {que}.{estado}
The first spoken sentence is ONE concrete, visible, odd situation anyone could film ("If you put a speed camera
on the road, drivers slam on the brakes"), never a hindsight thesis ("This man solved the biggest problem..."),
a ranking, a backstory or news: G-GANCHO in `guionista.py --reglas` vetoes those.
This package's turn, which overrides the TURNO line `cola` prints (it already counts packages not yet published):
{turno}
Before finishing each project run `python video-v2/motor/producir.py <proyecto> --puertas`
until it prints the green line (fix the spec and recompile; never edit the storyboard by hand, never a threshold). Stop after voz.py: do NOT run
producir.py, do NOT upload or publish anything. Last step, write the file {plan} as JSON
{{"tema": "...", "por_que": "...", "proyectos": [{proyectos}]}}.
If you cannot finish a project, leave it out of "proyectos" and say why in "por_que". """
SOLO_SHORT = (
    'ONE project: a Short (folder video-v2/<ref>, with "social")',
    '"video-v2/<ref>"',
)
CON_LARGO = (
    (
        'TWO projects: a long-form video (storyboard "tipo_video": "largo", docs/LONGFORM-PLAN.md, folder '
        'video-v2/<ref>-largo) written first, then a Short on the same topic (folder video-v2/<ref>, with "social") '
        "reusing the long-form's figures and media"
    ),
    '"video-v2/<ref>", "video-v2/<ref>-largo" (Short first)',
)

JUZGAR = """Batch mode (video-v2/motor/lote.py), nobody is watching: never ask. For each project in {proyectos},
do .claude/commands/producir.md step 10 on its final render renders/<ref>-final.mp4: write the judgment
(juicio.json with mp4_sha256) and run critico.py --mp4 on that file with --solo-revisar so aprobacion.json
covers it.{guardar} Do NOT upload or publish anything. """
GUARDAR = " Then step 11 (estado-subir, produccion-guardar)."
YA_BAJADO = (
    " Step 0 already ran in this batch: run only `python -m omega.cli cola`; never estado-bajar, /daily,"
    " analytics-sync or meta-sync (another package is pushing the state now): a stale queue is used as is."
)


def claude(prompt: str, run) -> str:
    """'' when it ended, else why not. Auto mode: the hooks and the classifier still apply."""
    try:
        r = run(
            ["claude", "-p", prompt, "--permission-mode", "auto"],
            cwd=RAIZ,
            timeout=HORAS_CLAUDE * 3600,
        )
    except subprocess.TimeoutExpired:
        return f"claude -p sin terminar en {HORAS_CLAUDE} h"
    except OSError as e:  # claude not on PATH
        return f"claude -p no arrancó: {e}"
    return "" if r.returncode == 0 else f"claude -p salió {r.returncode}"


def ultima_corrida(proy: Path, desde: float = 0) -> dict:
    """Last logged run started at/after `desde` (epoch s): a producir that died unlogged gets {}, not an old run."""
    f = proy / "renders" / "corridas.jsonl"
    lineas = f.read_text(encoding="utf-8").splitlines() if f.exists() else []
    u = json.loads(lineas[-1]) if lineas else {}
    return u if u.get("t", 0) >= int(desde) else {}


def final_de(proy: Path) -> Path:
    f = (
        proy / "storyboard.json"
    )  # a project claude listed but never wrote must not crash the batch
    sb = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return proy / "renders" / f"{sb.get('ref') or proy.name}-final.mp4"


def aprobacion(ref: str, mp4: Path) -> str | None:
    """Why this final cannot go live yet, or None: the same check `publicar` makes."""
    sys.path.insert(0, str(RAIZ))
    from omega.publish import exigir_critico

    return exigir_critico(ref, mp4, RAIZ)


def pendientes() -> list[tuple[str, bool]]:
    """(ref, lane) of packages not yet reviewed, oldest first: cola.turno counts them as made."""
    out = []
    with _LOCK:
        ds = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(LOTES.glob("*.json"))]
    for d in ds:
        t = d.get("turno")
        if d.get("revisado", True) or not t:
            continue
        if t["tipo"] != "noticia" and t.get(t["tipo"]):
            out.append((t[t["tipo"]]["ref"], t["tipo"]))
        elif d.get("proyectos"):
            out.append((Path(next(iter(d["proyectos"]))).name, "noticia"))
    return out


def turno_siguiente() -> dict:
    con = sqlite3.connect(config.DB_PATH)
    try:
        personajes, mecanismos = cola.bancos(REPO)
        return cola.turno(con, personajes, pendientes(), mecanismos)
    finally:
        con.close()


def avisos_de(proy: Path) -> list[str]:
    """Advisory findings of the last run: producir's gates in qa.json and the critic's non-blocking lines."""
    qa, inf = (
        proy / "renders" / "qa.json",
        proy / "renders" / "critica" / "informe.json",
    )
    out = (
        json.loads(qa.read_text(encoding="utf-8")).get("avisos", [])
        if qa.exists()
        else []
    )
    if inf.exists():
        ronda = (json.loads(inf.read_text(encoding="utf-8")).get("rondas") or [{}])[-1]
        out += [
            f"[{f['severidad']}] {f['criterio']} {f['detalle']}"[:200]
            for f in ronda.get("fallos") or []
            if f.get("severidad") != "alta"
        ]
    return out


def dia(
    nombre: str,
    run=subprocess.run,
    turno: dict | None = None,
    largo=False,
    guardar=True,
) -> dict:
    """One package. Never raises for a failed step: it lands in `pendientes` and the batch goes on."""
    return terminar(nombre, escribir(nombre, run, turno, largo), run, guardar)


def _guardar(nombre: str, res: dict) -> None:
    with _LOCK:
        (LOTES / f"{nombre}.json").write_text(
            json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        (LOTES / f"{nombre}.md").write_text(resumen(nombre, res), encoding="utf-8")


def escribir(
    nombre: str,
    run=subprocess.run,
    turno: dict | None = None,
    largo=False,
    bajar=True,
) -> dict:
    """Step 1 (`claude -p` writes topic, scripts, voices). Saved at once with its turn, so the next
    package's turn counts it. `bajar` False: estado-bajar already ran in this batch."""
    LOTES.mkdir(parents=True, exist_ok=True)
    f = LOTES / f"{nombre}.json"
    t0 = time.monotonic()
    res = {"revisado": False, "proyectos": {}, "pendientes": [], "turno": turno}
    res["avisos"], res["tiempos"] = {}, {}
    que, proyectos = CON_LARGO if largo else SOLO_SHORT
    texto_turno = (
        cola.linea_turno(turno) if turno else "use the TURNO line `cola` prints"
    )
    error = claude(
        ESCRIBIR.format(
            plan=f.relative_to(RAIZ).as_posix(),
            que=que,
            proyectos=proyectos,
            turno=texto_turno,
            estado="" if bajar else YA_BAJADO,
        ),
        run,
    )
    res["tiempos"]["escritura_s"] = round(time.monotonic() - t0)
    try:
        plan = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    except json.JSONDecodeError:  # half-written by a claude that hung: same as no plan
        plan = None
    if plan is None:
        res["pendientes"].append(
            f"escritura: {error or 'claude -p terminó sin ' + f.name}"
        )
    else:
        res.update(tema=plan.get("tema"), por_que=plan.get("por_que"))
        res["proyectos"] = {p: None for p in plan.get("proyectos") or []}
    _guardar(nombre, res)
    return res


def terminar(nombre: str, res: dict, run=subprocess.run, guardar=True) -> dict:
    """Steps 2-3 on a written package: producir.py per project, then the judgment on every final."""
    tiempos, t0 = res["tiempos"], time.monotonic()
    for p in list(res["proyectos"]):
        proy, t, arranque = RAIZ / p, time.monotonic(), time.time()
        r = run([PY, str(MOTOR / "producir.py"), str(proy), "--sin-subir"], cwd=RAIZ)
        u = ultima_corrida(proy, arranque)
        tiempos[p] = {
            "producir_s": round(time.monotonic() - t),
            "puertas_s": u.get("puertas") or {},
            "critico_s": u.get("critico_s"),
        }
        res["avisos"][p] = avisos_de(proy)
        if r.returncode:
            motivos = u.get("pendientes") or [
                u.get("fallo") or f"producir.py salió {r.returncode}"
            ]
            res["pendientes"] += [f"{p}: {m}" for m in motivos]
        final = final_de(proy)
        res["proyectos"][p] = str(final.relative_to(RAIZ)) if final.exists() else None
    if res["proyectos"]:
        listos = [p for p, mp4 in res["proyectos"].items() if mp4]
        t = time.monotonic()
        if listos and (
            error := claude(
                JUZGAR.format(
                    proyectos=", ".join(listos), guardar=GUARDAR if guardar else ""
                ),
                run,
            )
        ):
            res["pendientes"].append(f"juicio: {error}")
        tiempos["juicio_s"] = round(time.monotonic() - t)
        for p in listos:
            if motivo := aprobacion(Path(p).name, RAIZ / res["proyectos"][p]):
                res["pendientes"].append(f"{p}: {motivo}")
    tiempos["total_s"] = tiempos["escritura_s"] + round(time.monotonic() - t0)
    _guardar(nombre, res)
    return res


def resumen(nombre: str, res: dict) -> str:
    """The one page "haz lo de hoy" shows."""
    out = [
        f"# Paquete {nombre}: {res.get('tema') or '(sin tema)'}",
        "",
        f"Por qué: {res.get('por_que') or '-'}",
        "",
    ]
    for p, mp4 in res["proyectos"].items():
        out.append(f"- `{p}`: {f'`{mp4}`' if mp4 else 'sin render final'}")
        if mp4:
            out.append(
                f"  - crítico: `{p}/renders/critica/informe.md` · carrusel/historia: `{p}/social/`"
            )
    out += ["", f"## Pendientes ({len(res['pendientes'])})", ""]
    out += [f"- {x}" for x in res["pendientes"]] or ["- ninguno"]
    avisos = [
        f"- `{p}`: {a}" for p, xs in (res.get("avisos") or {}).items() for a in xs
    ]
    out += ["", f"## Avisos, no bloquean ({len(avisos)})", ""] + (
        avisos or ["- ninguno"]
    )
    t = res.get("tiempos") or {}
    out += ["", "## Tiempos (s de reloj)", ""]
    for k, v in t.items():
        if isinstance(v, dict):
            etapas = " · ".join(f"{g} {s:.0f}" for g, s in v["puertas_s"].items())
            out.append(
                f"- `{k}`: producir {v['producir_s']} (crítico {v['critico_s']}; {etapas or '-'})"
            )
        else:
            out.append(f"- {k}: {v}")
    return "\n".join(out) + "\n"


def siguiente() -> Path | None:
    """Oldest package not yet reviewed (names sort by date)."""
    for f in sorted(LOTES.glob("*.json")):
        if not json.loads(f.read_text(encoding="utf-8")).get("revisado", True):
            return f
    return None


def main(argv: list[str]) -> None:
    if "--hoy" in argv:
        f = siguiente()
        print(f.with_suffix(".md") if f else "no hay paquetes sin revisar")
        return
    if "--revisado" in argv:
        f = LOTES / f"{argv[argv.index('--revisado') + 1]}.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        f.write_text(
            json.dumps({**d, "revisado": True}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        return
    dias = int(argv[argv.index("--dias") + 1]) if "--dias" in argv else 1
    hoy = datetime.date.today().isoformat()
    previos = len(list(LOTES.glob(f"{hoy}-*.json")))
    t0 = time.monotonic()
    # one renderer: package k renders while package k+1 is written (writing is claude's wait, rendering the PC's)
    with ThreadPoolExecutor(max_workers=1) as render:
        hechos = []
        for k in range(previos + 1, previos + dias + 1):
            nombre = f"{hoy}-{k}"
            res = escribir(
                nombre,
                turno=turno_siguiente(),
                largo="--largo" in argv,
                bajar=k == previos + 1,
            )
            hechos.append(
                (nombre, render.submit(terminar, nombre, res, guardar="--sin-guardar" not in argv))
            )
        for nombre, futuro in hechos:
            try:
                r = futuro.result()
            except Exception as e:  # noqa: BLE001 -- one broken package must not hide the others' lines
                print(f"✗ {nombre}: {e!r}")
                continue
            print(
                f"■ {nombre}: {r.get('tema')} · {len(r['pendientes'])} pendiente(s) · {LOTES / f'{nombre}.md'}"
            )
    print(f"lote: {dias} paquete(s) en {(time.monotonic() - t0) / 60:.1f} min de reloj")

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
