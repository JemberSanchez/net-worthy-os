"""Compiled storyboard (video-v2/motor/compilar.py): spec -> storyboard.json that the existing gates accept."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "video-v2" / "motor"))
sys.path.insert(0, str(RAIZ / "tools"))

import compilar as C
import construir
import puertas
import social

V2 = RAIZ / "video-v2"
TRES = ("james-howells", "hetty-green", "buffett-1942")


def cargar(ref: str, f: str):
    return json.loads((V2 / ref / f).read_text(encoding="utf-8"))


class AnclaTest(unittest.TestCase):
    def setUp(self):
        self.fr = C.frases_por_linea(
            ["It rose. Then it fell, and it fell hard.", "Done."]
        )

    def test_palabra_a_frase_y_ocurrencia(self):
        self.assertEqual(C.ancla(self.fr[0], "rose", 0), "0:rose")
        self.assertEqual(C.ancla(self.fr[0], "fell", 0), "1:fell")
        # 2nd "fell" in the LINE is the 2nd in sentence 1; 3rd "it" in the line is the 2nd in sentence 1
        self.assertEqual(C.ancla(self.fr[0], "fell#2", 0), "1:fell#2")
        self.assertEqual(C.ancla(self.fr[0], "it#3", 0), "1:it#2")
        self.assertEqual(C.ancla(self.fr[0], "hard$+0.2", 0), "1:hard$+0.2")

    def test_pasan_tal_cual_y_errores(self):
        self.assertEqual(C.ancla(self.fr[0], "1:then", 0), "1:then")
        self.assertEqual(C.ancla(self.fr[0], "1", 0), "1")
        with self.assertRaises(C.SpecError):
            C.ancla(self.fr[0], "banana", 0)

    def test_numero_que_dice_la_linea_es_palabra(self):
        fr = C.frases_por_linea(["Hi.", "By 2009 it was gone."])
        self.assertEqual(C.ancla(fr[1], "2009", 1), "1:2009")

    def test_linea_sin_punto_final(self):
        with self.assertRaises(C.SpecError):
            C.frases_por_linea(["no end"])


class TresStoryboardsTest(unittest.TestCase):
    """The 3 newest published Shorts: spec_de -> compilar validates against their REAL words.json."""

    def test_compilado_valida_con_la_voz_real(self):
        for ref in TRES:
            with self.subTest(ref=ref):
                sb0 = cargar(ref, "storyboard.json")
                sb = C.compilar(C.spec_de(sb0), V2)
                words = cargar(ref, "assets/words.json")
                self.assertEqual(
                    construir.validar(json.loads(json.dumps(sb)), words), []
                )
                self.assertEqual(social.validar(sb), [])
                self.assertEqual(
                    sb["escenas"], sb0["escenas"]
                )  # anchors round-trip exactly
                self.assertEqual(sb["guion"], sb0["guion"])
                self.assertTrue(sb["golpes"] and sb["sonidos"] and sb["calientes"])
                en_escena = {e.get("golpe") for e in sb["escenas"]}
                self.assertFalse(en_escena & set(sb["golpes"]))  # never a hit twice

    def test_sfx_evita_los_ultimos_videos(self):
        cat = construir.catalogo_sfx()
        todos = C.elegir_sfx(cat, set(), "x", 99)
        usados = {(cat[k].get("commons") or k).removeprefix("File:") for k in todos[:3]}
        libres = C.elegir_sfx(cat, usados, "x", 99)
        self.assertFalse(set(todos[:3]) & set(libres))
        self.assertEqual(C.elegir_sfx(cat, usados, "x", 4), libres[:4])  # deterministic
        self.assertNotIn("diegetico", {cat[k].get("rol") for k in todos})


class SubtitulosYAvisoTest(unittest.TestCase):
    def test_gancho_a_media_frase_y_cifra_en_la_ultima(self):
        spec = {
            "ref": "t-x",
            "aviso": ["Not financial advice."],
            "lineas": [
                {"t": "He saved $5 every week", "v": {"tipo": "titulo"}},
                {"t": "for years. Then it grew."},
                {"t": "It hit $9."},
            ],
        }
        sb = C.compilar(spec, V2)
        # sentence 0 is the hook's: no subtitles over it even though line 1 finishes it
        self.assertEqual(sb["subtitulos"], ["1", "2"])
        # the first figure after the hook is in the last sentence: the window ends there, not [2, 2]
        self.assertEqual(sb["aviso"]["ventanas"], [["1", "2"]])

    def test_la_cola_de_serie_conserva_su_cierre(self):
        # G-SERIE/G-CIERRE read `cierre` from the guion: dropping it made the follow tail the "remate"
        spec = {
            "ref": "t-z",
            "lineas": [
                {"t": "He saved for years.", "v": {"tipo": "titulo"}},
                {"t": "Part 2 tomorrow.", "cierre": "seguir"},
            ],
        }
        sb = C.compilar(spec, V2)
        self.assertEqual(sb["guion"][-1]["cierre"], "seguir")
        self.assertEqual(C.spec_de(sb)["lineas"][-1]["cierre"], "seguir")

    def test_la_ventana_del_aviso_nunca_pisa_el_gancho(self):
        spec = {
            "ref": "t-y",
            "aviso": ["Not financial advice."],
            "lineas": [
                {"t": "He saved for years.", "v": {"tipo": "titulo"}},
                {"t": "It hit $9."},
            ],
        }
        self.assertEqual(C.compilar(spec, V2)["aviso"]["ventanas"], [["1", "1"]])


class PortadaTest(unittest.TestCase):
    def setUp(self):
        self.spec = C.spec_de(cargar("james-howells", "storyboard.json"))

    def test_un_short_nuevo_sin_portada_no_compila_y_uno_anterior_si(self):
        sb = C.compilar(self.spec, V2)
        self.assertFalse(puertas.sin_portada(sb, V2 / "james-howells"))
        self.assertTrue(puertas.sin_portada(sb, V2 / "short-nuevo"))

    def test_la_portada_del_spec_es_la_escena_0_y_valida(self):
        v0 = self.spec["lineas"][0]["v"]
        v0[0]["en"] = "quiet"  # line 0's own scene moves after the cover
        cara = next(iter(cargar("james-howells", "storyboard.json")["imagenes"]))
        v0.insert(0, {"tipo": "portada", "img": cara, "cifra": {"texto": "$800M"}})
        sb = C.compilar(self.spec, V2)
        self.assertEqual(sb["escenas"][0], {**v0[0], "en": "0"})
        self.assertEqual(puertas.sin_portada(sb, V2 / "short-nuevo"), [])
        words = cargar("james-howells", "assets/words.json")
        self.assertEqual(construir.validar(json.loads(json.dumps(sb)), words), [])


if __name__ == "__main__":
    unittest.main()
