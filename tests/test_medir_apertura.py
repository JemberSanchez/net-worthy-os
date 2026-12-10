"""Tests of tools/medir_apertura.py (the opening floor) and its G3 gate, on synthetic arrays."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "video-v2" / "motor"))
sys.path.insert(0, str(RAIZ / "tools"))

import broll
import construir as K
import critico as C
import medir_apertura as ma
import puertas
import puertas_final as pf

RUB = json.loads(
    (RAIZ / "video-v2" / "motor" / "rubrica.json").read_text(encoding="utf-8")
)
PASA = {"luma": 90.0, "colorido": 35.0, "mov_1s": 10.0, "cortes_3s": 1}


def bgr(b: int, g: int, r: int) -> np.ndarray:
    return np.tile(np.array([b, g, r], dtype=np.uint8), (8, 8, 1))


class ColoridoTest(unittest.TestCase):
    def test_grey_has_zero_colourfulness(self):
        self.assertEqual(ma.colorido(bgr(128, 128, 128)), 0.0)

    def test_flat_red_is_only_the_mean_term(self):
        # rg = 255, yb = 127.5, no spread: 0.3 * hypot(255, 127.5)
        self.assertAlmostEqual(
            ma.colorido(bgr(0, 0, 255)), 0.3 * np.hypot(255, 127.5), 6
        )

    def test_half_red_half_blue_counts_the_spread(self):
        f = np.concatenate([bgr(0, 0, 255), bgr(255, 0, 0)])
        self.assertGreater(ma.colorido(f), ma.colorido(bgr(0, 0, 255)))


class LumaTest(unittest.TestCase):
    def test_matches_bt601_on_pure_channels(self):
        self.assertAlmostEqual(ma.luma(bgr(0, 255, 0)), 0.587 * 255, 6)
        self.assertAlmostEqual(ma.luma(bgr(255, 255, 255)), 255.0, 6)


class MovimientoTest(unittest.TestCase):
    def test_still_frames_have_no_motion(self):
        self.assertEqual(ma.movimiento_1s([np.full((60, 34), 50, np.uint8)] * 10), 0.0)

    def test_only_the_first_second_counts(self):
        # 5 fps: frames 0..5 alternate by 20, then the rest jump by 200 and must be ignored
        fr = [np.full((60, 34), 50 + 20 * (i % 2), np.uint8) for i in range(6)]
        fr += [np.full((60, 34), 255 * (i % 2), np.uint8) for i in range(10)]
        self.assertEqual(ma.movimiento_1s(fr, fps=5), 20.0)

    def test_single_frame_is_zero_not_nan(self):
        self.assertEqual(ma.movimiento_1s([np.zeros((60, 34), np.uint8)]), 0.0)


class CortesTest(unittest.TestCase):
    def test_counts_cuts_up_to_three_seconds_inclusive(self):
        self.assertEqual(ma.cortes_hasta([0.0, 1.2, 3.0, 3.1, 9.0]), 2)


class EscenaMinTest(unittest.TestCase):
    def test_min_scene_len_is_half_a_second_at_any_fps(self):
        # E41: the default 15 frames hid a 0.9 s cut on the 10 fps draft
        self.assertEqual(ma.escena_min(30), 15)  # the study's setting, unchanged
        self.assertEqual(ma.escena_min(10), 5)
        self.assertEqual(ma.escena_min(1), 1)


class SueloTest(unittest.TestCase):
    def test_rubric_g3_matches_the_cli_floor(self):
        g3 = {k: v for k, v in RUB["criterios"]["G3"].items() if k != "nombre"}
        self.assertEqual(g3, ma.SUELO)

    def test_passing_opening_has_no_failures(self):
        self.assertEqual(ma.bajo_suelo(PASA), [])

    def test_study_median_fails_every_measure(self):
        ours = {"luma": 57.25, "colorido": 16.35, "mov_1s": 3.25, "cortes_3s": 0}
        self.assertEqual(
            [x[0] for x in ma.bajo_suelo(ours)],
            ["luma", "colorido", "mov_1s", "cortes_3s"],
        )

    def test_threshold_itself_passes(self):
        self.assertEqual(
            ma.bajo_suelo({"luma": 75, "colorido": 30, "mov_1s": 8, "cortes_3s": 1}), []
        )


class PuertaG3Test(unittest.TestCase):
    def test_short_under_floor_blocks(self):
        u = C.umbrales(RUB, {})
        f = pf.revisar_apertura({**PASA, "colorido": 12.0}, u, C.fallo)
        self.assertEqual(len(f), 1)
        self.assertEqual((f[0]["criterio"], f[0]["severidad"]), ("G3", "alta"))
        self.assertIn("colorido 12.0 (mín. 30)", f[0]["detalle"])

    def test_long_form_is_exempt(self):
        u = C.umbrales(RUB, {"tipo_video": "largo"})
        dark = {"luma": 20.0, "colorido": 0.0, "mov_1s": 0.0, "cortes_3s": 0}
        self.assertEqual(pf.revisar_apertura(dark, u, C.fallo), [])


# ---- the opening defaults that make new Shorts clear the floor by construction (construir / broll / puertas)

W = [
    {"text": x, "start": i * 0.5, "end": i * 0.5 + 0.4}
    for i, x in enumerate(
        [
            "He",
            "died",
            "with",
            "eight",
            "million",
            "dollars.",
            "No",
            "big",
            "salary.",
            "Team",
            "skill,",
            "or",
            "team",
            "time?",
        ]
    )
]


def sb_nuevo(ref: str = "nuevo-short", clip: dict | None = None) -> dict:
    return {
        "ref": ref,
        "imagenes": {"cara": {"commons": "File:X.jpg"}},
        "clips": {"calle": clip if clip is not None else {"pexels": 1, "desde": 0}},
        "aviso": {"lineas": ["Not financial advice"]},
        "cifras": [{"dato": "$8 million", "fuente": "https://example.org"}],
        "subtitulos": ["1", "1"],
        "escenas": [
            {
                "tipo": "portada",
                "en": "0",
                "img": "cara",
                "cifra": {"texto": "$8 million"},
            },
            {"tipo": "foto", "en": "0:dollars", "clip": "calle"},
            {
                "tipo": "lista",
                "en": "1",
                "icono": "x",
                "items": [{"texto": "No big salary", "en": "1"}],
            },
        ],
    }


class AperturaPorConstruccionTest(unittest.TestCase):
    def test_new_short_cuts_to_footage_inside_the_first_second(self):
        p = K.plan(sb_nuevo(), W)
        self.assertEqual(p["escenas"][1]["t0"], K.PORTADA_MAX_S)
        self.assertEqual(p["escenas"][0]["t1"], round(K.PORTADA_MAX_S + 0.02, 3))
        clip = next(f for f in p["fotos"] if f.get("clip") == "calle")
        self.assertEqual((clip["t0"], clip["modo"]), (K.PORTADA_MAX_S, "apertura"))

    def test_published_short_keeps_its_page(self):
        p = K.plan(sb_nuevo(ref="volcker-cut"), W)
        self.assertEqual(
            p["escenas"][1]["t0"], round(2.5 - K.PRE, 3)
        )  # "dollars." at 2.5 s
        clip = next(f for f in p["fotos"] if f.get("clip") == "calle")
        self.assertEqual(clip["modo"], "color")
        self.assertEqual(p["fotos"][0]["archivo"], "cara-portada-g0.5")

    def test_opening_grade_is_brighter_and_never_vignetted(self):
        f = broll.filtro("apertura", False)
        self.assertIn(broll.GRADO_APERTURA, f)
        self.assertNotIn("vignette", f)
        self.assertIn(
            "vignette", broll.filtro("color", False)
        )  # the brand grade, after the opening

    def test_scene_1_must_be_colour_footage(self):
        nuevo = Path("nuevo-short")
        self.assertEqual(puertas.apertura_sin_metraje(sb_nuevo(), nuevo), [])
        quieta = sb_nuevo()
        quieta["escenas"][1] = {"tipo": "foto", "en": "0:dollars", "img": "cara"}
        self.assertEqual(len(puertas.apertura_sin_metraje(quieta, nuevo)), 1)
        duo = sb_nuevo(clip={"pexels": 1, "duotono": True})
        self.assertEqual(len(puertas.apertura_sin_metraje(duo, nuevo)), 1)
        self.assertEqual(
            puertas.apertura_sin_metraje(quieta | {"ref": "leeson-1"}, nuevo), []
        )

    def test_black_and_white_cover_is_toned_over_the_floor(self):
        grad = np.tile(
            np.linspace(20, 235, 256, dtype=np.uint8)[:, None, None], (1, 64, 3)
        )
        self.assertLess(ma.colorido(grad[..., ::-1]), K.PORTADA_GRIS)
        self.assertGreaterEqual(ma.colorido(K.virar(grad)[..., ::-1]), 30)

    def test_dull_flat_cover_is_raised_over_both_floors(self):
        """E42/E43: the gamma-lifted warsh portrait gave colourfulness 21.6, rata grey std 40."""
        rng = np.random.default_rng(0)
        g = rng.normal(150, 38, (320, 240, 1))  # warsh: std 38.5
        dull = np.clip(np.concatenate([g + 16, g, g - 12], axis=2), 0, 255).astype(
            np.uint8
        )
        crop = K.recorte_visible(dull, (0.5, 0.3), 1.6)
        self.assertLess(ma.colorido(crop[..., ::-1]), 30)
        r = K.realzar(dull, (0.5, 0.3), 1.6)
        rc = K.recorte_visible(r, (0.5, 0.3), 1.6)
        self.assertGreaterEqual(ma.colorido(rc[..., ::-1]), K.PORTADA_COLORIDO_OBJ)
        self.assertGreaterEqual(ma.luma(rc[..., ::-1]), 75)
        gris = rc.astype(float) @ [0.299, 0.587, 0.114]
        self.assertGreaterEqual(gris.std(), K.PORTADA_STD_OBJ)

    def test_vivid_cover_is_left_alone(self):
        rng = np.random.default_rng(1)
        paleta = np.array([[255, 0, 0], [0, 0, 255], [255, 255, 0], [0, 0, 0]], np.uint8)
        viva = paleta[rng.integers(0, 4, (320, 180))]
        self.assertTrue((K.realzar(viva) == viva).all())


if __name__ == "__main__":
    unittest.main()
