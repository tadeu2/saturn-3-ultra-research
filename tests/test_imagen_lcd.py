import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from imagen_lcd import MAX_TRAMO, codificar, descodificar, nivel


class ImagenLcd(unittest.TestCase):
    def test_niveles(self):
        self.assertEqual((nivel(0), nivel(255)), (0, 124))
        self.assertEqual(len({nivel(g) for g in range(256)}), 125)

    def test_primer_pixel(self):
        self.assertEqual(codificar([(124, 1)], 4), b"\x00")
        self.assertEqual(codificar([(0, 1)], 4), b"\x80")

    def test_reinicia_en_media_linea(self):
        self.assertEqual(codificar([(0, 4)], 4), b"\x80\x01\x80\x01")

    def test_tramo_maximo(self):
        self.assertEqual(codificar([(0, 2 + MAX_TRAMO)], 1000), b"\x80\x7d\x01")

    def test_ida_y_vuelta(self):
        rnd = random.Random(1)
        for _ in range(200):
            tramos = [(rnd.choice((0, 124)), rnd.randint(1, 400))]
            for _ in range(rnd.randint(0, 30)):
                v = rnd.choice([x for x in range(125) if x != tramos[-1][0]])
                tramos.append((v, rnd.randint(1, 400)))
            total = sum(n for _, n in tramos)
            self.assertEqual(descodificar(codificar(tramos, 300), total), tramos)

    def test_errores(self):
        for malo in (b"", b"\x05", b"\x80\x01"):
            with self.assertRaises(ValueError):
                descodificar(malo, 10)
        with self.assertRaises(ValueError):
            codificar([(60, 1)])


if __name__ == "__main__":
    unittest.main()
