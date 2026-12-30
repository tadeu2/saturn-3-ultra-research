"""Prueba la conexión con chitu mediante un programa que imita su orden de trabajo.

Con SATURN_SYSROOT=<rootfs extraído> usa además la glibc 2.28 de la impresora y comprueba el enlace con el chitu real.
"""
import hashlib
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
from imagen_lcd import ALTO, ANCHO, NIVEL_MAX, codificar, descodificar  # noqa: E402
from test_resina import crear_zonas, dibujar, imagen_del_paso, planificar  # noqa: E402

ARM, QEMU = shutil.which("arm-linux-gnueabihf-gcc"), shutil.which("qemu-arm")
SISTEMA = os.environ.get("SATURN_SYSROOT", "")
AVISOS = ["-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2"]
MARGEN_US = 60_000  # el PC de pruebas no es puntual


class Resultado:
    def __init__(self, salida):
        self.eventos = [(t, int(u), int(v)) for t, u, v in (x.split() for x in salida.splitlines())]
        self.tipos = "".join(t for t, *_ in self.eventos)

    def destellos(self):
        """(imagen mostrada, potencia, microsegundos) de cada encendido."""
        r, vista, desde = [], None, None
        for tipo, us, v in self.eventos:
            if tipo == "M":
                assert desde is None, "cambió la imagen con la luz encendida"
                vista = v
            elif tipo == "U" and v and desde is None:
                desde = us, v
            elif tipo == "U" and not v and desde:
                r.append((vista, desde[1], us - desde[0]))
                desde = None
        assert desde is None, "la luz quedó encendida"
        return r


