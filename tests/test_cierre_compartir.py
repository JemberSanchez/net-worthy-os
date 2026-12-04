import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-v2" / "motor"))
import guionista  # noqa: E402


class CierreCompartir(unittest.TestCase):
    def test_share_closes_are_imperative(self):
        for t in ("Send this to a friend.", "Share this with your dad.", "Tag someone who saves."):
            self.assertEqual(guionista.tipo_cierre([{"texto": t}]), "imperativo", t)


if __name__ == "__main__":
    unittest.main()
