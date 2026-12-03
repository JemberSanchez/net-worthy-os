"""Batch ("lote", docs/PLAN-VELOCIDAD.md §C): one command YOU launch, N daily packages, no one watching.

    python video-v2/motor/lote.py [--dias N] [--largo] # produce N packages (default 1), one after another
    python video-v2/motor/lote.py --hoy               # "haz lo de hoy": the oldest package not yet reviewed
    python video-v2/motor/lote.py --revisado <nombre> # mark it reviewed (after approving / publishing)

A package = ONE topic: a Short (carousel and story included); with --largo also a long-form on the same topic.
The topic follows cola.turno (3 character stories per news piece), counting unreviewed packages as made.
1. `claude -p` (your subscription) runs /producir steps 0-3: topic from the turn, scripts,
   storyboards, voices. It writes video-v2/lote/<nombre>.json with the projects, Short first.
2. `producir.py --sin-subir` (--auto: boceto rounds + critic, one final render, carousel, story) per project.
3. `claude -p` writes the critic's judgment on every final that exists (/producir step 10).
Whatever fails goes to `pendientes` in video-v2/lote/<nombre>.md and never stops the next project or day.
Nothing is uploaded or published: that waits for the user's approval in chat.
"""

from __future__ import annotations

import datetime
import json
import sqlite3
import subprocess
import sys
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
HORAS_CLAUDE = 4  # shortcut: a hung `claude -p` costs up to 4 h of the batch; lower it once writing is measured

ESCRIBIR = """Batch mode (video-v2/motor/lote.py), nobody is watching: never ask, decide and note why.
Follow .claude/commands/producir.md steps 0-3 (state, topic, script, storyboard, voice) for ONE topic and {que}.
This package's turn, which overrides the TURNO line `cola` prints (it already counts packages not yet published):
{turno}
Before finishing each project run `python video-v2/motor/producir.py <proyecto> --puertas`
until it prints the green line (fix the storyboard, never a threshold). Stop after voz.py: do NOT run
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
covers it. Then step 11 (estado-subir, produccion-guardar). Do NOT upload or publish anything. """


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


def ultima_corrida(proy: Path) -> dict:
    f = proy / "renders" / "corridas.jsonl"
    lineas = f.read_text(encoding="utf-8").splitlines() if f.exists() else []
    return json.loads(lineas[-1]) if lineas else {}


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
    """(ref, is_character) of packages not yet reviewed, oldest first: cola.turno counts them as made."""
    out = []
    for f in sorted(LOTES.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        t = d.get("turno")
        if d.get("revisado", True) or not t:
            continue
        if t["tipo"] == "personaje" and t.get("personaje"):
            out.append((t["personaje"]["ref"], True))
        elif d.get("proyectos"):
            out.append((Path(next(iter(d["proyectos"]))).name, False))
    return out


def turno_siguiente() -> dict:
    con = sqlite3.connect(config.DB_PATH)
    try:
        banco = json.loads(
            (REPO / "video-v2" / "personajes.json").read_text(encoding="utf-8")
        )
        return cola.turno(con, banco, pendientes())
    finally:
        con.close()


def dia(
    nombre: str, run=subprocess.run, turno: dict | None = None, largo=False
) -> dict:
    """One package. Never raises for a failed step: it lands in `pendientes` and the batch goes on."""
    LOTES.mkdir(parents=True, exist_ok=True)
    f = LOTES / f"{nombre}.json"
    res = {"revisado": False, "proyectos": {}, "pendientes": [], "turno": turno}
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
        ),
        run,
    )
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
        for p in plan.get("proyectos") or []:
            proy = RAIZ / p
            r = run(
                [PY, str(MOTOR / "producir.py"), str(proy), "--sin-subir"], cwd=RAIZ
            )
            if r.returncode:
                u = ultima_corrida(proy)
                motivos = u.get("pendientes") or [
                    u.get("fallo") or f"producir.py salió {r.returncode}"
                ]
                res["pendientes"] += [f"{p}: {m}" for m in motivos]
            final = final_de(proy)
            res["proyectos"][p] = (
                str(final.relative_to(RAIZ)) if final.exists() else None
            )
        listos = [p for p, mp4 in res["proyectos"].items() if mp4]
        if listos and (
            error := claude(JUZGAR.format(proyectos=", ".join(listos)), run)
        ):
            res["pendientes"].append(f"juicio: {error}")
        for p in listos:
            if motivo := aprobacion(Path(p).name, RAIZ / res["proyectos"][p]):
                res["pendientes"].append(f"{p}: {motivo}")
    f.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (LOTES / f"{nombre}.md").write_text(resumen(nombre, res), encoding="utf-8")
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
    for k in range(previos + 1, previos + dias + 1):
        r = dia(f"{hoy}-{k}", turno=turno_siguiente(), largo="--largo" in argv)
        print(
            f"■ {hoy}-{k}: {r.get('tema')} · {len(r['pendientes'])} pendiente(s) · {LOTES / f'{hoy}-{k}.md'}"
        )


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
