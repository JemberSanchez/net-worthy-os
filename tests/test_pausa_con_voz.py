"""E19/E23: "The NSA," is spelled N-S-A; the aligner ends the word at 0.6 s while the letters run to ~1.0 s, so
V1 flagged 0.5 s of real voice as a pause. With the energy detector a gap that still has voice is no pause."""

import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "tools")]

import medir_voz

WORDS = [
    {"text": "The", "start": 0.37, "end": 0.485},
    {"text": "NSA,", "start": 0.485, "end": 0.6},
    {"text": "America's", "start": 1.1, "end": 1.64},
]


class PausaConVoz(unittest.TestCase):
    def test_hueco_con_voz_no_es_pausa(self):
        r = medir_voz.medir(WORDS, voz_en=lambda a, b: a < 0.95)
        self.assertEqual(r["pausas"], [])

    def test_hueco_mudo_si_es_pausa(self):
        r = medir_voz.medir(WORDS, voz_en=lambda a, b: False)
        self.assertEqual([p["tras"] for p in r["pausas"]], ["NSA,"])

    def test_sin_detector_igual_que_antes(self):
        self.assertEqual(len(medir_voz.medir(WORDS)["pausas"]), 1)


if __name__ == "__main__":
    unittest.main()
