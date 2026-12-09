"""Cover scene (palanca A, 9-dic): frame 0 = real face close up + one figure, moving, with the voice on.
29 published Shorts opened dark, empty and still ("se quedaron" median 0.36)."""

from __future__ import annotations

import copy
import importlib
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "video-v2" / "motor"), str(RAIZ / "tools")]
c = importlib.import_module("construir")
puertas = importlib.import_module("puertas")
producir = importlib.import_module("producir")
guionista = importlib.import_module("guionista")
edicion = importlib.import_module("edicion")

CALIB = json.loads(
    (RAIZ / "tests" / "fixtures" / "portada_publicados.json").read_text(
        encoding="utf-8"
    )
)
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
SB = {
    "imagenes": {"cara": {"commons": "File:X.jpg"}, "foto1": {"commons": "File:Y.jpg"}},
    "aviso": {"lineas": ["Not financial advice"]},
    "cifras": [{"dato": "$8 million", "fuente": "https://example.org"}],
    "subtitulos": ["1", "1"],
    "escenas": [
        {"tipo": "portada", "en": "0", "img": "cara", "cifra": {"texto": "$8 million"}},
        {"tipo": "foto", "en": "0:dollars", "img": "foto1"},
        {
            "tipo": "lista",
            "en": "1",
            "icono": "x",
            "items": [{"texto": "No big salary", "en": "1"}],
        },
        {
            "tipo": "cta",
            "en": "2",
            "a": {"texto": "Skill", "en": "2:skill"},
            "b": {"texto": "Time", "en": "2:time"},
        },
    ],
}


def sb(**escena0):
    d = copy.deepcopy(SB)
    d["escenas"][0].update(escena0)
    return d


class EscenaTest(unittest.TestCase):
    def test_cover_zooms_on_its_face_from_frame_0(self):
        p = c.plan(sb(), W)
        f = p["fotos"][0]
        self.assertEqual(
            (f["t0"], p["escenas"][0]["t0"], f["capa"]), (0.0, 0.0, "portada")
        )
        self.assertEqual(f["cam"]["a"]["scale"], c.ZOOM_PORTADA)
        self.assertGreater(f["cam"]["b"]["scale"], f["cam"]["a"]["scale"])
        self.assertEqual(
            f["cam"]["ease"], "power2.out"
        )  # most of the motion inside the gate's 0.5 s
        self.assertEqual(f["archivo"], f"cara-portada-g{c.GAMMA_PORTADA:g}")

    def test_face_goes_to_the_upper_third_without_uncovering_the_top(self):
        dy = lambda **e: c.plan(sb(**e), W)["fotos"][0]["cam"]["a"]["y"]
        self.assertEqual(
            dy(foco=[0.5, 0.24], zoom=1.6), round((c.CARA_Y - 0.24) * 1920)
        )
        # face near the image top: scaled by 1.6 around 10 %, moving it to 33 % would show an empty strip
        self.assertEqual(dy(foco=[0.5, 0.1], zoom=1.6), round((0.16 - 0.1) * 1920))
        # face low in the image: moving it up to 33 % would uncover the bottom; bottom edge stays at 1
        self.assertEqual(
            dy(foco=[0.5, 0.8], zoom=1.6), round((1 - 0.8 - 0.2 * 1.6) * 1920)
        )

    def test_series_never_lands_on_the_cover(self):
        # 9-dec (lever B): the series is a static chip in #brand; no timed stamp, no sound logo
        d = sb()
        d["serie"] = {"nombre": "Rich Women", "ep": 2}
        p = c.plan(d, W)
        self.assertNotIn("t0", p["serie"])
        self.assertFalse(any("logo" in f for f, _, _ in c.lista_sfx(p)))

    def test_only_the_figure_and_nothing_animates_it_in(self):
        html = c.MARKUP["portada"](sb()["escenas"][0], "s0")
        self.assertIn("$8 million", html)
        self.assertEqual(html.count("<div id="), 1)
        self.assertIn(
            "portada() {}",
            (RAIZ / "video-v2" / "motor" / "motor.js").read_text(encoding="utf-8"),
        )
        capa = c._capa_html(c.plan(sb(), W)["fotos"][0], 0)
        self.assertIn(c.SOMBRA_PORTADA, capa)
        self.assertIn("transform-origin:50% 30%", capa)

    def test_validar_accepts_it_and_rejects_it_late_or_without_a_figure(self):
        self.assertEqual([e for e in c.validar(sb(), W) if "portada" in e], [])
        sin_cifra = sb()
        del sin_cifra["escenas"][0]["cifra"]
        self.assertTrue(any("portada" in e for e in c.validar(sin_cifra, W)))
        tarde = sb()
        tarde["escenas"][0], tarde["escenas"][1] = (
            tarde["escenas"][1],
            tarde["escenas"][0],
        )
        tarde["escenas"][0]["en"], tarde["escenas"][1]["en"] = "0", "0:dollars"
        self.assertTrue(any("solo la escena 0" in e for e in c.validar(tarde, W)))
        for malo in ({"foco": 0.3}, {"foco": [0.5, 1.4]}, {"zoom": "1.6"}):
            self.assertTrue(any("portada" in e for e in c.validar(sb(**malo), W)), malo)

    def test_edicion_keeps_the_cover_camera(self):
        p = c.plan(sb(), W)
        antes = copy.deepcopy(p["fotos"][0]["cam"])
        edicion.asignar_camara(
            p["fotos"], p["escenas"], {"camara": list(edicion.CAMARA)}
        )
        self.assertEqual(p["fotos"][0]["cam"], antes)
        self.assertNotEqual(p["fotos"][1].get("cam_id"), None)


