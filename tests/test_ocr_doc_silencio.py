"""E24: ocr_doc printed RapidOCR INFO lines; the build error text began with them, so the ratchet
(errores.json) took log noise for a new error and hid the real one (E21, prueba not found)."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


class OcrDocSilencio(unittest.TestCase):
    def test_lineas_no_imprime_logs_de_rapidocr(self):
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as d:
            img = Path(d) / "doc.jpg"
            im = Image.new("RGB", (400, 120), "white")
            ImageDraw.Draw(im).text(
                (20, 50), "the world's wealthiest woman", fill="black"
            )
            im.save(img)
            r = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import sys, ocr_doc; ocr_doc.lineas(__import__('pathlib').Path(sys.argv[1]))",
                    str(img),
                ],
                check=False,
                cwd=RAIZ / "tools",
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("[RapidOCR]", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
