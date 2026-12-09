"""E24: a revelation's `golpe` also listed in `golpes` doubled the motor riser+thud and buried the voice (bitcoin-quantum M1)."""

import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "video-v2" / "motor"), str(RAIZ / "tools")]

import construir


def _sb(golpes):
    return {
        "golpes": golpes,
        "escenas": [
            {"tipo": "revelacion", "en": "1", "golpe": "1:twelve", "linea1": {"texto": "a"}, "linea2": {"texto": "b"}}
        ],
    }


class GolpeDoble(unittest.TestCase):
    def test_golpe_en_escena_y_en_golpes_bloquea(self):
        with tempfile.TemporaryDirectory() as d:
            e = construir.errores_seleccion(_sb(["1:twelve", "4:billion"]), Path(d))
        self.assertTrue(any("1:twelve" in x and "golpe" in x for x in e), e)

    def test_golpe_solo_una_vez_pasa(self):
        with tempfile.TemporaryDirectory() as d:
            e = construir.errores_seleccion(_sb(["4:billion"]), Path(d))
        self.assertFalse(any("golpe" in x for x in e), e)


if __name__ == "__main__":
    unittest.main()
