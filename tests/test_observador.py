"""Prueba el observador con un programa que imita a chitu.

Se ejecuta en el PC y, si hay compilador cruzado y QEMU, también en ARM.
Con SATURN_SYSROOT=<rootfs extraído> usa la glibc 2.28 de la impresora.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
from leer_registro import analizar, leer

OBS = RAIZ / "observador"
ARM = shutil.which("arm-linux-gnueabihf-gcc")
QEMU = shutil.which("qemu-arm")
SYSROOT = os.environ.get("SATURN_SYSROOT")


@unittest.skipUnless(shutil.which("gcc"), "falta gcc")
class Nativo(unittest.TestCase):
    cc, lanzador = ["gcc"], []
    flags_so = ["-fvisibility=hidden", "-nostdlib"]

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        for x in ("dev", "tmp", "customer", "sys/class/pwm/pwmchip0/pwm0"):
            (self.d / x).mkdir(parents=True)
        self.spi = self.d / "dev/spidev0.0"
        self.uv = self.d / "sys/class/pwm/pwmchip0/pwm0/duty_cycle"
        self.log = self.d / "tmp/observador.csv"
        self.exe, self.so = self.d / "imitacion", self.d / "obs.so"
        self.raiz = f'-DOBS_RAIZ="{self.d}"'
        self.compilar("-pthread", self.raiz, "-o", self.exe, OBS / "pruebas/imitacion.c")
        self.compilar_so()

    def compilar(self, *a):
        subprocess.run([*self.cc, "-O2", "-Wall", "-Wextra", "-Werror", *map(str, a)], check=True)

    def compilar_so(self, *extra, sha=None):
        sha = sha or hashlib.sha256(self.exe.read_bytes()).hexdigest()
        self.compilar("-std=gnu11", "-shared", "-fPIC", *self.flags_so, self.raiz, f'-DOBS_SHA256="{sha}"',
                      "-DOBS_ESPERA_MS=50", *extra, "-o", self.so, OBS / "observador.c", "-lgcc")

    def correr(self, *args, con=True):
        self.spi.write_bytes(b"")
        self.uv.write_bytes(b"")
        orden = list(self.lanzador)
        env = dict(os.environ)
        if con and orden:
            orden += ["-E", f"LD_PRELOAD={self.so}"]
        elif con:
            env["LD_PRELOAD"] = str(self.so)
        r = subprocess.run([*map(str, orden), str(self.exe), *map(str, args)], env=env,
                           capture_output=True, text=True, timeout=60)
        # Con QEMU, el `sh` hijo es el del PC y no puede cargar una biblioteca ARM.
        errores = [x for x in r.stderr.splitlines() if not (orden and "wrong ELF class" in x)]
        self.assertEqual((r.returncode, errores), (0, []))
        return r.stdout, self.spi.read_bytes(), self.uv.read_bytes()

    def test_no_altera_nada(self):
        sin = self.correr(3, 20, con=False)
        self.assertFalse(self.log.exists())
        con = self.correr(3, 20)
        self.assertEqual(sin, con)
        self.assertTrue(self.log.exists())
        self.assertEqual(con[0].strip(), "hijo=")

    def test_mide_las_capas(self):
        self.correr(4, 60)
        capas, res = analizar(leer(self.log))
        self.assertEqual(len(capas), 4)
        for c in capas:
            self.assertEqual((c["bytes"], c["encendidos"]), (5 * 4096, 1))
            self.assertGreaterEqual(c["envio"], 5)
            self.assertTrue(59 <= c["luz_ms"] <= 120, c["luz_ms"])
        self.assertEqual((res["perdidos"], res["errores"]), (0, 0))
        self.assertGreater(res["memoria_min_kb"], 0)

    def test_se_desactiva_con_otro_programa(self):
        self.compilar_so(sha="0" * 64)
        self.correr(2, 5)
        self.assertFalse(self.log.exists())

    def test_interruptor_de_apagado(self):
        (self.d / "customer/observador_off").touch()
        self.correr(2, 5)
        self.assertFalse(self.log.exists())

    def test_respeta_el_tope(self):
        self.compilar_so("-DOBS_TOPE=400")
        sin = self.correr(200, 0, con=False)
        con = self.correr(200, 0)
        self.assertEqual(sin[1:], con[1:])
        self.assertLessEqual(self.log.stat().st_size, 400)

    def test_cola_llena_no_bloquea(self):
        self.compilar_so("-UOBS_ESPERA_MS", "-DOBS_ESPERA_MS=250")
        sin = self.correr(3000, 0, con=False)
        con = self.correr(3000, 0)
        self.assertEqual(sin[1:], con[1:])
        self.assertGreater(analizar(leer(self.log))[1]["perdidos"], 0)


@unittest.skipUnless(ARM and QEMU, "faltan el compilador ARM o qemu-arm")
class Arm(Nativo):
    cc = [ARM or "", "-march=armv7-a", "-mfpu=neon", "-mfloat-abi=hard", "-U_TIME_BITS", "-U_FILE_OFFSET_BITS"]
    lanzador = [QEMU or "", "-L", SYSROOT or "/usr/arm-linux-gnueabihf"]

    def compilar(self, *a):
        if SYSROOT and "-shared" not in a:  # enlazar el programa con la glibc antigua
            lib = Path(SYSROOT) / "usr/lib"
            crt = [subprocess.check_output([ARM, f"-print-file-name={x}"], text=True).strip()
                   for x in ("crt1.o", "crti.o", "crtn.o")]
            a = [x for x in a if x != "-pthread"]
            a += ["-no-pie", "-nostdlib", *crt[:2], "-Wl,--no-as-needed", lib / "libpthread-2.28.so",
                  lib / "libdl-2.28.so", lib / "libc-2.28.so", lib / "ld-2.28.so", "-lgcc", crt[2]]
        super().compilar(*a)

    def test_no_pide_funciones_modernas(self):
        """La impresora usa glibc 2.28: nada de time64, C23 ni símbolos con versión."""
        r = subprocess.check_output(["readelf", "-W", "--dyn-syms", str(self.so)], text=True)
        pide = {x.split()[7] for x in r.splitlines() if " UND " in x and len(x.split()) > 7}
        self.assertIn("pthread_create", pide)
        malos = [x for x in pide if "time64" in x or "sleep64" in x or "isoc23" in x or "@" in x]
        self.assertEqual(malos, [])


class Lector(unittest.TestCase):
    def test_varios_encendidos_en_una_imagen(self):
        filas = [(0, "I", 0, 0), (1000, "M", 10, 1), (2000, "U", 100, 0), (5000, "U", 0, 0),
                 (6000, "U", 100, 0), (7000, "U", 0, 0), (8000, "X", 3, 0), (9000, "E", 1, 5)]
        capas, res = analizar(filas)
        self.assertEqual((capas[0]["encendidos"], capas[0]["luz_ms"]), (2, 4.0))
        self.assertEqual((res["perdidos"], res["errores"]), (3, 1))


if __name__ == "__main__":
    unittest.main()
