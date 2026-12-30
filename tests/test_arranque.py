"""Prueba app0.sh. Con SATURN_SYSROOT usa también el intérprete de la impresora."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

GUION = Path(__file__).resolve().parents[1] / "arranque/app0.sh"
SYSROOT, QEMU = os.environ.get("SATURN_SYSROOT"), shutil.which("qemu-arm")


class Arranque(unittest.TestCase):
    interprete = ["sh"]

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        c = self.c = self.d / "customer"
        (c / "resources").mkdir(parents=True)
        self.marca, self.modulo, self.salida = c / "observador_una_vez", c / "observador.so", self.d / "salida"
        self.modulo.write_bytes(b"x")
        self.guion = self.d / "app0.sh"
        self.guion.write_text(GUION.read_text().replace("/customer/", f"{c}/"))
        self.ejecutable(c / "resources/chitu",
                        f'm=no; [ -e "{self.marca}" ] && m=si\necho "modulo=$LD_PRELOAD marca=$m" >> "{self.salida}"\n')

    def ejecutable(self, ruta, texto):
        ruta.write_text("#!/bin/sh\n" + texto)
        ruta.chmod(0o755)

    def encender(self):
        self.salida.unlink(missing_ok=True)
        subprocess.run([*self.interprete, str(self.guion)], check=True, timeout=20, stderr=subprocess.DEVNULL)
        fin = time.time() + 5
        while time.time() < fin and not (self.salida.exists() and self.salida.read_text().endswith("\n")):
            time.sleep(0.01)
        time.sleep(0.1)  # detectaría un segundo chitu
        return self.salida.read_text().splitlines()

    def test_sin_marca_arranca_normal(self):
        self.assertEqual(self.encender(), ["modulo= marca=no"])

    def test_con_marca_solo_una_vez(self):
        self.marca.touch()
        self.assertEqual(self.encender(), [f"modulo={self.modulo} marca=no"])
        self.assertEqual(self.encender(), ["modulo= marca=no"])

    def test_la_copia_solo_se_lanza_con_el_modulo(self):
        aviso = self.d / "copia"
        (self.c / "copiar_registro.sh").write_text(f'echo "$LD_PRELOAD" > "{aviso}"\n')
        self.encender()
        self.assertFalse(aviso.exists())
        self.marca.touch()
        self.encender()
        time.sleep(0.5)
        self.assertEqual(aviso.read_text(), "\n")

    def test_copia_del_registro(self):
        registro = self.d / "observador.csv"
        usb, otro = self.d / "media/sda1", self.d / "media/sdb1"
        for x in (usb, otro):
            (x / "observador").mkdir(parents=True)
        (otro / "sin_montar").touch()
        g = self.d / "copiar.sh"
        g.write_text('mountpoint() { [ ! -e "$2/sin_montar" ]; }\nfsync() { [ -f "$1" ]; }\nsync() { :; }\n'
                     + (GUION.parent / "copiar_registro.sh").read_text().replace("/media/", f"{self.d}/media/")
                     .replace("/tmp/observador.csv", str(registro)).replace("sleep 5", "sleep 0.1"))
        p = subprocess.Popen([*self.interprete, str(g)])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        listo, copia = usb / "observador/LISTO.txt", usb / "observador/observador.csv"

        def esperar():
            fin = time.time() + 10
            while time.time() < fin and not (listo.exists() and listo.stat().st_size):
                time.sleep(0.02)
        time.sleep(0.4)
        self.assertFalse(listo.exists())  # aún no hay registro
        registro.write_text("uno\n")
        esperar()
        self.assertEqual(copia.read_text(), "uno\n")
        registro.write_text("dos\n")
        time.sleep(0.5)
        self.assertEqual(copia.read_text(), "uno\n")
        listo.unlink()
        esperar()
        self.assertEqual(copia.read_text(), "dos\n")
        self.assertEqual(list((otro / "observador").iterdir()), [])

    def test_modulo_ausente_o_vacio(self):
        for preparar in (lambda: self.modulo.write_bytes(b""), self.modulo.unlink):
            self.marca.touch()
            preparar()
            self.assertEqual(self.encender(), ["modulo= marca=no"])

    def test_si_la_marca_no_se_borra_no_carga_el_modulo(self):
        # Una carpeta con ese nombre no se puede borrar con `rm -f`.
        self.marca.mkdir()
        self.assertEqual(self.encender(), ["modulo= marca=si"])


@unittest.skipUnless(SYSROOT and QEMU, "faltan SATURN_SYSROOT o qemu-arm")
class ArranqueImpresora(Arranque):
    def setUp(self):
        super().setUp()
        copia = self.d / "busybox"  # la extracción pierde el permiso de ejecución
        shutil.copyfile(f"{SYSROOT}/usr/bin/busybox", copia)
        copia.chmod(0o755)
        self.interprete = [QEMU, "-L", SYSROOT, str(copia), "sh"]


if __name__ == "__main__":
    unittest.main()
