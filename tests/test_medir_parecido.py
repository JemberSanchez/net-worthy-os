"""Tests de tools/medir_parecido.py: el instrumento separa copia, plantilla y vídeo distinto."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(
    0,
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"),
)

import medir_parecido as P

SB_A = {
    "guion": [
        {
            "texto": "This janitor died with eight million dollars. He bought boring companies."
        }
    ],
    "escenas": [
        {"tipo": t} for t in ("foto", "foto", "lista", "tarjetas", "contador3d", "cta")
    ],
    "musica": {"pista": {"commons": "File:Hustle.ogg"}},
    "clips": {"gas": {"pexels": 1}, "mop": {"pexels": 2}},
    "imagenes": {"c": {"commons": "File:Cert.jpg"}},
}


class ComparacionTest(unittest.TestCase):
    def test_un_storyboard_contra_si_mismo_es_identico(self):
        r = P.comparar(SB_A, SB_A)
        self.assertEqual((r["guion"], r["estructura"], r["recursos"]), (1.0, 1.0, 1.0))

    def test_otra_historia_con_la_misma_plantilla(self):
        b = {
            **SB_A,
            "guion": [
                {"texto": "A secretary left seven million to her college in 2010."}
            ],
            "musica": {"pista": {"commons": "File:Other.ogg"}},
            "clips": {"gas": {"pexels": 1}},
            "imagenes": {},
        }
        r = P.comparar(SB_A, b)
        self.assertEqual(r["guion"], 0.0)
        self.assertEqual(r["estructura"], 1.0)  # misma secuencia de escenas = plantilla
        self.assertEqual(
            r["recursos_comunes"], ["clip:1"]
        )  # el mismo clip de Pexels reutilizado

    def test_claves_locales_iguales_con_recursos_distintos_no_cuentan(self):
        b = {**SB_A, "clips": {"gas": {"pexels": 99}, "mop": {"pexels": 98}}}
        self.assertNotIn("clip:1", P.comparar(SB_A, b)["recursos_comunes"])


class VisualTest(unittest.TestCase):
    def test_dhash_estable_ante_recompresion_y_distinto_entre_imagenes(self):
        import cv2

        rng = np.random.default_rng(1)
        a = cv2.GaussianBlur((rng.random((192, 108)) * 255).astype(np.uint8), (0, 0), 6)
        b = cv2.GaussianBlur((rng.random((192, 108)) * 255).astype(np.uint8), (0, 0), 6)
        _ok, enc = cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, 40])
        a2 = cv2.imdecode(enc, cv2.IMREAD_GRAYSCALE)
        ha, ha2, hb = P.dhash(a), P.dhash(a2), P.dhash(b)
        self.assertLessEqual((ha ^ ha2).bit_count(), P.HAMMING_MAX)
        self.assertGreater((ha ^ hb).bit_count(), P.HAMMING_MAX)

    def test_parecido_visual(self):
        self.assertEqual(P.parecido_visual([0b1010, 0xFFFF], [0b1011]), 0.5)
        self.assertEqual(P.parecido_visual([], [1]), 0.0)


class CorpusTest(unittest.TestCase):
    def test_solo_compara_con_la_misma_marca(self):
        with tempfile.TemporaryDirectory() as d:
            raiz = Path(d)
            for nombre, marca in (
                ("yo", None),
                ("otro", None),
                ("ajena", "otra-marca"),
                ("sin_sb", "x"),
            ):
                (raiz / nombre).mkdir()
                if nombre != "sin_sb":
                    (raiz / nombre / "storyboard.json").write_text(
                        json.dumps({**SB_A, "marca": marca})
                    )
            self.assertEqual([p.name for p in P.corpus(raiz / "yo", raiz)], ["otro"])


def _sb(
    guion="A fresh sentence about money today.",
    textos=(),
    ultimo="foto",
    primero="curva",
    pista="File:Otro - Tema.ogg",
    botones=False,
):
    esc = [{"tipo": primero, "titulo": {"texto": t}} for t in textos] or [
        {"tipo": primero}
    ]
    esc.append(
        {"tipo": ultimo, **({"botones": [{"texto": "Team a"}]} if botones else {})}
    )
    return {
        "guion": [{"texto": guion}],
        "escenas": esc,
        "musica": {"pista": {"commons": pista}},
    }


class RepeticionTest(unittest.TestCase):
    def test_caso_real_frase_comun_en_guion_falla(self):
        a = _sb("Here's the part nobody tells you. Rates rose.")
        b = _sb(
            "Profit grew. Here's the part nobody tells you.",
            ultimo="titulo",
            primero="foto",
            pista="File:X - Y.ogg",
        )
        self.assertTrue(any("part nobody" in m for m in P.repeticiones(a, [b])))

    def test_datos_compartidos_no_cuentan_como_frase(self):
        a = _sb("Rates hit three point eight percent. Fine.")
        b = _sb(
            "Saving was three point eight percent. Ok.",
            ultimo="titulo",
            primero="foto",
            pista="File:X - Y.ogg",
        )
        self.assertEqual(P.repeticiones(a, [b]), [])

    def test_texto_de_pantalla_identico_falla(self):
        a = _sb("One thing here.", textos=["Nobody tells you."])
        b = _sb(
            "Other words there.",
            textos=["NOBODY TELLS  YOU."],
            ultimo="titulo",
            primero="foto",
            pista="File:X - Y.ogg",
        )
        self.assertTrue(any("nobody tells you" in m for m in P.repeticiones(a, [b])))

    def test_mismo_final_apertura_o_autor_en_ventana_falla(self):
        b = _sb(
            "Other words there.",
            ultimo="cta",
            botones=True,
            primero="foto",
            pista="File:Kevin MacLeod - A.ogg",
        )
        for a, clave in (
            (_sb("One.", ultimo="cta", botones=True), "final"),
            (_sb("One.", primero="foto"), "apertura"),
            (
                _sb("One.", pista="File:Ghost Dance (MacLeod, Kevin) (ISRC X).oga"),
                "música",
            ),
        ):
            self.assertTrue(any(clave in m for m in P.repeticiones(a, [b])), clave)

    def test_misma_apertura_con_otro_tema_visual_no_repite(self):
        b = _sb("Other words there.", primero="foto")
        a = {**_sb("One.", primero="foto"), "tema": "editorial"}
        self.assertFalse(any("apertura" in m for m in P.repeticiones(a, [b])))

    def test_portada_obligatoria_no_cuenta_como_apertura(self):
        # Since PR #46 every new Short opens with `portada`: compare the scene after it.
        def con_portada(primero):
            sb = _sb("One.", primero=primero)
            return {**sb, "escenas": [{"tipo": "portada"}] + sb["escenas"]}

        a, b, c = con_portada("foto"), con_portada("curva"), con_portada("foto")
        self.assertFalse(any("apertura" in m for m in P.repeticiones(a, [b])))
        self.assertTrue(any("apertura: foto" in m for m in P.repeticiones(a, [c])))

    def test_cola_de_serie_no_cuenta_como_final(self):
        # E34/E35: G-SERIE forces the follow/question tail scene; compare the scene before it.
        def con_cola(antes, cola):
            return {
                "guion": [
                    {"texto": "One."},
                    {"texto": "Part 2 tomorrow. Follow.", "cierre": "seguir"},
                ],
                "escenas": [
                    {"tipo": "portada", "en": "0"},
                    {"tipo": antes, "en": "0:one"},
                    {"tipo": cola, "en": "1"},
                ],
            }

        a = con_cola("contador3d", "titulo")
        self.assertFalse(any("final" in m for m in P.repeticiones(a, [_sb("x.")])))
        self.assertFalse(
            any("final" in m for m in P.repeticiones(a, [con_cola("foto", "titulo")]))
        )
        self.assertTrue(
            any(
                "final: contador3d" in m
                for m in P.repeticiones(a, [_sb("x.", ultimo="contador3d")])
            )
        )

    def test_sellos_fuera_de_ventana_no_fallan_pero_frases_si(self):
        viejo = _sb(
            "Here's the part nobody tells you.",
            ultimo="cta",
            primero="foto",
            pista="File:Kevin MacLeod - A.ogg",
        )
        relleno = [
            _sb(
                f"Sentence number {w} goes.",
                ultimo="titulo",
                primero="lista",
                pista=f"File:{w} - T.ogg",
            )
            for w in "abc"
        ]
        a = _sb(
            "Here's the part nobody tells you.",
            ultimo="cta",
            primero="foto",
            pista="File:Kevin MacLeod - B.ogg",
        )
        m = P.repeticiones(a, relleno + [viejo])
        self.assertEqual(len(m), 1)
        self.assertIn("guion", m[0])

    def test_publicado_sin_formato_exento_y_nuevo_sin_formato_falla(self):
        with tempfile.TemporaryDirectory() as d:
            raiz = Path(d)
            viejo, nuevo = raiz / "viejo", raiz / "nuevo"
            (viejo / "renders").mkdir(parents=True)
            nuevo.mkdir()
            (viejo / "renders" / "viejo-final.mp4").write_bytes(b"x")
            (viejo / "storyboard.json").write_text(json.dumps(_sb()), encoding="utf-8")
            (nuevo / "storyboard.json").write_text(
                json.dumps(_sb("Other words there.", primero="lista")), encoding="utf-8"
            )
            self.assertTrue(P.puerta_repeticion(viejo)[0])
            ok, det = P.puerta_repeticion(nuevo)
            self.assertFalse(ok)
            self.assertIn("formato", det)
            (nuevo / "storyboard.json").write_text(
                json.dumps(
                    {
                        **_sb(
                            "Other words there.",
                            primero="lista",
                            ultimo="lista",
                            pista="File:Z - Z.ogg",
                        ),
                        "formato": "grafica-viva",
                    }
                ),
                encoding="utf-8",
            )
            self.assertTrue(P.puerta_repeticion(nuevo)[0])

    def test_clips_reutilizados_fallan_antes_del_render(self):
        """huang-exit (12-nov): 4 clips of nvidia-weight, P1 recursos 0.5 found only by the critic after a render."""
        with tempfile.TemporaryDirectory() as d:
            raiz = Path(d)
            viejo, nuevo = raiz / "viejo", raiz / "nuevo"
            viejo.mkdir()
            nuevo.mkdir()
            clips = {"a": {"pexels": 1}, "b": {"pexels": 2}}
            (viejo / "storyboard.json").write_text(
                json.dumps({**_sb(), "clips": clips}), encoding="utf-8"
            )
            sb = {
                **_sb(
                    "Other words there.",
                    primero="lista",
                    ultimo="lista",
                    pista="File:Z - Z.ogg",
                ),
                "formato": "x",
            }
            (nuevo / "storyboard.json").write_text(
                json.dumps({**sb, "clips": clips}), encoding="utf-8"
            )
            ok, det = P.puerta_repeticion(nuevo)
            self.assertFalse(ok)
            self.assertIn("recursos", det)
            self.assertIn("clip:1", det)
            (nuevo / "storyboard.json").write_text(
                json.dumps({**sb, "clips": {"c": {"pexels": 3}}}), encoding="utf-8"
            )
            self.assertTrue(P.puerta_repeticion(nuevo)[0])


if __name__ == "__main__":
    unittest.main()
