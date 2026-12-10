"""Follow engine (9-dec): umbrella series episodes, 2-part stories, closing question, publish links,
and the subs-per-1,000-views report."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "video-v2" / "motor"))

import guionista as G
import producir
import serie as S

from omega import cli, config, publish
from omega.creative import production_dna
from omega.reasoning import store


def _proy(raiz: Path, nombre: str, sr: dict | None = None, **extra) -> Path:
    p = raiz / nombre
    p.mkdir(parents=True, exist_ok=True)
    (p / "storyboard.json").write_text(
        json.dumps({"ref": nombre, **({"serie": sr} if sr else {}), **extra}),
        encoding="utf-8",
    )
    return p


def _sr(ep: int, parte: int | None = None) -> dict:
    return {
        "nombre": S.SERIE,
        "ep": ep,
        **({"parte": parte, "partes": 2} if parte else {}),
    }


class SiguienteTest(unittest.TestCase):
    def test_alterna_dos_partes_y_una_pieza(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            _proy(
                r, "viejo", {"nombre": "Quiet Millionaires", "ep": 4}
            )  # other series: ignored
            self.assertEqual(S.siguiente(r / "a"), _sr(1, 1))  # opens in 2 parts
            _proy(r, "a", _sr(1, 1))
            self.assertEqual(S.siguiente(r / "b"), _sr(1, 2))  # Part 2 is owed first
            _proy(r, "b", _sr(1, 2))
            self.assertEqual(S.siguiente(r / "c"), _sr(2))  # then one piece
            _proy(r, "c", _sr(2))
            self.assertEqual(S.siguiente(r / "d"), _sr(3, 1))
            self.assertEqual(
                S.siguiente(r / "a"), _sr(1, 1)
            )  # an assigned episode is kept
            self.assertEqual(S.otra_parte(r / "a"), r / "b")
            self.assertIsNone(S.otra_parte(r / "c"))

    def test_tema_de_banco_no_es_la_parte2_de_otra_historia(self):
        # 9-dec batch: a mechanism produced in parallel became "Part 2" of fed-raises
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            (r / "mecanismos.json").write_text(
                json.dumps([{"ref": "subasta"}]), encoding="utf-8"
            )
            _proy(r, "fed", _sr(1, 1))
            # its own story, and one piece: no second promise while Part 2 is owed
            self.assertEqual(S.siguiente(r / "subasta"), _sr(2))
            _proy(r, "subasta", _sr(2))
            self.assertEqual(S.siguiente(r / "fed-2"), _sr(1, 2))  # still owed


class TextosTest(unittest.TestCase):
    def test_titulo_chip_y_etiqueta(self):
        sr = _sr(7, 1)
        self.assertEqual(S.chip(sr), "The Money Files · EP 7 · 1/2")
        self.assertEqual(
            S.titulo("He hid £827M", sr), "He hid £827M | The Money Files #7 · Part 1/2"
        )
        largo = S.titulo("x" * 120, sr)
        self.assertEqual(len(largo), 100)
        self.assertTrue(largo.endswith("… | The Money Files #7 · Part 1/2"))
        self.assertEqual(S.titulo("T", None), "T")

    def test_pregunta_binaria(self):
        for t in ("Would you have sold?", "Genius or fool?", "Is he a villain?"):
            self.assertTrue(S.es_binaria(t), t)
        for t in ("What would you do?", "Would you have sold.", "Why did he stay?"):
            self.assertFalse(S.es_binaria(t), t)

    def test_enlazar_es_idempotente(self):
        d = "The Money Files · Ep. 7 · Part 2/2\n\nThe story."
        una = S.enlazar(d, _sr(7, 2), "abc")
        self.assertEqual(
            una,
            "The Money Files · Ep. 7 · Part 2/2\nPart 1: https://youtu.be/abc\n\nThe story.",
        )
        self.assertEqual(S.enlazar(una, _sr(7, 2), "abc"), una)
        self.assertEqual(S.enlazar(d, _sr(7), "abc"), d)  # one piece: nothing to link

    def test_adn(self):
        self.assertEqual(
            S.adn(_sr(3, 1)),
            {"serie": S.SERIE, "episodio": 3, "parte": 1, "cta_type": "follow_part2"},
        )
        self.assertEqual(S.adn(_sr(4))["cta_type"], "binary_question")
        self.assertEqual(S.adn({"nombre": "Quiet Millionaires", "ep": 1}), {})


CUERPO = [
    {"id": "h", "texto": "Nick Leeson, a trader at Barings, hid a loss."},
    {"id": "g", "texto": "Then the loss hit one billion.", "giro": True},
]


def _g_serie(frases, sr):
    return next(p for p in G.puertas(frases, serie=sr) if p["id"] == "G-SERIE")


class PuertaSerieTest(unittest.TestCase):
    def test_parte1_acaba_en_giro_y_pide_seguir(self):
        cta = {
            "id": "c",
            "texto": "Part 2 tomorrow. Follow so you don't miss it.",
            "cierre": "seguir",
        }
        self.assertTrue(_g_serie([*CUERPO, cta], _sr(1, 1))["ok"])
        sin_cola = _g_serie(CUERPO, _sr(1, 1))
        self.assertFalse(sin_cola["ok"])
        self.assertIn("seguir", sin_cola["detalle"])
        sin_giro = [CUERPO[0], {"id": "x", "texto": "He kept quiet."}, cta]
        self.assertIn("giro", _g_serie(sin_giro, _sr(1, 1))["detalle"])
        larga = {
            **cta,
            "texto": "Part 2 is coming tomorrow so please follow the channel now.",
        }
        self.assertIn("≤9", _g_serie([*CUERPO, larga], _sr(1, 1))["detalle"])

    def test_una_pieza_y_parte2_cierran_con_pregunta_binaria(self):
        q = {"id": "q", "texto": "Would you have stayed?", "cierre": "pregunta"}
        self.assertTrue(_g_serie([*CUERPO, q], _sr(2))["ok"])
        abierta = {**q, "texto": "What would you have done?"}
        self.assertFalse(_g_serie([*CUERPO, abierta], _sr(2))["ok"])
        # Part 2: the first sentence is a recap of <= 2 s
        self.assertIn("resumen", _g_serie([*CUERPO, q], _sr(1, 2))["detalle"])
        recap = [{"id": "r", "texto": "He hid one billion."}, *CUERPO[1:], q]
        self.assertTrue(_g_serie(recap, _sr(1, 2))["ok"])

    def test_la_cola_no_gasta_cifras(self):
        cta = {
            "id": "c",
            "texto": "Part 2 tomorrow. Follow so you don't miss it.",
            "cierre": "seguir",
        }
        tres = [
            {"id": "a", "texto": "Leeson hid £827 million in account 88888."},
            {"id": "b", "texto": "Then it hit one billion."},
            cta,
        ]
        cifras = next(
            p for p in G.puertas(tres, serie=_sr(1, 1)) if p["id"] == "G-CIFRAS"
        )
        self.assertTrue(
            cifras["ok"], cifras["detalle"]
        )  # "2" is the series' text, not a story figure

    def test_sin_serie_no_hay_puerta(self):
        self.assertNotIn("G-SERIE", [p["id"] for p in G.puertas(CUERPO)])

    def test_el_remate_es_lo_anterior_a_la_cola(self):
        q = {"id": "q", "texto": "Would you have sold?", "cierre": "pregunta"}
        fin = {"id": "f", "texto": "Leeson kept trading.", "giro": True}
        fs = [CUERPO[0], fin, q]
        self.assertEqual(G.tipo_cierre(fs), "afirmacion")  # not "pregunta"
        bucle = next(p for p in G.puertas(fs) if p["id"] == "G-BUCLE")
        self.assertTrue(bucle["ok"])  # "leeson" links the hook and the remate
        final = next(p for p in G.patrones_v3(fs) if p["id"] == "P-FINAL")
        self.assertTrue(final["ok"])

    def test_puerta_guion_exige_la_serie_en_shorts_nuevos(self):
        with tempfile.TemporaryDirectory() as d:
            p = _proy(Path(d), "nuevo", guion=CUERPO, formato="expediente")
            ok, detalle = G.puerta_guion(p, publicados=[])
            self.assertFalse(ok)
            self.assertIn("G-SERIE: falta `serie`", detalle)

    def test_reglas_anuncian_el_modo(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            txt = G.reglas(r / "nuevo", publicados=[], curvas={})
            self.assertIn("The Money Files #1 · Part 1/2", txt)
            self.assertIn("PARTE 1 de 2", txt)
            _proy(r, "p1", _sr(1, 1))
            self.assertIn("PARTE 2 de 2 (Parte 1: p1)", S.reglas(r / "nuevo"))


class ProducirTest(unittest.TestCase):
    def test_comentario_y_descripcion_de_la_serie(self):
        q = {"id": "q", "texto": "Would you have sold?", "cierre": "pregunta"}
        sb = {"serie": _sr(4), "guion": [*CUERPO, q]}
        c = producir.comentario(sb)
        self.assertTrue(c.startswith("Would you have sold? Reply with one word"))
        self.assertIn("The Money Files · Ep. 5 is next", c)
        p1 = {"serie": _sr(4, 1), "guion": [*CUERPO, {**q, "cierre": "seguir"}]}
        self.assertIn("Part 2 drops tomorrow", producir.comentario(p1))
        with tempfile.TemporaryDirectory() as d:
            desc = producir.descripcion(
                {**p1, "publicacion": {"descripcion": "D."}}, Path(d)
            )
        self.assertTrue(desc.startswith("The Money Files · Ep. 4 · Part 1/2\n\nD."))


class FakeYT:
    def __init__(self, snippet):
        self.snippet, self.updates = snippet, []

    def videos(self):
        return self

    def list(self, **kw):
        return mock.Mock(execute=lambda: {"items": [{"snippet": dict(self.snippet)}]})

    def update(self, **kw):
        self.updates.append(kw)
        return mock.Mock(execute=dict)


class CambiarDescripcionTest(unittest.TestCase):
    def test_conserva_titulo_y_categoria(self):
        yt = FakeYT(
            {"title": "T", "categoryId": "27", "description": "D", "channelId": "c"}
        )
        self.assertTrue(publish.cambiar_descripcion("v", lambda t: t + "!", yt))
        body = yt.updates[0]["body"]["snippet"]
        self.assertEqual(body, {"title": "T", "categoryId": "27", "description": "D!"})
        self.assertFalse(publish.cambiar_descripcion("v", lambda t: t, yt))
        self.assertEqual(len(yt.updates), 1)


class InformeSeguidoresTest(unittest.TestCase):
    def test_subs_por_mil_y_comentarios_por_grupo(self):
        con = store.connect(":memory:")
        production_dna.init(con)
        filas = (
            ("viejo", None, None, "question", 2000, 2, None),
            ("p1", S.SERIE, 1, "follow_part2", 1000, 6, 4),
            ("una", S.SERIE, None, "binary_question", 1000, 2, 1),
        )
        for ref, serie, parte, cta, views, subs, com in filas:
            production_dna.record_dna(
                con,
                production_ref=ref,
                blocks=[],
                cta_type=cta,
                serie=serie,
                episodio=1 if serie else None,
                parte=parte,
            )
            production_dna.record_analytics(
                con, production_ref=ref, views=views, subs_gained=subs, comments=com
            )
            production_dna.record_video(con, ref, f"id-{ref}")
        production_dna.record_social(con, "viejo", "facebook", {"comments": 3})
        r = {(x["dimension"], x["grupo"]): x for x in production_dna.follow_report(con)}
        antes = r[("serie", production_dna.SERIE_ANTES)]
        self.assertEqual(
            (antes["subs_per_1000"], antes["comentarios_por_video"]), (1.0, 3.0)
        )
        self.assertEqual(antes["yt_comentarios_medidos"], 0)
        self.assertEqual(r[("serie", S.SERIE)]["subs_per_1000"], 4.0)
        self.assertEqual(r[("partes", "2 partes")]["subs_per_1000"], 6.0)
        self.assertEqual(r[("partes", "una pieza")]["comentarios_por_video"], 1.0)
        self.assertEqual(r[("cierre", "follow_part2")]["n"], 1)
        con.close()


class PublicarParte2Test(unittest.TestCase):
    """Part 2 goes up linking Part 1, then Part 1 gets the Part 2 link. Nothing real is sent."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        raiz = Path(self.tmp.name)
        data = raiz / "data"
        data.mkdir()
        self.p1 = _proy(raiz, "leeson-1", _sr(1, 1))
        self.p2 = _proy(raiz, "leeson-2", _sr(1, 2))
        mp4 = raiz / "x.mp4"
        mp4.write_bytes(b"x")
        (data / "publish_leeson-2.json").write_text(
            json.dumps(
                {
                    "production_ref": "leeson-2",
                    "video_path": str(mp4),
                    "title": "T | The Money Files #1 · Part 2/2",
                    "description": "The Money Files · Ep. 1 · Part 2/2\n\nD",
                }
            ),
            encoding="utf-8",
        )
        self.yt = mock.Mock(return_value={"video_id": "p2id", "url": "u"})
        self.cambiar = mock.Mock(return_value=True)
        for p in (
            mock.patch.object(config, "DATA_DIR", data),
            mock.patch.object(config, "DB_PATH", data / "omega.sqlite"),
            mock.patch.object(publish, "exigir_critico", return_value=None),
            mock.patch.object(publish, "upload_video", self.yt),
            mock.patch.object(publish, "programar", mock.Mock()),
            mock.patch.object(publish, "hacer_publico", mock.Mock()),
            mock.patch.object(publish, "cambiar_descripcion", self.cambiar),
            mock.patch.object(publish, "asegurar_playlist", return_value="PL"),
            mock.patch.object(publish, "agregar_a_playlist", return_value=True),
            mock.patch.object(cli, "_proyecto_de", side_effect=lambda ref: raiz / ref),
            mock.patch(
                "omega.publish_meta.upload_facebook_reel",
                return_value={"video_id": "f", "url": "u"},
            ),
            mock.patch(
                "omega.publish_meta.upload_instagram_reel",
                return_value={"media_id": "i", "url": "u", "status": "ok"},
            ),
            mock.patch(
                "omega.publish_meta.plan_social",
                return_value={"carrusel": [], "historia": None},
            ),
        ):
            p.start()
            self.addCleanup(p.stop)
        cli._registrar_video("leeson-1", "p1id")

    def _publicar(self, *args):
        with mock.patch.object(
            sys, "argv", ["omega.cli", "publicar", "leeson-2", *args]
        ):
            cli.cmd_publicar()

    def test_plan_no_envia_y_dice_los_enlaces(self):
        with mock.patch("builtins.print") as pr:
            self._publicar()
        txt = "\n".join(str(c.args[0]) for c in pr.call_args_list if c.args)
        self.assertIn("serie: The Money Files #1 · Part 2/2", txt)
        self.assertIn("https://youtu.be/p1id", txt)
        self.assertIn("fija el comentario en Studio", txt)
        self.yt.assert_not_called()
        self.cambiar.assert_not_called()

    def test_en_vivo_enlaza_las_dos_partes(self):
        self._publicar("--publicar", "--ahora")
        desc = self.yt.call_args.args[2]
        self.assertIn("Part 1: https://youtu.be/p1id", desc)
        vid, fn = self.cambiar.call_args.args
        self.assertEqual(vid, "p1id")
        self.assertEqual(
            fn("The Money Files · Ep. 1 · Part 1/2\n\nD"),
            "The Money Files · Ep. 1 · Part 1/2\nPart 2: https://youtu.be/p2id\n\nD",
        )


if __name__ == "__main__":
    unittest.main()