@unittest.skipUnless(shutil.which("gcc"), "falta gcc")
class Nativo(unittest.TestCase):
    cc, lanzador, flags_so = ["gcc"], [], ["-fvisibility=hidden"]

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        for x in ("dev", "tmp", "customer", "sys/class/pwm/pwmchip0/pwm0", "img"):
            (self.d / x).mkdir(parents=True)
        for x in ("dev/spidev0.0", "sys/class/pwm/pwmchip0/pwm0/duty_cycle"):
            (self.d / x).touch()
        self.capa = self.d / "capa.bin"
        self.capa.write_bytes(codificar([(NIVEL_MAX, ANCHO * ALTO)]))
        self.exe, self.so = self.d / "imitacion", self.d / "mod.so"
        raiz = f'-DMOD_RAIZ="{self.d}"'
        self.compilar(raiz, "-pthread", "-rdynamic", "-o", self.exe, RAIZ / "modulo/pruebas/imitacion.c", "-ldl")
        huella = hashlib.sha256(self.exe.read_bytes()).hexdigest()
        self.args_so = [raiz, "-DMOD_PRUEBAS", "-DMOD_TAMANO=0", "-shared", "-fPIC", *self.flags_so]
        self.compilar_so(huella)

    def compilar(self, *a):
        subprocess.run([*self.cc, *AVISOS, *map(str, a)], check=True)

    def compilar_so(self, huella, *extra):
        self.compilar(*self.args_so, f'-DMOD_SHA256="{huella}"', *extra, "-o", self.so,
                      RAIZ / "modulo/enganche.c", RAIZ / "modulo/test_resina.c", "-ldl")

    def orden(self, texto="TR1 500 100 4 100 0 1\n"):
        (self.d / "tmp/test_resina.conf").write_text(texto)

    def imprimir(self, impresiones=1, capas=1, expo=30, pot=100, fallo=""):
        env = dict(os.environ)
        orden = [*self.lanzador, self.exe]
        if self.lanzador:
            orden[1:1] = ["-E", f"LD_PRELOAD={self.so}"]
        else:
            env["LD_PRELOAD"] = str(self.so)
        r = subprocess.run([*map(str, orden), str(self.capa), str(self.d / "img"), str(impresiones), str(capas),
                            str(expo), str(pot), *([fallo] if fallo else [])], capture_output=True, text=True, env=env,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = Resultado(r.stdout)
        self.assertNotIn("X", r.tipos, "datos fuera de una imagen")
        return r

    def estado(self):
        return json.loads((self.d / "tmp/test_resina.estado").read_text())

    def cerca(self, medidos, previstos):
        self.assertEqual(len(medidos), len(previstos), medidos)
        for m, p in zip(medidos, previstos):
            self.assertGreaterEqual(m, p * 1000 - 2000, (medidos, previstos))
            self.assertLessEqual(m, p * 1000 + MARGEN_US, (medidos, previstos))

    def test_sin_orden_no_cambia_nada(self):
        con = self.imprimir(capas=2)
        enviado = [x.read_bytes() for x in sorted((self.d / "img").iterdir())]
        (self.d / "customer/test_off").touch()
        sin = self.imprimir(capas=2)
        self.assertEqual(con.tipos, sin.tipos)
        self.assertEqual([d[:2] for d in con.destellos()], [d[:2] for d in sin.destellos()])
        self.assertEqual(enviado, [x.read_bytes() for x in sorted((self.d / "img").iterdir())])

    def test_capa_por_zonas(self):
        capa = dibujar([r for z in crear_zonas([500, 600, 700, 800]) for r in [z.area]])
        self.capa.write_bytes(codificar(capa))
        self.orden()
        r = self.imprimir()
        destellos = r.destellos()
        self.cerca([us for *_, us in destellos], [500, 100, 100, 100])
        zonas = crear_zonas([500, 600, 700, 800])
        for (vista, pot, _), paso in zip(destellos, planificar(zonas)):
            self.assertEqual(pot, 100)
            recibida = descodificar((self.d / f"img/{vista}.bin").read_bytes())
            self.assertEqual(recibida, imagen_del_paso(capa, zonas, paso))
        self.assertLess(r.tipos.rindex("U", 0, r.tipos.index("T")), r.tipos.index("T"))
        e = self.estado()
        self.assertEqual((e["resultado"], e["capa"], e["pasos"], e["estado"]), (0, 1, 4, 0))
        self.assertFalse((self.d / "tmp/test_resina.conf").exists())

    def test_capas_base_y_fin_del_test(self):
        self.orden("TR1 500 50 4 100 1 2\n")
        d = self.imprimir(capas=3, expo=200).destellos()
        self.cerca([us for *_, us in d], [200, 500, 50, 50, 50, 200])

    def test_la_siguiente_impresion_es_normal(self):
        self.orden("TR1 500 50 4 100 0 9\n")  # el test esperaba 9 capas y se corta en la primera
        d = self.imprimir(impresiones=2, expo=200).destellos()
        self.cerca([us for *_, us in d], [500, 50, 50, 50, 200])

    def test_potencia_nunca_mayor_que_la_del_programa(self):
        self.orden("TR1 500 50 4 80 0 1\n")
        self.assertEqual({p for _, p, _ in self.imprimir(pot=60).destellos()}, {60})
        self.orden("TR1 500 50 4 45 0 1\n")
        self.assertEqual({p for _, p, _ in self.imprimir(pot=100).destellos()}, {45})

    def test_fallos_dejan_la_luz_apagada(self):
        for fallo, resultado, encendidos in (("cortada", -2, 0), ("envio", -3, 1), ("parar", -5, None), ("intruso", -5, 1)):
            with self.subTest(fallo):
                self.orden("TR1 500 100 4 100 0 5\n")
                r = self.imprimir(impresiones=2, capas=2, expo=150, fallo=fallo)
                e = self.estado()
                self.assertEqual((e["estado"], e["resultado"]), (2, resultado))
                corte = r.eventos.index(next(x for x in r.eventos if x[0] == "P" and x[2] == 1))
                primera, r.eventos = r.eventos[:corte], r.eventos[corte:]
                if fallo != "intruso":  # la impresión siguiente vuelve a ser normal
                    self.cerca([us for *_, us in r.destellos()], [150, 150])
                r.eventos = primera
                d = r.destellos()
                if encendidos is not None:
                    self.assertEqual(len(d), encendidos)
                self.assertLessEqual(sum(us for *_, us in d), 800_000 + MARGEN_US)

    def test_si_no_se_apaga_lo_dice(self):
        self.orden()
        self.imprimir(fallo="apagar")
        self.assertEqual(self.estado()["resultado"], -6)

    def test_ordenes_no_validas(self):
        for mala in ("", "TR1", "TR2 500 100 4 100 0 1\n", "TR1 100 100 4 100 0 1\n", "TR1 500 100 5 100 0 1\n",
                     "TR1 500 100 4 100 1 1\n", "TR1 500 100 4 100 0 1", "TR1 500 100 4 100 0 1\nx",
                     "TR1 -500 100 4 100 0 1\n", "TR1 500 100 4 100 0 99999999\n"):
            with self.subTest(mala):
                self.orden(mala)
                self.cerca([us for *_, us in self.imprimir().destellos()], [30])
                self.assertFalse((self.d / "tmp/test_resina.conf").exists())

    def test_se_desactiva(self):
        self.orden()
        (self.d / "customer/test_off").touch()
        self.cerca([us for *_, us in self.imprimir().destellos()], [30])
        (self.d / "customer/test_off").unlink()
        self.compilar_so("0" * 64)  # otro programa
        self.cerca([us for *_, us in self.imprimir().destellos()], [30])
        self.assertTrue((self.d / "tmp/test_resina.conf").exists())

    def test_orden_caducada(self):
        huella = hashlib.sha256(self.exe.read_bytes()).hexdigest()
        self.compilar_so(huella, "-DMOD_CADUCA_MS=0")
        self.orden()
        self.cerca([us for *_, us in self.imprimir().destellos()], [30])


@unittest.skipUnless(ARM and QEMU, "falta el compilador ARM o QEMU")
class Arm(Nativo):
    cc = [ARM, "-march=armv7-a", "-mfpu=neon", "-mfloat-abi=hard", "-U_TIME_BITS", "-U_FILE_OFFSET_BITS"]
    lanzador = [QEMU, "-L", SISTEMA or "/usr/arm-linux-gnueabihf"]
    flags_so = ["-fvisibility=hidden", "-nostdlib", "-Wl,--no-as-needed", "-lgcc"]

    def compilar(self, *a):
        a = [x for x in a if x != "-ldl" or not SISTEMA]
        if SISTEMA and "-shared" not in a:  # enlazar el programa con la glibc antigua
            lib = Path(SISTEMA) / "usr/lib"
            crt = [subprocess.check_output([ARM, f"-print-file-name={x}"], text=True).strip()
                   for x in ("crt1.o", "crti.o", "crtn.o")]
            a = [x for x in a if x != "-pthread"]
            a += ["-no-pie", "-nostdlib", *crt[:2], "-Wl,--no-as-needed", lib / "libpthread-2.28.so",
                  lib / "libdl-2.28.so", lib / "libc-2.28.so", lib / "ld-2.28.so", "-lgcc", crt[2]]
        super().compilar(*a, *(["-lgcc"] if "-shared" in a else []))


@unittest.skipUnless(ARM and shutil.which("make"), "falta el compilador ARM")
class Biblioteca(unittest.TestCase):
    """La biblioteca que se cargaría en la impresora, sin nada de las pruebas."""
    @classmethod
    def setUpClass(cls):
        subprocess.run(["make", "-s", "-C", RAIZ / "modulo"], check=True)
        cls.so = RAIZ / "modulo/salida/test_resina.so"

    def test_no_pide_funciones_modernas(self):
        r = subprocess.check_output(["readelf", "-W", "--dyn-syms", str(self.so)], text=True)
        pide = {x.split()[7] for x in r.splitlines() if " UND " in x and len(x.split()) > 7}
        self.assertIn("nanosleep", pide)
        self.assertEqual([x for x in pide if "time64" in x or "sleep64" in x or "isoc23" in x or "@" in x
                          or x.startswith("sim_")], [])

    @unittest.skipUnless(SISTEMA and QEMU, "falta el firmware extraído")
    def test_enlaza_con_el_programa_real(self):
        """`--list` solo resuelve bibliotecas y símbolos: no ejecuta el programa."""
        r = Path(SISTEMA)
        ld = next((r / "usr/lib").glob("ld-2.28.so"))
        with tempfile.TemporaryDirectory() as d:
            ld2 = shutil.copy(ld, d)
            os.chmod(ld2, 0o755)
            rutas = ":".join(str(x) for x in (r / "lib", r / "usr/lib", r.parent / "c/lib", r.parent / "m/lib") if x.exists())
            x = subprocess.run([QEMU, "-L", SISTEMA, "-E", f"LD_PRELOAD={self.so}", "-E", "LD_BIND_NOW=1", ld2,
                                "--library-path", rutas, "--list", r.parent / "c/resources/chitu"],
                               capture_output=True, text=True)
        self.assertEqual(x.returncode, 0, x.stderr)
        self.assertIn("test_resina.so", x.stdout)
        self.assertNotIn("not found", x.stdout + x.stderr)


if __name__ == "__main__":
    unittest.main()
