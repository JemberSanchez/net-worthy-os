"""renders/corridas.jsonl names the exact rule that failed, not just the gate ("storyboard" x26 on 13-nov)."""

import importlib.util
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

RUTA = Path(__file__).resolve().parent.parent / "video-v2" / "motor" / "producir.py"
sys.path.insert(0, str(RUTA.parent))
_spec = importlib.util.spec_from_file_location("producir_corridas_test", RUTA)
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

STORYBOARD = (
    "✗ storyboard inválido:\n"
    "  - escena 3: cifra '$1.2M' sin fuente\n"
    "  - sonidos[0]: sfx 'gong' no está en el catálogo (caja, sello)\n"
)


class CorridasTest(unittest.TestCase):
    def test_log_line_lists_each_failing_rule(self):
        detalles = {
            "storyboard": (False, STORYBOARD),
            "repeticion": (True, "ok"),
            "guion": (False, "✗ G2: gancho de 19 palabras (máx. 14)\n"),
        }
        with tempfile.TemporaryDirectory() as d:
            reg = Path(d) / "renders" / "corridas.jsonl"
            reg.parent.mkdir()
            P.registrar_corrida(
                reg,
                0.0,
                "✗ puertas fallidas: storyboard, guion",
                [],
                detalles,
                ["M1 t=4.2s barrido_sint"],
            )
            linea = json.loads(reg.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(
            linea["reglas"],
            {
                "storyboard": [
                    "escena 3: cifra '$1.2M' sin fuente",
                    "sonidos[0]: sfx 'gong' no está en el catálogo (caja, sello)",
                ],
                "guion": ["G2: gancho de 19 palabras (máx. 14)"],
            },
        )
        self.assertEqual(linea["pendientes"], ["M1 t=4.2s barrido_sint"])
        self.assertEqual(linea["fallo"], "✗ puertas fallidas: storyboard, guion")

    def test_every_auto_round_counts_not_only_the_last(self):
        # 18-nov: a 986 s run logged 138 s of gates; round 1 (render 229 s) was overwritten by round 2
        with tempfile.TemporaryDirectory() as d:
            renders = Path(d) / "renders"
            renders.mkdir()
            rondas = []
            for puertas, crit in (
                ([("render", 229.0), ("social", 120.0)], 470.0),
                ([("render", 0.6), ("social", 83.1)], 0.1),
            ):
                (renders / "qa.json").write_text(
                    json.dumps(
                        {
                            "puertas": [{"puerta": p, "s": s} for p, s in puertas],
                            "critico_s": crit,
                        }
                    ),
                    encoding="utf-8",
                )
                rondas.append(P.ronda_medida(renders / "qa.json", 0.0))
            reg = renders / "corridas.jsonl"
            P.registrar_corrida(reg, 0.0, None, [], {}, [], rondas)
            linea = json.loads(reg.read_text(encoding="utf-8"))
        self.assertEqual(linea["puertas"], {"render": 229.6, "social": 203.1})
        self.assertEqual(linea["critico_s"], 470.1)
        self.assertEqual(len(linea["rondas"]), 2)
        self.assertEqual(linea["rondas"][0]["puertas"]["render"], 229.0)

    def test_this_runs_advisories_are_logged_not_a_previous_runs(self):
        with tempfile.TemporaryDirectory() as d:
            renders = Path(d) / "renders"
            renders.mkdir()
            (renders / "qa.json").write_text(
                json.dumps({"avisos": ["ritmo: 3.1 s quieto"]}), encoding="utf-8"
            )
            reg = renders / "corridas.jsonl"
            P.registrar_corrida(reg, 0.0, None, [], {}, [])
            P.registrar_corrida(
                reg, time.time() + 60, None, [], {}, []
            )  # qa.json older
            nueva, vieja = [
                json.loads(x) for x in reg.read_text(encoding="utf-8").splitlines()
            ]
        self.assertEqual(nueva["avisos"], ["ritmo: 3.1 s quieto"])
        self.assertNotIn("avisos", vieja)

    def test_a_half_written_qa_json_still_logs_the_run(self):
        with tempfile.TemporaryDirectory() as d:
            renders = Path(d) / "renders"
            renders.mkdir()
            (renders / "qa.json").write_text('{"avisos": ["rit', encoding="utf-8")
            reg = renders / "corridas.jsonl"
            P.registrar_corrida(reg, 0.0, "✗ boom", [], {}, [])
            linea = json.loads(reg.read_text(encoding="utf-8"))
        self.assertEqual(linea["fallo"], "✗ boom")
        self.assertNotIn("avisos", linea)

    def test_clean_run_has_no_rules(self):
        with tempfile.TemporaryDirectory() as d:
            reg = Path(d) / "corridas.jsonl"
            P.registrar_corrida(
                reg, 0.0, None, ["--previo"], {"build": (True, "ok")}, []
            )
            linea = json.loads(reg.read_text(encoding="utf-8"))
        self.assertNotIn("reglas", linea)
        self.assertTrue(linea["previo"])
        self.assertTrue(
            linea["auto"]
        )  # the closed-error ratchet skips autoarreglo errors without it


class ResumenTest(unittest.TestCase):
    def test_counts_rule_classes_across_runs(self):
        sys.path.insert(0, str(RUTA.parents[2] / "tools"))
        import resumen_corridas as R

        r = R.resumir(
            [
                {
                    "s": 60,
                    "fallo": "✗ puertas fallidas: storyboard",
                    "reglas": {"storyboard": ["escena 3: cifra '$1.2M' sin fuente"]},
                },
                {
                    "s": 120,
                    "fallo": "✗ puerta 'voz' fallida",
                    "reglas": {"storyboard": ["escena 7: cifra '40%' sin fuente"]},
                },
                {"s": 30, "fallo": None},
            ]
        )
        self.assertEqual((r["corridas"], r["fallidas"], r["min_fallidas"]), (3, 2, 3))
        self.assertEqual(r["puertas"], {"storyboard": 1, "voz": 1})
        self.assertEqual(
            r["reglas"].most_common(1),
            [("storyboard: escena N: cifra '…' sin fuente", 2)],
        )

    def test_each_failure_gets_its_earliest_stage(self):
        sys.path.insert(0, str(RUTA.parents[2] / "tools"))
        import resumen_corridas as R

        x = {
            "fallo": "✗ --auto: 4 fallo(s) sin arreglo mecánico tras 1 ronda(s)",
            "reglas": {"social": ["historia: negro 4.8-5.0s"]},
            "pendientes": [
                "[alta] C1 t=4.8s-5.0s escena 0 · cuadros en negro",
                '[media] C2 t=20.5s-21.5s escena 7 · "buy" toca el borde',
                "[media] V1 t=20.4s-21.0s escena 9 · silencio de 0.62s",
                "[alta] QA puerta 'ritmo' fallida: Tramo quieto 3.2 s",
                "repite los últimos vídeos: efectos: 0.571 > 0.34",
                "gancho oscuro o plano: luma 12",
            ],
        }
        self.assertEqual(
            R.fallos(x),
            [
                ("historia negro", "pixeles"),
                ("C1", "pixeles"),
                ("C2", "maqueta"),
                ("V1", "voz"),
                ("ritmo", "maqueta"),
                ("storyboard", "texto"),
                ("gancho", "maqueta"),
            ],
        )
        # pre-13-nov runs carry only the gate names
        self.assertEqual(
            R.fallos({"fallo": "✗ puertas fallidas: storyboard, contraste"}),
            [("storyboard", "texto"), ("contraste", "maqueta")],
        )

    def test_first_full_render_and_what_an_earlier_stage_catches(self):
        sys.path.insert(0, str(RUTA.parents[2] / "tools"))
        import resumen_corridas as R

        pend = {"pendientes": ['[media] C2 t=1s escena 1 · "x" toca el borde']}
        lineas = [
            # static gates stop it in seconds: never reaches the full render
            {
                "ref": "a",
                "t": 1,
                "s": 4,
                "fallo": "✗ puertas fallidas: storyboard",
                "puertas": {"storyboard": 1},
            },
            {
                "ref": "a",
                "t": 2,
                "s": 900,
                "fallo": "✗ --auto",
                "puertas": {"loudness": 9},
                **pend,
            },
            {"ref": "a", "t": 3, "s": 900, "fallo": None, "puertas": {"loudness": 9}},
            {
                "ref": "b",
                "t": 4,
                "s": 900,
                "fallo": "✗ puerta 'loudness' fallida",
                "puertas": {"loudness": 9},
            },
            {
                "ref": "c",
                "t": 5,
                "s": 600,
                "fallo": None,
            },  # old line: no per-gate seconds
            {"ref": "c", "t": 6, "s": 600, "previo": True, "fallo": "✗ x"},
        ]
        e = R.etapas(lineas)
        self.assertEqual((e["completos"], e["completos_mal"]), (4, 2))
        self.assertEqual((e["shorts"], e["primero_ok"]), (3, 1))
        # the C2 run is caught before; loudness only exists on the shipped MP4
        self.assertEqual((e["cazables"], e["primeros_cazables"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
