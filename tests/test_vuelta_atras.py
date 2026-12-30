"""Con SATURN_FIRMWARE=<ChituUpgrade.bin oficial> prueba también el cargador real."""
import hashlib
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
from imagen_prueba_usb import construir_prueba
from imagen_vuelta_atras import TAM_GUION, ErrorImagen, construir, leer_guion, partes_customer

FIRMWARE = os.environ.get("SATURN_FIRMWARE")


def oficial_falso():
    a, b = bytes(range(256)) * 32, b"fin" * 1000
    con = [x + b"%08x" % zlib.crc32(x) for x in (a, b)]
    pos = TAM_GUION, TAM_GUION + 0x3000
    g = "# File Partition: uboot.es\nnand erase.part UBOOT0\n\n# File Partition: customer.es\nubi part UBI\n"
    for x, p, fin in zip(con, pos, (f"{len(a):#x} {len(a) + len(b):#x}", f"{len(a):#x}")):
        g += (f"fatload usb 0 0x21000000 $(UpgradeImage) {len(x):#x} {p:#x}\ncrccheck 0x21000000 {len(x):#x}\n"
              f"ubi write.part 0x21000000 customer {fin}\n")
    g += "\n# File Partition: parameter.es\nubi write 0x21000000 parameter 0x10\n"
    return g.encode().ljust(TAM_GUION, b"\xff") + con[0].ljust(0x3000, b"\xff") + con[1], a, b


class Constructor(unittest.TestCase):
    def setUp(self):
        self.datos, self.a, self.b = oficial_falso()
        self.sha = hashlib.sha256(self.datos).hexdigest()

    def test_solo_graba_customer_y_comprueba_antes(self):
        g = leer_guion(construir(self.datos, self.sha))
        ordenes = [x for x in g.splitlines() if x and x[0] not in "#%"]
        self.assertEqual({x.split()[0] for x in ordenes}, {"fatload", "crc32", "cmp.l", "ubi"})
        self.assertEqual([x.split()[3] for x in ordenes if x.startswith("ubi write")], ["customer"] * 2)
        antes = ordenes[:ordenes.index("ubi part UBI")]
        self.assertEqual(sum(x.startswith("cmp.l") for x in antes), 2)

    def test_rechaza_otro_archivo(self):
        with self.assertRaises(ErrorImagen):
            construir(self.datos)

    def test_detecta_parte_danada(self):
        d = bytearray(self.datos)
        d[TAM_GUION + 5] ^= 1
        with self.assertRaises(ErrorImagen):
            partes_customer(bytes(d))

    def test_rechaza_orden_desconocida(self):
        d = self.datos.replace(b"customer 0x2000 ", b"rootfs 0x200000 ")
        with self.assertRaises(ErrorImagen):
            partes_customer(d)


class PruebaUsb(unittest.TestCase):
    def test_solo_ordenes_inofensivas(self):
        ordenes = {x.split()[0] for x in leer_guion(construir_prueba()).splitlines() if x and x[0] not in "#%"}
        self.assertEqual(ordenes, {"fatload", "crc32", "cmp.l", "bootframebuffer", "fin_de_la_prueba"})


@unittest.skipUnless(FIRMWARE, "falta SATURN_FIRMWARE")
class ConFirmware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.oficial = Path(FIRMWARE).read_bytes()
        cls.imagen = construir(cls.oficial)
        cls.partes = [x for x, _ in partes_customer(cls.oficial)]


class Herramienta(ConFirmware):
    def test_no_sobrescribe_y_comprueba_la_copia(self):
        def correr(*a):
            return subprocess.run([sys.executable, RAIZ / "tools/imagen_vuelta_atras.py", FIRMWARE, *a],
                                  capture_output=True, text=True)
        with tempfile.TemporaryDirectory() as t:
            s = Path(t) / "ChituUpgrade.bin"
            self.assertEqual(correr(s).returncode, 0)
            self.assertTrue(s.read_bytes() == self.imagen)
            self.assertNotEqual(correr(s).returncode, 0)
            self.assertEqual(correr("--comprobar", s).returncode, 0)
            with open(s, "r+b") as f:
                f.seek(0x1000000)
                f.write(b"?!")
            self.assertNotEqual(correr("--comprobar", s).returncode, 0)


