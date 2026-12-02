"""Channel configs (canales/<id>.json) and the per-channel choice of tokens and database."""

import contextlib
import io
import json
import os
import sys
import tempfile
import typing
import unittest
from pathlib import Path
from unittest import mock

from omega import canales, cli, config, publish, publish_meta

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "video-v2" / "motor"))
import critico


class Restaurar(unittest.TestCase):
    """activar() mutates module globals and CANAL: put them back after every test."""

    def setUp(self):
        guardado = {
            (config, "DB_PATH"): config.DB_PATH,
            (config, "FEEDS_PATH"): config.FEEDS_PATH,
            (config, "YOUTUBE_NICHE_QUERIES"): config.YOUTUBE_NICHE_QUERIES,
            (config, "YOUTUBE_OUTLIER_QUERIES"): config.YOUTUBE_OUTLIER_QUERIES,
            (publish, "TOKEN_PATH"): publish.TOKEN_PATH,
            (publish_meta, "TOKEN_PATH"): publish_meta.TOKEN_PATH,
        }
        argv = list(sys.argv)

        def volver():
            for (mod, k), v in guardado.items():
                setattr(mod, k, v)
            sys.argv[:] = argv

        self.addCleanup(volver)
        p = mock.patch.dict(os.environ)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("CANAL", None)


class TestCarga(Restaurar):
    def test_los_canales_del_repo_validan_y_no_comparten_cuentas(self):
        cs = canales.todos()
        self.assertEqual(set(cs), {"networthy", "curiosidades"})
        self.assertTrue(cs["networthy"]["aviso_ymyl"])
        self.assertFalse(cs["curiosidades"]["aviso_ymyl"])
        self.assertTrue(all(c["made_for_kids"] is False for c in cs.values()))

    def test_networthy_describe_lo_que_estaba_en_duro(self):
        c = canales.cargar()
        self.assertEqual(c["id"], "networthy")
        self.assertEqual(canales.ruta(c, "base"), config.DB_PATH)
        self.assertEqual(canales.ruta(c, "fuentes_demanda", "feeds"), config.FEEDS_PATH)
        self.assertEqual(canales.ruta(c, "youtube", "token"), publish.TOKEN_PATH)
        self.assertEqual(canales.ruta(c, "meta", "token"), publish_meta.TOKEN_PATH)
        fd = c["fuentes_demanda"]
        self.assertEqual(fd["youtube_queries"], config.YOUTUBE_NICHE_QUERIES)
        self.assertEqual(fd["outlier_queries"], config.YOUTUBE_OUTLIER_QUERIES)

    def test_canal_por_entorno_y_desconocido(self):
        os.environ["CANAL"] = "curiosidades"
        self.assertEqual(canales.cargar()["id"], "curiosidades")
        with self.assertRaisesRegex(canales.CanalError, "no existe el canal 'nope'"):
            canales.cargar("nope")

    def test_validar_rechaza(self):
        c = json.loads((canales.DIR / "curiosidades.json").read_text(encoding="utf-8"))
        self.assertEqual(canales.validar(c, "curiosidades"), [])
        malos = {
            "made_for_kids": True,
            "aviso_ymyl": None,
            "id": "otro",
            "youtube": {"token": "C:/fuera.json"},
            "voz": {"motor": "eleven", "nombre": "x"},
        }
        for k, v in malos.items():
            with self.subTest(k=k):
                self.assertTrue(canales.validar({**c, k: v}, "curiosidades"))

    def test_dos_canales_con_el_mismo_token_no_cargan(self):
        c = json.loads((canales.DIR / "curiosidades.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as d:
            for cid in ("a", "b"):
                otro = {**c, "id": cid, "base": f"data/{cid}.sqlite"}
                otro["meta"] = {**c["meta"], "token": f"data/meta_{cid}.json"}
                Path(d, f"{cid}.json").write_text(json.dumps(otro), encoding="utf-8")
            with (
                mock.patch.object(canales, "DIR", Path(d)),
                self.assertRaisesRegex(canales.CanalError, "comparten `youtube.token`"),
            ):
                canales.todos()

    def test_de_argv(self):
        self.assertEqual(
            canales.de_argv(["publish", "x", "--canal", "c", "--publicar"]),
            ("c", ["publish", "x", "--publicar"]),
        )
        self.assertEqual(canales.de_argv(["publish", "x"]), (None, ["publish", "x"]))
        with self.assertRaises(canales.CanalError):
            canales.de_argv(["publish", "--canal"])


class TestTokenPorCanal(Restaurar):
    def test_activar_apunta_a_los_archivos_del_canal(self):
        canales.activar(canales.cargar("curiosidades"))
        self.assertEqual(publish.TOKEN_PATH.name, "youtube_token_curiosidades.json")
        self.assertEqual(publish_meta.TOKEN_PATH.name, "meta_token_curiosidades.json")
        self.assertEqual(config.DB_PATH.name, "omega_curiosidades.sqlite")
        self.assertIn("what happens if", config.YOUTUBE_NICHE_QUERIES)
        self.assertEqual(os.environ["CANAL"], "curiosidades")

    def test_cli_sin_canal_no_toca_nada(self):
        antes = publish.TOKEN_PATH
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["no-existe"]), 1)
        self.assertEqual(publish.TOKEN_PATH, antes)
        self.assertEqual(publish.TOKEN_PATH.name, "youtube_token.json")

    def test_cli_con_canal_elige_su_token_y_quita_el_flag(self):
        sys.argv[:] = ["omega.cli", "no-existe", "--canal", "curiosidades"]
        with contextlib.redirect_stdout(io.StringIO()):
            cli.main(sys.argv[1:])
        self.assertEqual(publish.TOKEN_PATH.name, "youtube_token_curiosidades.json")
        self.assertEqual(sys.argv, ["omega.cli", "no-existe"])

    def test_cli_canal_desconocido_y_estado_fallan(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["publish", "x", "--canal", "nope"]), 1)
            self.assertEqual(cli.main(["estado-subir", "--canal", "curiosidades"]), 1)
        self.assertIn("no existe el canal", out.getvalue())
        self.assertIn("solo existen para networthy", out.getvalue())
        self.assertEqual(publish.TOKEN_PATH.name, "youtube_token.json")


class TestAvisoPorCanal(Restaurar):
    SB: typing.ClassVar[dict] = {
        "guion": [{"texto": "It grew 40% in 2024."}],
        "cifras": [{"dato": "40%", "fuente": "https://x"}],
    }

    def test_ymyl_exige_aviso_y_curiosidades_no(self):
        def avisos():
            return [
                f
                for f in critico.revisar_datos(self.SB, None)
                if "aviso" in f["detalle"]
            ]

        self.assertTrue(avisos())
        os.environ["CANAL"] = "curiosidades"
        self.assertEqual(avisos(), [])


if __name__ == "__main__":
    unittest.main()
