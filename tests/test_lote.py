import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RUTA = RAIZ / "video-v2" / "motor" / "lote.py"


def _cargar():
    sys.path.insert(0, str(RUTA.parent))
    spec = importlib.util.spec_from_file_location("lote_test", RUTA)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Falso:
    """Stands in for subprocess.run: `claude -p` writes the day's plan, producir.py fails for `rotos`."""

    def __init__(self, raiz: Path, plan: dict | None, rotos=(), timeout=False):
        self.raiz, self.plan, self.rotos, self.timeout = raiz, plan, set(rotos), timeout
        self.llamadas = []

    def __call__(self, cmd, **kw):
        self.llamadas.append(cmd)
        if cmd[0] == "claude":
            if self.timeout:
                raise subprocess.TimeoutExpired(cmd, 1)
            ruta = next((p for p in cmd[2].split() if p.endswith(".json")), None)
            if self.plan is not None and ruta and "lote" in ruta:
                Path(self.raiz / ruta).write_text(
                    json.dumps(self.plan), encoding="utf-8"
                )
            return subprocess.CompletedProcess(cmd, 0)
        proy = Path(cmd[2])
        renders = proy / "renders"
        renders.mkdir(parents=True, exist_ok=True)
        (renders / f"{proy.name}-final.mp4").write_bytes(b"mp4")
        roto = proy.name in self.rotos
        linea = (
            {"fallo": "✗ --auto: 1 fallo(s)", "pendientes": ["L1 no se lee s12"]}
            if roto
            else {"fallo": None}
        ) | {"t": int(time.time())}
        (renders / "corridas.jsonl").write_text(
            json.dumps(linea) + "\n", encoding="utf-8"
        )
        return subprocess.CompletedProcess(cmd, 1 if roto else 0)