@unittest.skipUnless(importlib.util.find_spec("unicorn"), "falta unicorn")
class CargadorReal(ConFirmware):
    def arrancar(self, usb):
        from emular_arranque import Arranque, extraer_uboot
        e = Arranque(extraer_uboot(self.oficial), usb, {"CurrentVersion": "V1.6.0"})
        return e.usbstar(), e

    def alterada(self, pos):
        d = bytearray(self.imagen)
        d[pos] ^= 1
        return bytes(d)

    def test_graba_customer_original(self):
        ok, e = self.arrancar(self.imagen)
        self.assertTrue(ok, e.mensajes)
        self.assertEqual([g[:2] for g in e.grabaciones], [("write.part", "customer")] * 2)
        self.assertTrue(e.grabaciones[0][3] == self.partes[0])
        self.assertTrue(e.grabaciones[1][3].startswith(self.partes[1]))

    def test_primera_parte_danada_no_graba(self):
        ok, e = self.arrancar(self.alterada(TAM_GUION + 1234567))
        self.assertEqual((ok, len(e.grabaciones)), (False, 0))
        self.assertIn("Upgrade %s fail \n", e.mensajes)

    def test_segunda_parte_danada_no_graba(self):
        ok, e = self.arrancar(self.alterada(TAM_GUION + len(self.partes[0]) + 0x1000 + 99))
        self.assertEqual((ok, len(e.grabaciones)), (False, 0))
        self.assertIn("Upgrade %s fail \n", e.mensajes)

    def test_archivo_cortado_no_graba(self):
        ok, e = self.arrancar(self.imagen[:-0x20000])
        self.assertEqual((ok, len(e.grabaciones)), (False, 0))
        self.assertIn("Upgrade %s fail \n", e.mensajes)

    def test_lectura_que_falla_solo_la_segunda_vez(self):
        """Un USB inestable: bien al comprobar y mal justo antes de grabar."""
        from emular_arranque import Arranque, extraer_uboot
        mala = self.alterada(TAM_GUION + 1234567)

        class Inestable(Arranque):
            def orden(self, nombre):
                if nombre == "ubi":
                    self.usb = mala
                return super().orden(nombre)
        e = Inestable(extraer_uboot(self.oficial), self.imagen)
        self.assertEqual((e.usbstar(), len(e.grabaciones)), (False, 0))

    def test_prueba_usb_no_graba_y_avisa(self):
        ok, e = self.arrancar(construir_prueba())
        self.assertEqual((ok, len(e.grabaciones)), (False, 0))
        self.assertFalse({"saveenv", "reset"} & set(e.ordenes))
        self.assertIn("Unknown command '%s' - try 'help'\n", e.mensajes)
        self.assertEqual(e.pantalla()[2][:3], b"\xff" * 3)  # fondo blanco del aviso

    def test_prueba_usb_danada_no_avisa(self):
        d = bytearray(construir_prueba())
        d[TAM_GUION + 1234567] ^= 1
        ok, e = self.arrancar(bytes(d))
        self.assertEqual((ok, len(e.grabaciones)), (False, 0))
        self.assertNotEqual(e.pantalla()[2][:3], b"\xff" * 3)

    def test_el_oficial_danado_si_graba(self):
        """Demuestra que `crccheck` no protege en esta impresora."""
        d = bytearray(self.oficial)
        d[0x2B32000 + 100] ^= 1
        ok, e = self.arrancar(bytes(d))
        self.assertTrue(ok, e.mensajes)
        self.assertTrue(any(g[1] == "customer" for g in e.grabaciones))


if __name__ == "__main__":
    unittest.main()
