"""texto_placa: every text line on its own plate, so legibility holds over ANY footage (L1/E9/E22).

The guarantee is computed, not eyeballed: each theme's text colours over its plate composited on pure
white and pure black. Body text (ink, mute) >= 4.5:1; accents (gold/green/red, only used on large
type) >= 3:1, the WCAG AA large-text bar the contrast gate enforces.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "video-v2" / "motor"), str(RAIZ / "tools")]

import construir as c

TPL = (c.MOTOR / "plantilla.tpl").read_text(encoding="utf-8")
CSS = (c.MOTOR / "plantilla-placa.css").read_text(encoding="utf-8")


def _lum(h: str) -> float:
    v = [int(h[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def _ratio(a: str, b: str) -> float:
    x, y = sorted((_lum(a), _lum(b)))
    return (y + 0.05) / (x + 0.05)


def _vars(selector: str) -> dict[str, str]:
    bloque = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", TPL).group(1)
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-f]{6})", bloque))


def _placa(selector: str) -> tuple[tuple[int, ...], float]:
    m = re.search(
        re.escape(selector)
        + r"[^{]*\{[^}]*background:\s*rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)",
        CSS,
    )
    return tuple(int(x) for x in m.groups()[:3]), float(m.group(4))


def _peor(texto: str, placa: tuple[tuple[int, ...], float]) -> float:
    rgb, a = placa
    return min(
        _ratio(texto, "#" + "".join(f"{round(a * x + (1 - a) * u):02x}" for x in rgb))
        for u in (0, 255)
    )


class Contraste(unittest.TestCase):
    def test_cada_color_de_cada_tema_se_lee_sobre_cualquier_fondo(self):
        base = _vars(":root")
        temas = {
            "oscuro": (base, _placa(".pl")),
            "editorial": ({**base, **_vars("#root.editorial")}, _placa(".pl")),
            "claro": ({**base, **_vars("#root.claro")}, _placa("#root.claro .pl")),
        }
        fallos = []
        for tema, (v, placa) in temas.items():
            colores = {
                "ink": v["ink"],
                "mute": v["mute"],
                "gold": v["gold"],
                "green": v["green"],
                "red": v["red-txt"],
            }
            for nombre, hexa in colores.items():
                minimo = 4.5 if nombre in ("ink", "mute") else 3.0
                r = _peor(hexa, placa)
                if r < minimo:
                    fallos.append(f"{tema}/{nombre} {r:.2f} < {minimo}")
        self.assertEqual(fallos, [])

    def test_papel_editorial_usa_la_placa_clara(self):
        self.assertEqual(_placa(".scene.papel .pl"), _placa("#root.claro .pl"))

    def test_contadores_claros_llevan_placa_clara(self):
        for sel in ("#root.claro .yr", ".scene.papel .money"):
            self.assertEqual(_placa(sel), _placa("#root.claro .pl"), sel)


class Ancho(unittest.TestCase):
    def test_la_placa_no_quita_ancho_al_texto(self):
        """E17 (james-howells): 0.22em of side padding cost a 210 px title ~92 px, so 24-27 letter titles
        wrapped into 3-4 lines and ran into the kicker. A matching negative margin keeps the wrap of a page
        without plates; the plate overhangs instead."""
        regla = re.search(r"(?m)^\.pl\s*\{([^}]*)\}", CSS).group(1)
        lado = re.search(r"padding:\s*[\d.]+em\s+([\d.]+em)", regla).group(1)
        self.assertRegex(regla, rf"margin:\s*0\s+-{re.escape(lado)}\s*;")


class Marcado(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, c, "_PLACA", False)

    def test_txt_envuelve_solo_con_placa(self):
        self.assertEqual(c.txt("a *b*"), 'a <span class="gold">b</span>')
        c._PLACA = True
        self.assertEqual(
            c.txt("a *b*"), '<span class="pl">a <span class="gold">b</span></span>'
        )

    def test_publicar_no_cambia_la_placa(self):
        """A ref entering data/omega.sqlite must not change its page: 5 Dec 2-4 Shorts lost their plate (9-dic)."""
        import guionista

        sb = {"ref": "nueva"}
        with mock.patch.object(guionista, "refs_publicadas", return_value=["nueva"]):
            self.assertTrue(c.con_placa(sb))
        self.assertTrue(c.con_placa(sb))
        self.assertFalse(c.con_placa({**sb, "texto_placa": False}))


if __name__ == "__main__":
    unittest.main()


class PlacaNoRecortaTest(unittest.TestCase):
    def test_cap_includes_the_overhang(self):
        """E45: in the cover's shrink-to-fit figure, max-width 100% equalled the text, cut the padding and
        "1¢" spilled off its plate (browser: 1 of 17 plates overflowed, 0 with the overhang)."""
        pl = re.search(r"\.pl\s*\{([^}]*)\}", CSS).group(1)
        self.assertIn("max-width: calc(100% + 0.44em)", pl)
        self.assertIn("margin: 0 -0.22em", pl)
