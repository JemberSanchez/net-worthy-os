"""E17: a long `puntos` label wrapped under the dot grid (read-janitor, "95 companies")."""

import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "video-v2" / "motor"), str(RAIZ / "tools")]

import construir


def tam(html: str) -> int:
    return int(re.search(r'class="huge" style="[^"]*font-size:(\d+)px', html).group(1))


class EtiquetaPuntos(unittest.TestCase):
    def test_short_label_keeps_full_size(self):
        self.assertEqual(
            tam(construir.m_puntos({"n": 95, "etiqueta": "stocks"}, "s1")), 190
        )

    def test_long_label_shrinks_and_stays_on_one_line(self):
        html = construir.m_puntos({"n": 95, "etiqueta": "companies"}, "s1")
        self.assertLess(tam(html), 190)
        self.assertIn("white-space:nowrap", html)


if __name__ == "__main__":
    unittest.main()
