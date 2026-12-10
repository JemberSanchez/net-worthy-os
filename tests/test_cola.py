"""Topic queue (omega/cola.py): what the cloud leaves ready for /producir."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from omega import cola


class TemaTest(unittest.TestCase):
    def test_tema_y_ref(self):
        self.assertEqual(
            cola.tema_de("Demanda creciente en torno a 'long-term investors'"),
            "long-term investors",
        )
        self.assertEqual(cola.slug("Fed's Collins: 70k?"), "fed-s-collins-70k")


class FuentesTest(unittest.TestCase):
    def test_titulares_recientes_con_todas_las_palabras_y_sus_cifras(self):
        con = sqlite3.connect(":memory:")
        con.execute(
            "CREATE TABLE observed_content (source, title, summary, url, published_at)"
        )
        ahora = int(time.time())
        con.executemany(
            "INSERT INTO observed_content VALUES (?,?,?,?,?)",
            [
                (
                    "g",
                    "Long-term investors pulled $4.2 billion, up 12% since 2024",
                    "",
                    "u1",
                    ahora - 60,
                ),
                ("g", "Investors flee", "", "u2", ahora - 30),  # missing a topic word
                (
                    "g",
                    "Long-term investors were right",
                    "",
                    "u3",
                    ahora - 30 * 86400,
                ),  # too old
            ],
        )
        f = cola.fuentes(con, "long-term investors")
        self.assertEqual([x["url"] for x in f], ["u1"])
        self.assertEqual(f[0]["cifras"], ["$4.2 billion", "12%", "2024"])


class HojasPreviasTest(unittest.TestCase):
    def test_empareja_por_origen_no_por_nombre(self):
        with tempfile.TemporaryDirectory() as d:
            medios = Path(d, "cola", "medios")
            (medios / "bitcoin").mkdir(parents=True)
            (medios / "bitcoin" / "c1.hoja.jpg").write_bytes(b"jpg")
            Path(d, "cola", "actual.json").write_text(
                json.dumps(
                    {
                        "temas": [
                            {
                                "ref": "bitcoin",
                                "medios": [
                                    {"pexels": 123, "hoja": "c1.hoja.jpg"},
                                    {"pexels": 9, "hoja": "c2.hoja.jpg"},
                                ],
                            }
                        ]
                    }
                )
            )
            decl = {
                "gancho": {"pexels": 123, "desde": 0},
                "otro": {"pexels": 9},
                "nuevo": {"pexels": 77},
            }
            self.assertEqual(
                cola.hojas_previas(decl, medios),
                {"gancho": medios / "bitcoin" / "c1.hoja.jpg"},
            )


class MostrarTest(unittest.TestCase):
    def test_solo_fallos_del_pipeline_y_un_bloque_por_tema(self):
        c = {
            "preparada": "2026-11-21T09:00",
            "segundos": 300,
            "pasos": [
                {"paso": "ingest", "ok": True, "salida": ["ok"]},
                {"paso": "meta-sync", "ok": False, "salida": ["✗ token caducado"]},
            ],
            "temas": [
                {
                    "tema": "gold",
                    "ref": "gold",
                    "score": 1.0,
                    "por_que": ["momentum"],
                    "fuentes": [
                        {
                            "fecha": "2026-11-20",
                            "titulo": "Gold at $4,000",
                            "url": "u",
                            "cifras": ["$4,000"],
                        }
                    ],
                    "medios": [
                        {
                            "pexels": 1,
                            "titulo": "pexels:1",
                            "texto_ocr": [],
                            "hoja": "c1.hoja.jpg",
                        }
                    ],
                }
            ],
        }
        s = cola.mostrar(c, Path("m"))
        self.assertIn("✗ meta-sync: ✗ token caducado", s)
        self.assertNotIn("ingest", s)
        self.assertIn("cifras: $4,000", s)
        self.assertIn("pexels 1", s)


class TurnoTest(unittest.TestCase):
    """3 character stories per news piece (user decision 11-nov, docs/VIRALIDAD.md §7)."""

    BANCO = (
        {"ref": "wayne", "nombre": "Ronald Wayne"},
        {"ref": "newton", "nombre": "Isaac Newton"},
    )

    def _con(self, publicados):  # [(ref, story_type)] oldest first
        con = sqlite3.connect(":memory:")
        con.execute(
            "CREATE TABLE production_video (production_ref, platform, video_id, publish_at)"
        )
        con.execute("CREATE TABLE production_dna (production_ref, story_type)")
        for i, (ref, st) in enumerate(publicados):
            con.execute(
                "INSERT INTO production_video VALUES (?,'youtube','x',?)",
                (ref, f"2026-11-{10 + i}T00:00Z"),
            )
            con.execute(
                "INSERT INTO production_video VALUES (?,'facebook','y',?)",
                (ref, "2027-01-01T00:00Z"),
            )
            con.execute("INSERT INTO production_dna VALUES (?,?)", (ref, st))
        return con

    def test_noticia_tras_tres_personajes_seguidos(self):
        con = self._con(
            [
                ("n1", "news_explainer"),
                ("a", "character"),
                ("b", "character_life"),
                ("c", "character_quote"),
            ]
        )
        self.assertEqual(
            cola.turno(con, self.BANCO), {"tipo": "noticia", "personaje": None}
        )

    def test_personaje_siguiente_del_banco_sin_publicar(self):
        con = self._con([("wayne", "character_life"), ("n1", "news_explainer")])
        self.assertEqual(
            cola.turno(con, self.BANCO),
            {"tipo": "personaje", "personaje": self.BANCO[1]},
        )

    def test_banco_agotado_lo_dice(self):
        con = self._con(
            [("wayne", "character"), ("newton", "character"), ("n1", "news_explainer")]
        )
        self.assertEqual(
            cola.turno(con, self.BANCO), {"tipo": "personaje", "personaje": None}
        )

    def test_paquetes_sin_publicar_cuentan_como_lo_mas_reciente(self):
        con = self._con([("n1", "news_explainer"), ("a", "character")])
        pend = [
            ("wayne", "personaje"),
            ("b", "personaje"),
        ]  # a batch made wayne and b, not yet published
        self.assertEqual(
            cola.turno(con, self.BANCO, pend), {"tipo": "noticia", "personaje": None}
        )
        self.assertEqual(
            cola.turno(con, self.BANCO, [("wayne", "personaje")]),
            {"tipo": "personaje", "personaje": self.BANCO[1]},
        )

    MECANISMOS = (
        {"ref": "yap", "tema": "stone money", "gancho": "On Yap, ...", "fuentes": []},
        {"ref": "claw", "tema": "claw machines", "gancho": "Most claw ..."},
    )

    def test_carriles_alternan_y_el_mecanismo_cuenta_como_no_noticia(self):
        con = self._con([("n1", "news_explainer")])
        t = cola.turno(con, self.BANCO, mecanismos=self.MECANISMOS)
        self.assertEqual(t, {"tipo": "mecanismo", "mecanismo": self.MECANISMOS[0]})
        pend = [("yap", "mecanismo")]
        self.assertEqual(
            cola.turno(con, self.BANCO, pend, self.MECANISMOS)["tipo"], "personaje"
        )
        pend.append(("wayne", "personaje"))
        self.assertEqual(
            cola.turno(con, self.BANCO, pend, self.MECANISMOS),
            {"tipo": "mecanismo", "mecanismo": self.MECANISMOS[1]},
        )
        pend.append(("claw", "mecanismo"))  # 3 non-news in a row
        self.assertEqual(cola.turno(con, self.BANCO, pend, self.MECANISMOS)["tipo"], "noticia")

    def test_un_carril_agotado_cede_el_turno(self):
        con = self._con([("yap", "mechanism"), ("claw", "mechanism"), ("n1", "news_explainer")])
        self.assertEqual(cola.carril("mechanism"), "mecanismo")
        t = cola.turno(con, self.BANCO, mecanismos=self.MECANISMOS)
        self.assertEqual(t, {"tipo": "personaje", "personaje": self.BANCO[0]})

    def test_linea_del_mecanismo(self):
        s = cola.linea_turno({"tipo": "mecanismo", "mecanismo": self.MECANISMOS[1]})
        self.assertIn("TURNO: MECANISMO → claw (claw machines)", s)
        self.assertIn("busca la primaria", s)

    def test_mostrar_pone_el_turno_arriba(self):
        c = {"preparada": "t", "segundos": 1, "pasos": [], "temas": []}
        s = cola.mostrar(
            c, Path("m"), {"tipo": "personaje", "personaje": self.BANCO[1]}
        )
        self.assertIn("TURNO: PERSONAJE", s.splitlines()[0])
        self.assertIn("newton", s.splitlines()[0])
        vacio = cola.mostrar(c, Path("m"), {"tipo": "personaje", "personaje": None})
        self.assertIn("banco vacío", vacio.splitlines()[0])


if __name__ == "__main__":
    unittest.main()