class TestLote(unittest.TestCase):
    def setUp(self):
        self.lote = _cargar()
        self.tmp = Path(tempfile.mkdtemp())
        for ref in ("tema-x", "tema-x-largo"):
            (self.tmp / "video-v2" / ref).mkdir(parents=True)
            (self.tmp / "video-v2" / ref / "storyboard.json").write_text(
                "{}", encoding="utf-8"
            )
        self.lote.RAIZ, self.lote.LOTES = self.tmp, self.tmp / "video-v2" / "lote"
        self.lote.aprobacion = lambda ref, mp4: None
        self.plan = {
            "tema": "X",
            "por_que": "RPM",
            "proyectos": ["video-v2/tema-x", "video-v2/tema-x-largo"],
        }

    def test_a_failed_package_goes_to_pending_and_the_other_still_renders(self):
        run = Falso(self.tmp, self.plan, rotos={"tema-x"})
        r = self.lote.dia("d1", run)
        producidos = [Path(c[2]).name for c in run.llamadas if c[0] != "claude"]
        self.assertEqual(producidos, ["tema-x", "tema-x-largo"])
        self.assertEqual(r["pendientes"], ["video-v2/tema-x: L1 no se lee s12"])
        # both finals exist (--auto renders even with something pending): both go to the judgment pass
        self.assertEqual(sum(c[0] == "claude" for c in run.llamadas), 2)
        md = (self.lote.LOTES / "d1.md").read_text(encoding="utf-8")
        self.assertIn("L1 no se lee s12", md)
        self.assertIn("tema-x-largo-final.mp4", md)

    def test_times_per_stage_advisories_and_no_push(self):
        qa = self.tmp / "video-v2" / "tema-x" / "renders" / "qa.json"
        qa.parent.mkdir(parents=True)
        qa.write_text(json.dumps({"avisos": ["ritmo: 3 s quieto"]}), encoding="utf-8")
        run = Falso(self.tmp, self.plan)
        r = self.lote.dia("d1", run, guardar=False)
        t = r["tiempos"]
        self.assertTrue(
            {"escritura_s", "juicio_s", "total_s", "video-v2/tema-x"} <= set(t)
        )
        self.assertEqual(r["avisos"]["video-v2/tema-x"], ["ritmo: 3 s quieto"])
        juicio = [c[2] for c in run.llamadas if c[0] == "claude"][-1]
        self.assertNotIn("estado-subir", juicio)  # a trial run pushes nothing
        md = (self.lote.LOTES / "d1.md").read_text(encoding="utf-8")
        self.assertIn("## Tiempos", md)
        self.assertIn("ritmo: 3 s quieto", md)

    def test_a_listed_project_without_storyboard_is_pending_not_a_crash(self):
        self.plan["proyectos"].append("video-v2/nunca-escrito")
        r = self.lote.dia("d1", Falso(self.tmp, self.plan, rotos={"nunca-escrito"}))
        self.assertTrue(
            any(x.startswith("video-v2/nunca-escrito") for x in r["pendientes"])
        )

    def test_a_producir_that_dies_unlogged_does_not_borrow_an_old_run(self):
        renders = self.tmp / "video-v2" / "tema-x" / "renders"
        renders.mkdir(parents=True)
        viejo = {
            "t": 1,
            "fallo": "viejo",
            "pendientes": ["V1 de ayer"],
            "puertas": {"render": 9},
        }
        (renders / "corridas.jsonl").write_text(
            json.dumps(viejo) + "\n", encoding="utf-8"
        )
        run = Falso(self.tmp, self.plan)

        def muere(cmd, **kw):  # producir.py crashes before registrar_corrida
            if cmd[0] == "claude" or Path(cmd[2]).name != "tema-x":
                return run(cmd, **kw)
            return subprocess.CompletedProcess(cmd, 1)

        r = self.lote.dia("d1", muere, guardar=False)
        self.assertIn("video-v2/tema-x: producir.py salió 1", r["pendientes"])
        self.assertNotIn("V1 de ayer", str(r["pendientes"]))
        self.assertEqual(r["tiempos"]["video-v2/tema-x"]["puertas_s"], {})

    def test_no_plan_from_claude_is_pending_and_renders_nothing(self):
        run = Falso(self.tmp, None)
        r = self.lote.dia("d1", run)
        self.assertEqual([c[0] for c in run.llamadas], ["claude"])
        self.assertIn("escritura", r["pendientes"][0])

    def test_a_hung_claude_does_not_stop_the_batch(self):
        r = self.lote.dia("d1", Falso(self.tmp, self.plan, timeout=True))
        self.assertIn("escritura", r["pendientes"][0])

    def test_next_review_is_the_oldest_package_not_yet_approved(self):
        self.lote.LOTES.mkdir(parents=True)
        for n, aprobado in (
            ("2026-11-24-1", True),
            ("2026-11-25-1", False),
            ("2026-11-26-1", False),
        ):
            (self.lote.LOTES / f"{n}.json").write_text(
                json.dumps({"revisado": aprobado}), encoding="utf-8"
            )
        self.assertEqual(self.lote.siguiente().stem, "2026-11-25-1")

    def test_the_turn_goes_into_the_prompt_and_the_package(self):
        run = Falso(self.tmp, self.plan)
        t = {
            "tipo": "personaje",
            "personaje": {"ref": "grace-groner", "nombre": "Grace Groner"},
        }
        r = self.lote.dia("d1", run, turno=t)
        self.assertIn("TURNO: PERSONAJE → grace-groner", run.llamadas[0][2])
        self.assertEqual(r["turno"], t)

    def test_short_only_unless_largo(self):
        run = Falso(self.tmp, self.plan)
        self.lote.dia("d1", run)
        self.assertNotIn("long-form", run.llamadas[0][2])
        run = Falso(self.tmp, self.plan)
        self.lote.dia("d2", run, largo=True)
        self.assertIn("long-form", run.llamadas[0][2])

    def test_unreviewed_packages_count_as_made_oldest_first(self):
        self.lote.LOTES.mkdir(parents=True)
        paquetes = {
            "2026-12-01-1": {
                "revisado": True,
                "turno": {"tipo": "personaje", "personaje": {"ref": "viejo"}},
            },
            "2026-12-02-1": {
                "revisado": False,
                "turno": {"tipo": "personaje", "personaje": {"ref": "grace-groner"}},
            },
            "2026-12-02-2": {
                "revisado": False,
                "turno": {"tipo": "noticia", "personaje": None},
                "proyectos": {"video-v2/gold-rally": None},
            },
            "2026-12-02-3": {"revisado": False},  # written before turns existed
        }
        for n, d in paquetes.items():
            (self.lote.LOTES / f"{n}.json").write_text(json.dumps(d), encoding="utf-8")
        self.assertEqual(
            self.lote.pendientes(),
            [("grace-groner", "personaje"), ("gold-rally", "noticia")],
        )

    def test_a_written_package_counts_before_it_renders_and_skips_a_second_download(self):
        t = {"tipo": "mecanismo", "mecanismo": {"ref": "yap-stones", "tema": "x", "gancho": "y"}}
        run = Falso(self.tmp, self.plan)
        res = self.lote.escribir("d1", run, turno=t, bajar=False)
        self.assertIn("never estado-bajar", run.llamadas[0][2])
        self.assertIn("TURNO: MECANISMO → yap-stones", run.llamadas[0][2])
        self.assertEqual(self.lote.pendientes(), [("yap-stones", "mecanismo")])
        self.assertEqual(list(res["proyectos"]), self.plan["proyectos"])
        self.assertEqual(sum(c[0] != "claude" for c in run.llamadas), 0)  # nothing rendered yet
        r = self.lote.terminar("d1", res, run)
        self.assertTrue(all(r["proyectos"].values()))
        self.assertEqual(r["turno"], t)

    def test_a_batch_writes_the_next_package_while_the_previous_renders(self):
        orden, renderiza, solapado = [], threading.Event(), []
        falso = Falso(self.tmp, self.plan)

        def run(cmd, **kw):
            if cmd[0] == "claude" and "lote/" in cmd[2] and orden:
                solapado.append(renderiza.wait(5))  # sequential code would time out here
            if cmd[0] != "claude":
                renderiza.set()
            orden.append("claude" if cmd[0] == "claude" else "producir")
            return falso(cmd, **kw)

        self.lote.turno_siguiente = lambda: None
        real = self.lote.escribir
        self.lote.escribir = lambda n, **kw: real(n, run, kw["turno"], kw["largo"], kw["bajar"])
        reales = self.lote.terminar
        self.lote.terminar = lambda n, res, guardar: reales(n, res, run, guardar)
        with contextlib.redirect_stdout(io.StringIO()) as salida:
            self.lote.main(["--dias", "2", "--sin-guardar"])
        self.assertIn("2 paquete(s)", salida.getvalue())
        self.assertEqual(solapado, [True])
        self.assertEqual(len(list(self.lote.LOTES.glob("*.md"))), 2)
        self.assertEqual(orden.count("producir"), 4)


if __name__ == "__main__":
    unittest.main()
