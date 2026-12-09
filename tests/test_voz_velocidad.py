"""V1 speed before the build: the critic reads wpm from the same words.json (hetty-green 191 = 191,
bitcoin-quantum 174 = 174), so a voice at 202 wpm no longer costs a render to find (hetty-green, 4-dic)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "video-v2" / "motor"), str(RAIZ / "tools")]

import voz


def _words(n: int, dur_s: float) -> list[dict]:
    paso = dur_s / n
    return [
        {
            "text": f"w{k}.",
            "start": round(k * paso, 3),
            "end": round((k + 0.9) * paso, 3),
        }
        for k in range(n)
    ]


class Velocidad(unittest.TestCase):
    def test_dentro_del_rango_pasa(self):
        self.assertIsNone(voz.velocidad_fuera(_words(90, 30)))  # ~180 wpm

    def test_rapida_falla_y_propone_speed(self):
        msg = voz.velocidad_fuera(_words(101, 30))  # ~202 wpm
        self.assertIn("202", msg)
        self.assertIn("voz.speed", msg)

    def test_sin_palabras_falla_sin_romper(self):
        self.assertIn("no medida", voz.velocidad_fuera([]))

    def test_lenta_falla(self):
        self.assertIn("palabras/min", voz.velocidad_fuera(_words(70, 30)))

    def test_speed_corregida_lleva_al_centro_del_rango(self):
        # E33 (leeson-2, 9-dic): 210 wpm reached producir; voz.py now retakes at this speed
        self.assertEqual(voz.speed_corregida({}, _words(105, 30)), 0.83)
        self.assertEqual(voz.speed_corregida({"speed": 0.95}, _words(105, 30)), 0.79)
        self.assertIsNone(voz.speed_corregida({}, []))


if __name__ == "__main__":
    unittest.main()
