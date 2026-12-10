"""E44: the writer quoted 'TWENTY DOLLARS' off the $20 reverse; its ornate type never OCRs, so the build
died. Same class as E21/E30. Now the build underlines a readable line of the same document instead."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ocr_doc

# billete20r.ocr.json of video-v2/dollar-auction, as RapidOCR read it
BILLETE = [
    {"texto": "NHO", "conf": 0.975, "caja": [245, 113, 350, 179]},
    {"texto": "WE TRUST", "conf": 0.984, "caja": [804, 156, 1020, 218]},
    {"texto": "IN", "conf": 0.994, "caja": [583, 169, 660, 208]},
    {"texto": "GOD", "conf": 0.999, "caja": [648, 160, 753, 202]},
    {"texto": "36383383", "conf": 0.574, "caja": [1005, 288, 1044, 303]},
    {"texto": "20", "conf": 1.0, "caja": [1294, 453, 1552, 641]},
    {"texto": "AWE", "conf": 0.764, "caja": [380, 540, 608, 592]},
]


class OcrSustituto(unittest.TestCase):
    def test_unreadable_phrase_falls_back_to_the_tallest_line(self):
        self.assertIsNone(ocr_doc.buscar(Path("x.jpg"), "TWENTY DOLLARS", BILLETE))
        s = ocr_doc.sustituto("TWENTY DOLLARS", BILLETE)
        self.assertEqual(s["texto"], "20")
        self.assertIsNotNone(ocr_doc.buscar(Path("x.jpg"), s["texto"], BILLETE))

    def test_shared_words_beat_size(self):
        self.assertEqual(
            ocr_doc.sustituto("we trust in money", BILLETE)["texto"], "WE TRUST"
        )

    def test_nothing_readable_gives_none(self):
        self.assertIsNone(ocr_doc.sustituto("x", [BILLETE[4]]))


class SustitutoEnDisco(unittest.TestCase):
    def test_storyboard_file_gets_the_underlined_line(self):
        """dollar-auction: the build underlined '20' but the critic's L1 still looked for 'TWENTY DOLLARS'."""
        import contextlib
        import io
        import json
        import tempfile

        from PIL import Image

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-v2" / "motor"))
        import construir

        with tempfile.TemporaryDirectory() as d:
            proy = Path(d)
            (proy / "assets" / "t").mkdir(parents=True)
            Image.new("RGB", (1600, 680), "white").save(proy / "assets" / "t" / "b.jpg")
            (proy / "assets" / "t" / "b.ocr.json").write_text(
                json.dumps({"tam": [1600, 680], "lineas": BILLETE}), encoding="utf-8"
            )
            sb = {"pruebas": [{"en": "8", "img": "b", "texto": "TWENTY DOLLARS"}]}
            (proy / "storyboard.json").write_text(json.dumps(sb), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                construir.localizar_pruebas(proy, json.loads(json.dumps(sb)))
            disco = json.loads((proy / "storyboard.json").read_text(encoding="utf-8"))
            self.assertEqual(disco["pruebas"][0]["texto"], "20")


if __name__ == "__main__":
    unittest.main()
