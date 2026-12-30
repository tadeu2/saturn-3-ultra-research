"""Pruebas del lector del menú. Con SATURN_SYSROOT se usa también el menú real."""
import os
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import maqueta_menu  # noqa: E402
from menu import BOTON, FONDO, MAGIA_TEXTOS, P_TEXTO, Elemento, Menu, colocar, leer_textos  # noqa: E402

CABECERA = struct.pack("<IIHHHH", 0x12FD1001, 0, 0, 0, 0, 0)


def menu_de(**ventanas):
    m = Menu(CABECERA)
    m.ventanas = {int(k[1:]): v for k, v in ventanas.items()}
    return m


class Formato(unittest.TestCase):
    def test_ida_y_vuelta(self):
        e = Elemento(3, BOTON, -5, 7, 100, 40, 0, [(2, 0)], [(0, P_TEXTO, 4, 0), (2, FONDO, 0xFF112233, 0x20)])
        datos = menu_de(v0=[e], v7=[e, Elemento(1, 0)]).bytes()
        m = Menu(datos)
        self.assertEqual(m.ventanas[0], [e])
        self.assertEqual((m.total, m.maximo), (3, 2))
        self.assertEqual(m.bytes(), datos)

    def test_rechaza_otro_archivo(self):
        for leer in (Menu, leer_textos):
            with self.assertRaises(ValueError):
                leer(bytes(64))

    def test_textos(self):
        cab = struct.pack("<IIHBBH", MAGIA_TEXTOS, 0, 0, 1, 2, 1) + b"\0"
        base = len(cab) + 8
        tabla = struct.pack("<2I", base, base + 8)
        entradas = struct.pack("<IHH", base + 16, 4, 0) + struct.pack("<IHH", base + 20, 5, 0)
        self.assertEqual(leer_textos(cab + tabla + entradas + b"uno\0dos\0\0"), [["uno"], ["dos"]])

    def test_alineacion(self):
        self.assertEqual(colocar(9, 0, 5, 20, 10, 100, 50), (40, 25))
        self.assertEqual(colocar(7, 24, 0, 20, 10, 100, 50), (24, 20))


class Maqueta(unittest.TestCase):
    def test_todo_cabe_en_pantalla(self):
        for hoja in (maqueta_menu.ajustes(), maqueta_menu.en_marcha(maqueta_menu.tiempos_de(1600, 200, 6)),
                     maqueta_menu.resultado(maqueta_menu.tiempos_de(1600, 200, 4))):
            for e in hoja.elementos:
                self.assertLessEqual(e.x + e.ancho, 800)
                self.assertLessEqual(e.y + e.alto, 480)

    def test_tiempos(self):
        t = maqueta_menu.tiempos_de(1600, 200, 8)
        self.assertEqual((t[0], t[-1]), (1600, 3000))
        self.assertEqual([maqueta_menu.segundos(x) for x in (1600, 2050, 3000)], ["1,6 s", "2,05 s", "3,0 s"])


RAIZ = os.environ.get("SATURN_SYSROOT", "")
REAL = Path(RAIZ).parent / "c/resources" if RAIZ else None


@unittest.skipUnless(REAL and (REAL / "widget.bin").exists(), "falta el firmware extraído")
class MenuReal(unittest.TestCase):
    def test_identico_byte_a_byte(self):
        for nombre in ("widget.bin", "widget2.bin"):
            datos = (REAL / nombre).read_bytes()
            self.assertEqual(Menu(datos).bytes(), datos, nombre)

    def test_contenido(self):
        m = Menu((REAL / "widget.bin").read_bytes())
        self.assertEqual((len(m.ventanas), m.total), (39, 804))
        t = leer_textos((REAL / "translation.bin").read_bytes())
        self.assertEqual((len(t), {len(x) for x in t}), (13, {372}))
        self.assertEqual(t[4][39], "Español")


if __name__ == "__main__":
    unittest.main()
