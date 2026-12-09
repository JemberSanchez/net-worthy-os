"""Gate triage of 9-dec: only what a viewer notices blocks --auto / lote.py (critico.triaje, PUERTAS_AVISO)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "video-v2" / "motor"))
sys.path.insert(0, str(RAIZ / "tools"))

import critico
import resumen_corridas as rc


class TriajeTest(unittest.TestCase):
    def sev(self, cod, sev, det="x"):
        return critico.fallo(cod, sev, det)["severidad"]

    def test_lo_que_ve_el_espectador_bloquea(self):
        self.assertEqual(self.sev("C1", "alta", "cuadros en negro"), "alta")
        self.assertEqual(
            self.sev("L1", "alta", '"X" no se lee (OCR, parecido 0.3)'), "alta"
        )
        self.assertEqual(
            self.sev("A1", "alta", "la voz dice A donde el guion dice B"), "alta"
        )
        self.assertEqual(self.sev("M1", "alta", "loudness -18 LUFS"), "alta")
        self.assertEqual(self.sev("D1", "alta", "cifra sin fuente verificable"), "alta")

    def test_pico_fuera_de_spec_sube_a_alta(self):
        self.assertEqual(
            self.sev("M1", "media", "pico real -0.4 dBTP (objetivo < -1.0)"), "alta"
        )
        self.assertEqual(
            self.sev("M1", "media", "la música tapa la voz en 1 ventana"), "media"
        )

    def test_ritmo_gancho_variedad_y_juicio_son_aviso(self):
        for cod, det in (
            ("R1", "3.1s sin nada nuevo en pantalla"),
            ("G1", "ningún texto legible"),
            ("P1", "repite edición: punch"),
            ("J6", "el texto parece pequeño"),
            ("C1", "gancho oscuro o plano: luma 20"),
        ):
            self.assertEqual(self.sev(cod, "alta", det), "media", cod)
        self.assertEqual(self.sev("C2", "baja", "toca el borde"), "baja")

    def test_historial_releido(self):
        self.assertFalse(
            rc.bloquea(
                "auto", "[media] V1 t=3.0s escena 2 · silencio de 0.6s dentro de frase"
            )
        )
        self.assertFalse(
            rc.bloquea(
                "auto", "[alta] R1 t=3.0s-6.0s escena 2 · 3s sin nada nuevo en pantalla"
            )
        )
        self.assertTrue(
            rc.bloquea("auto", "[alta] C1 t=3.0s escena 2 · cuadros en negro")
        )
        self.assertTrue(
            rc.bloquea("auto", "[media] M1 pico real -0.5 dBTP (objetivo < -1.0)")
        )
        self.assertFalse(rc.bloquea("auto", "[alta] QA puerta 'ritmo' fallida: x"))
        self.assertTrue(rc.bloquea("auto", "[alta] QA puerta 'loudness' fallida: x"))
        self.assertFalse(rc.bloquea("auto", "ritmo: 3.1 s sin cambio visual"))
        self.assertTrue(rc.bloquea("auto", "loudness: -9 LUFS"))
        self.assertFalse(rc.bloquea("repeticion", "mismo final: cta"))
        self.assertFalse(
            rc.bloquea("storyboard", "repite los últimos vídeos: efectos: 0.5 > 0.34")
        )
        self.assertTrue(
            rc.bloquea("storyboard", 'descripción: "$4M" no sale de `cifras`')
        )
        self.assertFalse(
            rc.bloquea("pausas", "voz a 214 palabras/min (fuera de 150-200)")
        )
        self.assertTrue(
            rc.bloquea("pausas", 'silencio de 0.7s sin puntuación tras "a": toma rota')
        )
        self.assertTrue(rc.bloquea("fuentes", "$4M no está en https://x"))


if __name__ == "__main__":
    unittest.main()
