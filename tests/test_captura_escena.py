"""--auto measures C1 hook, C2 and L1 on one snapshot per scene BEFORE the boceto render (3-dic: every failed
full render carried a layout failure)."""

from __future__ import annotations

import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "video-v2" / "motor"), str(RAIZ / "tools")]
producir = importlib.import_module("producir")
critico = importlib.import_module("critico")


class CapturaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "assets").mkdir()
        (self.tmp / "index.html").write_text("<html></html>", encoding="utf-8")
        (self.tmp / "assets" / "words.json").write_text("[]", encoding="utf-8")
        producir.DETALLES.clear()
        self.puertas = []

    def puerta(self, nombre, ok, detalle, seguir=False):
        self.puertas.append((nombre, ok))
        producir.DETALLES[nombre] = (ok, detalle)

    def correr(self, texto_ok: bool, hoja_ok: bool = True, portada_ok: bool = True):
        with (
            mock.patch.object(
                critico,
                "muestreo_previo",
                return_value={"todos": [1.0], "ocr": [1.0], "textos": []},
            ),
            mock.patch.object(critico, "plan_de_html", return_value={}),
            mock.patch.object(
                critico,
                "cargar_rubrica",
                return_value={"criterios": {"C1": {"nombre": "x", "gancho_s": 2}}},
            ),
            mock.patch.object(producir, "instantes_escena", return_value=[1.0]),
            mock.patch.object(
                producir, "gancho_temprano", return_value=(True, "gancho ok")
            ),
            mock.patch.object(
                producir, "portada_previa", return_value=(portada_ok, "luma 40")
            ),
            mock.patch.object(
                producir, "hoja_previa", return_value=(hoja_ok, "hoja.jpg")
            ),
            mock.patch.object(
                producir,
                "texto_previo",
                return_value=(texto_ok, "[alta] C2 t=1s escena 0 · se pisan"),
            ) as tp,
        ):
            producir.captura_por_escena(self.tmp, {}, {}, self.puerta)
        return tp

    def test_c2_on_the_snapshot_stops_before_the_boceto(self):
        with self.assertRaises(SystemExit) as e:
            self.correr(texto_ok=False)
        self.assertIn("texto", str(e.exception))
        self.assertEqual(
            [n for n, _ in self.puertas], ["gancho", "portada", "hoja", "texto"]
        )

    def test_a_dark_cover_stops_before_the_boceto(self):
        with self.assertRaises(SystemExit) as e:
            self.correr(texto_ok=True, portada_ok=False)
        self.assertIn("portada", str(e.exception))

    def test_published_projects_skip_the_cover_gate(self):
        viejo = self.tmp.parent / "hetty-green"
        with mock.patch.object(producir.puertas, "pide_portada", return_value=False):
            self.correr(texto_ok=True, portada_ok=False)
        self.assertNotIn("portada", [n for n, _ in self.puertas])
        self.assertFalse(producir.puertas.pide_portada({}, viejo))

    def test_all_green_lets_the_boceto_render(self):
        self.correr(texto_ok=True)
        self.assertTrue(all(ok for _, ok in self.puertas))

    def test_no_frames_no_ocr(self):
        with self.assertRaises(SystemExit):
            self.correr(texto_ok=True, hoja_ok=False)
        self.assertEqual([n for n, _ in self.puertas], ["gancho", "portada", "hoja"])

    def test_previo_review_includes_text_collisions(self):
        """revisar_previo now runs the critic's box checks (C2 text on text), not only text over a document."""
        llamado = {}
        pf = importlib.import_module("puertas_final")

        def cajas(frames, *a):
            llamado["frames"] = frames
            return [critico.fallo("C2", "alta", '"A" y "B" se pisan en pantalla', t=1)]

        with (
            mock.patch.object(pf, "revisar_cajas", side_effect=cajas),
            mock.patch.object(critico, "revisar_texto", return_value=[]),
            mock.patch.object(critico, "umbrales", return_value={}),
            mock.patch.object(critico, "ventanas", return_value=[]),
            mock.patch.object(critico, "muestreo_previo", return_value={"textos": []}),
            mock.patch.object(critico, "textos_previstos", return_value=([], [])),
            mock.patch.object(critico, "atenuados", return_value=[]),
            mock.patch("medir_texto.analizar", return_value={}),
        ):
            f = critico.revisar_previo({}, {}, [], [{"t": 1}], {})
        self.assertEqual(llamado["frames"], [{"t": 1}])
        self.assertEqual([x["criterio"] for x in f], ["C2"])
        json.dumps(f)  # goes to qa.json


if __name__ == "__main__":
    unittest.main()
