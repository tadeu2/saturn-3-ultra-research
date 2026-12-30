"""Pruebas del módulo del test de resina con una impresora simulada.

La luz de cada píxel se suma aquí, a partir de las imágenes que recibió la pantalla, sin usar el código del módulo.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
from imagen_lcd import ALTO, ANCHO, NIVEL_MAX, codificar  # noqa: E402
from test_resina import Rect, comprobar, crear_zonas, capas_de_prueba, descodificar, dibujar, Paso  # noqa: E402

FUENTES = [RAIZ / "modulo/simulador.c", RAIZ / "modulo/test_resina.c"]
AVISOS = ["-std=gnu11", "-Wall", "-Wextra", "-Werror"]
ARM, QEMU = shutil.which("arm-linux-gnueabihf-gcc"), shutil.which("qemu-arm")
SISTEMA = os.environ.get("SATURN_SYSROOT", "")
APAGADA_SIN_CONFIRMAR, PARADO, FALLO_LUZ, ENVIO, IMAGEN = -6, -5, -4, -3, -2


@unittest.skipUnless(shutil.which("gcc"), "falta gcc")
class Modulo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = tempfile.TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        cls.base = Path(t.name)
        cls.exe = cls.base / "sim"
        subprocess.run(["gcc", *AVISOS, "-g", "-O1", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        "-o", cls.exe, *FUENTES], check=True)
        cls.lleno = cls.base / "lleno.bin"
        cls.lleno.write_bytes(codificar([(NIVEL_MAX, ANCHO * ALTO)]))

    def simular(self, imagen, *ordenes, exe=None):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        r = subprocess.run([*(exe or [self.exe]), imagen, self.d, *ordenes], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = json.loads(r.stdout)
        self.assertTrue(r["original_intacto"])
        self.assertFalse(r["luz_en_cambio"], "cambió la imagen con la luz encendida")
        return r

    def dosis_correcta(self, ruta, r):
        """Cada píxel dibujado recibe el tiempo de su zona y ninguno más."""
        tiempos = [r["inicial_ms"] + r["salto_ms"] * i for i in range(r["zonas"])]
        pasos = [Paso(u / 1000, ()) for u in r["luz_us"] if u]
        vistas = [(self.d / f"{k + 1}.bin").read_bytes() for k in range(len(pasos))]
        comprobar(descodificar(ruta.read_bytes()), crear_zonas(tiempos), pasos, vistas)

    def test_dosis_con_4_6_y_8_zonas(self):
        for zonas, ordenes in ((8, []), (6, ["zonas-"]), (4, ["zonas-", "zonas-"])):
            tiempos = [1600 + 200 * i for i in range(zonas)]
            ruta = self.base / f"capa{zonas}.bin"
            ruta.write_bytes(codificar(capas_de_prueba(crear_zonas(tiempos))["detalle"]))
            r = self.simular(ruta, *ordenes)
            self.assertEqual((r["resultado"], r["zonas"], r["pasos"]), (0, zonas, zonas))
            self.dosis_correcta(ruta, r)

    def test_pantalla_llena(self):
        r = self.simular(self.lleno)
        self.assertEqual(r["resultado"], 0)
        self.dosis_correcta(self.lleno, r)

    def test_zona_vacia_no_recibe_paso(self):
        ruta = self.base / "una.bin"
        ruta.write_bytes(codificar(dibujar([Rect(3000, 100, 3100, 200)])))  # solo la zona 2
        r = self.simular(ruta)
        self.assertEqual((r["pasos"], r["dosis_us"][:3]), (1, [0, 1_800_000, 0]))

    def test_retrasos_no_se_acumulan(self):
        r = self.simular(self.lleno, "retraso=10000")
        previsto = [(1600 + 200 * i) * 1000 for i in range(8)]
        self.assertEqual([a - b for a, b in zip(r["dosis_us"], previsto)], [10_000] * 8)

    def test_errores_apagan_la_luz(self):
        for orden, resultado, pasos in (("fallo=imagen:1", ENVIO, 0), ("fallo=imagen:4", ENVIO, 3),
                                        ("fallo=luz:1", FALLO_LUZ, 0), ("fallo=luz:3", FALLO_LUZ, 2),
                                        ("parar=1000", PARADO, 0), ("parar=2500", PARADO, 3)):
            with self.subTest(orden):
                r = self.simular(self.lleno, orden)
                self.assertEqual((r["resultado"], r["luz_final"]), (resultado, 0))
                self.assertLessEqual(abs(r["pasos"] - pasos), 1)
                for i, u in enumerate(r["dosis_us"]):
                    self.assertLessEqual(u, (1600 + 200 * i) * 1000)

    def test_detener_reacciona_pronto(self):
        r = self.simular(self.lleno, "parar=1000")
        self.assertLess(r["total_us"], 1_000_000 + 25_000)

    def test_avisa_si_no_se_apaga(self):
        r = self.simular(self.lleno, "fallo=apagar")
        self.assertEqual((r["resultado"], r["pasos"]), (APAGADA_SIN_CONFIRMAR, 0))

    def test_imagenes_no_validas(self):
        buena = self.lleno.read_bytes()
        for nombre, datos in (("vacía", b""), ("cortada", buena[:-20]), ("primer byte", b"\x90" + buena[1:]),
                              ("basura", bytes(range(1, 128)) * 50)):
            with self.subTest(nombre):
                ruta = self.base / "mala.bin"
                ruta.write_bytes(datos)
                r = self.simular(ruta)
                self.assertEqual((r["resultado"], r["total_us"]), (IMAGEN, 0))

    def test_botones_respetan_limites(self):
        def valores(*o):
            r = self.simular(self.lleno, *o)
            self.assertEqual(r["resultado"], 0)
            return r["inicial_ms"], r["salto_ms"], r["zonas"], r["luz_pct"]
        self.assertEqual(valores("inicial+", "salto-", "zonas-", "luz-"), (1700, 150, 6, 95))
        self.assertEqual(valores(*["inicial-", "salto-", "zonas-", "luz-"] * 40), (500, 50, 4, 30))
        inicial, salto, zonas, luz = valores(*["inicial+", "salto+", "zonas+", "luz+"] * 120)
        self.assertLessEqual(inicial + salto * (zonas - 1), 20_000)
        self.assertEqual((zonas, luz), (8, 100))

    def test_perfiles(self):
        r = self.simular(self.lleno, "perfil=3:Resina gris ñ")
        ruta = self.d / "perfiles.txt"
        self.assertEqual((r["perfil"], ruta.read_text()), (1, "2000 100 Resina gris ñ\n"))
        exe = [self.exe, self.lleno, self.d]

        def guardar(orden):
            return json.loads(subprocess.run([*exe, orden], capture_output=True, text=True, check=True).stdout)["perfil"]
        self.assertTrue(guardar("perfil=5:Resina gris ñ"))
        self.assertTrue(guardar("perfil=1:Otra"))
        self.assertEqual(ruta.read_text(), "2400 100 Resina gris ñ\n1600 100 Otra\n")
        for malo in ("", " x", "x" * 32, "a\nb"):
            self.assertFalse(guardar("perfil=1:" + malo))
        for i in range(14):
            self.assertTrue(guardar(f"perfil=1:r{i}"))
        self.assertFalse(guardar("perfil=1:una de más"))
        for dañado in ("2000 100\n", "2000 100 sin fin de línea", "99999999999 100 x\n", "2000 31 x\n", "1600 100 a\n1700 100 a\n"):
            ruta.write_text(dañado)
            self.assertFalse(guardar("perfil=1:x"), dañado)
            self.assertEqual(ruta.read_text(), dañado, "no debe borrar un archivo que no entiende")
        self.assertFalse((self.d / "perfiles.txt.nuevo").exists())

    def test_un_test_parado_no_guarda_perfil(self):
        self.assertFalse(self.simular(self.lleno, "parar=1000", "perfil=1:x")["perfil"])

    @unittest.skipUnless(ARM and QEMU, "falta el compilador ARM o QEMU")
    def test_arm_da_lo_mismo(self):
        exe = self.base / "sim_arm"
        subprocess.run([ARM, *AVISOS, "-O2", "-march=armv7-a", "-mfpu=neon", "-mfloat-abi=hard", "-static", "-o", exe,
                        *FUENTES], check=True)
        self.assertEqual(self.simular(self.lleno, exe=[QEMU, exe]), self.simular(self.lleno))

    @unittest.skipUnless(SISTEMA, "falta el firmware extraído")
    def test_imagenes_reales_del_firmware(self):
        for i in range(3):
            real = Path(SISTEMA).parent / f"c/resources/exposure_test_image{i}.bin"
            ruta = self.base / f"real{i}.bin"
            ruta.write_bytes(real.read_bytes()[48:])
            r = self.simular(ruta)
            self.assertEqual(r["resultado"], 0)
            self.dosis_correcta(ruta, r)


if __name__ == "__main__":
    unittest.main()