class ObligatoriaTest(unittest.TestCase):
    def test_new_short_needs_it_published_and_long_form_do_not(self):
        sin = {"escenas": [{"tipo": "foto"}]}
        self.assertTrue(puertas.sin_portada(sin, Path("x") / "nuevo"))
        self.assertEqual(puertas.sin_portada(sb(), Path("x") / "nuevo"), [])
        self.assertEqual(puertas.sin_portada(sin, Path("x") / "hetty-green"), [])
        self.assertEqual(
            puertas.sin_portada({**sin, "tipo_video": "largo"}, Path("x") / "nuevo"), []
        )

    def test_no_caption_over_the_cover(self):
        self.assertEqual(puertas.portada_sola(c.plan(sb(), W)), [])
        d = sb()
        d["subtitulos"] = ["0", "1"]
        self.assertIn("portada", puertas.portada_sola(c.plan(d, W))[0])


class PuertaTest(unittest.TestCase):
    def test_all_29_published_fail_and_28_without_counting_the_figure(self):
        visual = 0
        for x in CALIB["publicados"]:
            ok, det = producir.veredicto_portada(None, x, x["textos"], x["voz"])
            self.assertFalse(ok, x["ref"])
            visual += any(k in det for k in ("oscura", "plana", "quieta", "voz tarde"))
        self.assertGreaterEqual(visual, 28)

    def test_the_hetty_cover_passes_on_its_snapshot(self):
        h = CALIB["hetty_portada"]
        ok, det = producir.veredicto_portada(
            h["cifra"], h, h["textos"], h["voz"], producir.GANCHO_MARGEN_LUMA
        )
        self.assertTrue(ok, det)

    def test_each_criterion_fails_on_its_own(self):
        h = CALIB["hetty_portada"]
        casos = {
            "no se lee": ("$9 million", h, h["voz"]),
            "oscura": (h["cifra"], {**h, "luma": 40.0}, h["voz"]),
            "plana": (h["cifra"], {**h, "contraste": 20.0}, h["voz"]),
            "quieta": (
                h["cifra"],
                {**h, "mov": 2.6},
                h["voz"],
            ),  # ronald-wayne's still opening
            "voz tarde": (h["cifra"], h, 0.36),  # Kokoro's untrimmed whole take
        }
        for motivo, (cifra, m, voz) in casos.items():
            ok, det = producir.veredicto_portada(cifra, m, h["textos"], voz)
            self.assertFalse(ok, motivo)
            self.assertIn(motivo, det)

    def test_figure_read_as_s_or_split_in_lines_still_matches(self):
        h = CALIB["hetty_portada"]
        ok, _ = producir.veredicto_portada(
            "$100 million", h, ["S100", "MILLION"], h["voz"]
        )
        self.assertTrue(ok)


class GuionTest(unittest.TestCase):
    def portada(self, texto):
        return guionista._puerta_portada(
            [{"texto": texto}, {"texto": "Then she bought bonds."}]
        )

    def test_name_and_figure_in_the_first_five_words(self):
        self.assertTrue(
            self.portada("Hetty Green had $100 million and lived cheap.")["ok"]
        )
        self.assertTrue(self.portada("Twenty-three percent of Amazon's sales.")["ok"])

    def test_missing_either_fails(self):
        r = self.portada(
            "Hetty Green, the richest woman in America, lived cheaper than you."
        )
        self.assertFalse(r["ok"])
        self.assertIn("cifra", r["detalle"])
        self.assertFalse(self.portada("Six point three billion dollars, gone.")["ok"])
        # a sentence opener is not a name: "That's" after a full stop
        self.assertFalse(
            self.portada("Nineteen point seven percent. That's the rate.")["ok"]
        )

    def test_long_form_is_not_gated(self):
        ids = [
            p["id"]
            for p in guionista.puertas(["x"] * 3, tipo_video="largo", capitulos=[])
        ]
        self.assertNotIn("G-PORTADA", ids)


if __name__ == "__main__":
    unittest.main()
