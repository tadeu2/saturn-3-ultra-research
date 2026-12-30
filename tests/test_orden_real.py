"""Emula las funciones auténticas de chitu V1.6.0 de las que depende modulo/enganche.c.

Comprueba en qué orden muestran la capa, encienden la luz y miran la hora, y que las direcciones que usa el módulo
son las correctas. Necesita SATURN_SYSROOT y el paquete `unicorn`. Solo ejecuta esas funciones, sin sistema ni hardware.
"""
import hashlib
import os
import re
import struct
import unittest
from pathlib import Path

try:
    from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM, Uc
    from unicorn import arm_const as A
except ImportError:
    Uc = None

RAIZ = Path(__file__).resolve().parents[1]
SISTEMA = os.environ.get("SATURN_SYSROOT", "")
CHITU = Path(SISTEMA).parent / "c/resources/chitu" if SISTEMA else None
PILA, FIN, DATOS = 0x7FFF000, 0x7000000, 0x6000000
# Entradas de la tabla de enlace y funciones internas que no hacen falta aquí.
LLAMADAS = {0x1542C: "write", 0x160EC: "open64", 0x158D0: "close", 0x15804: "lock", 0x16098: "unlock",
            0x15C48: "snprintf", 0x15AEC: "strlen", 0x82C28: "log", 0x84500: "hora", 0x54CF8: "gpio", 0x15C6C: "a_float", 0x546E8: "ventilador"}
EXPONER, ORDEN, ENVIO, CANAL = 0x4F980, 0x53440, 0x53490, 0x15CD58


@unittest.skipUnless(Uc and CHITU and CHITU.exists(), "falta unicorn o el firmware extraído")
class Real(unittest.TestCase):
    def setUp(self):
        d = CHITU.read_bytes()
        self.assertEqual(hashlib.sha256(d).hexdigest()[:8], "fd34c8c5")
        self.uc = u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        u.mem_map(0, 0x1000000)
        u.mem_map(0x6000000, 0x2000000)
        ph, n = struct.unpack_from("<I", d, 28)[0], struct.unpack_from("<H", d, 44)[0]
        for i in range(n):
            tipo, pos, va, _, tam = struct.unpack_from("<5I", d, ph + 32 * i)
            if tipo == 1:
                u.mem_write(va, d[pos:pos + tam])
        u.reg_write(A.UC_ARM_REG_C1_C0_2, u.reg_read(A.UC_ARM_REG_C1_C0_2) | 0xF << 20)
        u.reg_write(A.UC_ARM_REG_FPEXC, 1 << 30)
        self.hechos, self.reloj, self.fallar = [], 1000, False
        self.escribir32(CANAL - 4, 7)  # descriptor de la pantalla
        u.hook_add(UC_HOOK_CODE, self.paso)

    def escribir32(self, a, *v):
        self.uc.mem_write(a, struct.pack(f"<{len(v)}I", *v))

    def texto(self, a):
        return bytes(self.uc.mem_read(a, 128)).split(b"\0")[0].decode()

    def paso(self, u, pc, _tam, _):
        nombre = LLAMADAS.get(pc)
        if not nombre:
            return
        r = [u.reg_read(x) for x in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2, A.UC_ARM_REG_R3)]
        res = 0
        if nombre == "write":
            self.hechos.append(("write", r[0], bytes(u.mem_read(r[1], r[2]))))
            res = 0xFFFFFFFF if self.fallar else r[2]
        elif nombre == "open64":
            self.hechos.append(("open", self.texto(r[0])))
            res = 9
        elif nombre == "close":
            self.hechos.append(("close", r[0]))
        elif nombre == "snprintf":
            s = re.sub("%d", lambda _m: str(r[3]), self.texto(r[2])).encode()
            u.mem_write(r[0], s + b"\0")
            res = len(s)
        elif nombre == "strlen":
            res = len(self.texto(r[0]))
        elif nombre == "hora":
            self.reloj += 1
            res = self.reloj
            u.reg_write(A.UC_ARM_REG_R1, 0)
            self.hechos.append(("hora", res))
        elif nombre == "a_float":
            res = struct.unpack("<I", struct.pack("<f", r[0] | r[1] << 32))[0]
        elif nombre in ("lock", "unlock"):
            self.hechos.append((nombre,))
        u.reg_write(A.UC_ARM_REG_R0, res)
        u.reg_write(A.UC_ARM_REG_PC, u.reg_read(A.UC_ARM_REG_LR))

    def llamar(self, dir_, *args):
        u = self.uc
        for reg, v in zip((A.UC_ARM_REG_R0, A.UC_ARM_REG_R1), args):
            u.reg_write(reg, v)
        u.reg_write(A.UC_ARM_REG_SP, PILA - 64)
        u.reg_write(A.UC_ARM_REG_LR, FIN)
        u.emu_start(dir_, FIN, count=200_000)
        self.assertEqual(u.reg_read(A.UC_ARM_REG_PC), FIN, "la función no terminó")
        r = u.reg_read(A.UC_ARM_REG_R0)
        return r - (1 << 32) if r >> 31 else r

    def test_ordenes_y_datos(self):
        self.assertEqual(self.llamar(ORDEN, 0xFD), 0)
        self.assertEqual(self.hechos, [("lock",), ("write", 7, b"\xfe\xfd"), ("unlock",)])
        self.hechos.clear()
        self.uc.mem_write(DATOS, bytes(range(256)) * 16)
        self.assertEqual(self.llamar(ENVIO, DATOS, 4096), 0)
        self.assertEqual(self.hechos, [("lock",), ("write", 7, bytes(range(256)) * 16), ("unlock",)])

    def test_devuelven_error(self):
        self.fallar = True
        self.assertEqual(self.llamar(ORDEN, 0xFD), -1)
        self.assertEqual(self.llamar(ENVIO, DATOS, 16), -1)

    def test_canal(self):
        """Al volver a la pantalla, el canal ya vale 0 cuando se escribe."""
        self.uc.mem_write(CANAL, b"\1")
        self.llamar(ORDEN, 0x08)
        self.assertEqual(self.uc.mem_read(CANAL, 1), b"\0")

    def test_la_hora_se_mira_despues_de_encender(self):
        ctx, imp, ev = DATOS, DATOS + 0x1000, DATOS + 0x3000
        self.escribir32(ctx + 0x14, imp)
        self.escribir32(ev, 3)                                         # comprobación periódica
        self.uc.mem_write(imp + 0x2A2, b"\2")                         # esperando el reposo
        self.uc.mem_write(imp + 0x1E8, struct.pack("<2f", 255, 5000))  # potencia y exposición en ms
        self.uc.mem_write(0x171140 + 0xF0, b"\0\0\1")                 # potencia tomada de cada capa
        self.escribir32(0x171140 + 0xE4, 255)
        self.assertEqual(self.llamar(EXPONER, ctx, ev), 0)
        h = self.hechos
        inicio = struct.unpack("<Q", self.uc.mem_read(imp + 0x2C0, 8))[0]
        muestra = h.index(("write", 7, b"\xfe\x08"))
        abre = h.index(("open", "/sys/class/pwm/pwmchip0/pwm0/duty_cycle"))
        self.assertEqual(h[abre + 1:abre + 3], [("write", 9, b"100"), ("close", 9)])
        self.assertLess(muestra, abre)
        self.assertLess(abre + 2, h.index(("hora", inicio)))


if __name__ == "__main__":
    unittest.main()
