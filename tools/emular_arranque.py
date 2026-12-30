#!/usr/bin/env python3
"""Ejecuta en el PC la actualización por USB del cargador de arranque real.

Extrae U-Boot del ChituUpgrade.bin oficial V1.6.0 y emula su orden `usbstar`.
El análisis del guion, la versión, `crc32`, `cmp` y la parada ante errores son
código real. USB, memoria NAND y pantalla son simulados.  Requiere `unicorn`.
"""
import argparse
import lzma
import struct
from pathlib import Path

BASE, RAM, FIN = 0x23E00000, 0x20000000, 0x28000000
PILA, GD, MONTON, RETORNO = 0x26000000, 0x26100000, 0x26200000, 0x27000000
USBSTAR, PRINTF, MALLOC, FREE, GETENV = 0x23E1BAF0, 0x23E145C0, 0x23E14EC4, 0x23E14C98, 0x23E13F74
# espera, vigilante, teclado y pines de la pantalla
# y vaciado de caché
NADA = (0x23E70D64, 0x23E3102C, 0x23E14684, 0x23E2E3DC, 0x23E2E348, 0x23E004A0)
TABLA_ORDENES = 0x23EA1EF8
BSS, FIN_BSS = 0x23EA26DC, 0x24000000  # variables que el cargador pone a cero al arrancar
# Ajustes que deja grabados el firmware oficial; el pitido se omite porque es hardware.
ENTORNO = {"UpgradeImage": "ChituUpgrade.bin", "UsbUpgradeImage": "ChituUpgrade.bin", "UpgradeStatus": "0",
           "lcd_backlight_pad": "90", "lcd_backlight_inversion": "0", "rotate_enable": "1", "rotate_mode": "1"}
# alto, ancho, dirección y giro de la imagen en pantalla
PANTALLA = {0x23EB8EB0: 800, 0x23EB8EB4: 480, 0x23EB8EB8: 0x24000000, 0x23EB8EC0: 0}
REALES = {"crc32", "cmp", "crccheck", "usbstar", "bootframebuffer"}


def extraer_uboot(oficial):
    u = oficial[0x17000:0x17000 + 0x3F570]
    return lzma.LZMADecompressor().decompress(u[u.index(b"\xfd7zXZ\0"):])


class Arranque:
    def __init__(self, uboot, usb, entorno=None):
        import unicorn as uc
        import unicorn.arm_const as arm
        self.uc, self.arm, self.usb = uc, arm, usb
        self.env = {**ENTORNO, **(entorno or {})}
        self.ordenes, self.grabaciones, self.mensajes, self.monton = [], [], [], MONTON
        self.fallo = None
        m = self.m = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        m.mem_map(RAM, FIN - RAM)
        m.mem_write(BASE, uboot)
        m.mem_write(BSS, bytes(FIN_BSS - BSS))
        self.gancho(PRINTF, self.printf)
        self.gancho(MALLOC, self.malloc)
        self.gancho(FREE, lambda: 0)
        self.gancho(GETENV, lambda: self.cadena(self.env.get(self.texto(self.r(0)))))
        for x in NADA:
            self.gancho(x, lambda: 0)
        for nombre, f in self.tabla(uboot).items():
            if nombre not in REALES:
                self.gancho(f, lambda n=nombre: self.orden(n))

    @staticmethod
    def tabla(u):
        def fila(o):
            return struct.unpack_from("<7I", u, o)

        def vale(o):
            n, maximo, rep, f = fila(o)[:4]
            return BASE <= n < BASE + len(u) and maximo < 300 and rep < 2 and BASE <= f < BASE + len(u)

        o, t = TABLA_ORDENES - BASE, {}
        while vale(o - 28):
            o -= 28
        while vale(o):
            n, _, _, f = fila(o)[:4]
            t[u[n - BASE:u.index(b"\0", n - BASE)].decode()] = f
            o += 28
        return t

    def r(self, i):
        return self.m.reg_read(getattr(self.arm, f"UC_ARM_REG_R{i}"))

    def texto(self, a):
        return bytes(self.m.mem_read(a, 512)).split(b"\0", 1)[0].decode("latin1")

    def palabra(self, a):
        return struct.unpack("<I", self.m.mem_read(a, 4))[0]

    def malloc(self, n=None):
        a, self.monton = self.monton, self.monton + ((self.r(0) if n is None else n) + 63 & ~31)
        return a

    def cadena(self, s):
        if s is None:
            return 0
        a = self.malloc(len(s) + 1)
        self.m.mem_write(a, s.encode() + b"\0")
        return a

    def printf(self):
        self.mensajes.append(self.texto(self.r(0)))
        return 0

    def gancho(self, a, f):
        def g(m, *_):
            try:
                v = f()
            except Exception as e:  # unicorn ocultaría la excepción
                self.fallo = e
                m.emu_stop()
                return
            m.reg_write(self.arm.UC_ARM_REG_R0, v & 0xFFFFFFFF)
            m.reg_write(self.arm.UC_ARM_REG_PC, m.reg_read(self.arm.UC_ARM_REG_LR))
        self.m.hook_add(self.uc.UC_HOOK_CODE, g, begin=a, end=a)

    def orden(self, nombre):
        """Órdenes que tocan hardware: se anotan y se simula su efecto."""
        argc, argv = self.r(2), self.r(3)
        v = [self.texto(self.palabra(argv + 4 * i)) for i in range(argc)]
        self.ordenes.append(" ".join(v))
        if nombre == "setenv":
            self.env[v[1]] = " ".join(v[2:])
        elif nombre == "bootlogo":
            for a, x in PANTALLA.items():
                self.m.mem_write(a, struct.pack("<I", x))
        elif nombre == "fatload":
            if v[1:3] != ["usb", "0"] or v[4] != "ChituUpgrade.bin":
                return 1
            a, n, pos = int(v[3], 16), int(v[5], 16), int(v[6], 16)
            if pos >= len(self.usb):
                return 1
            self.m.mem_write(a, self.usb[pos:pos + n])  # si falta archivo, carga menos sin avisar
        elif nombre == "ubi" and v[1].startswith("write"):
            n = int(v[4], 16)
            self.grabaciones.append((v[1], v[3], n, bytes(self.m.mem_read(int(v[2], 16), n))))
        elif nombre in ("nand", "writecis") or nombre == "ubi" and v[1] != "part":
            self.grabaciones.append((" ".join(v), None, 0, b""))
        return 0

    def pantalla(self):
        """Imagen (ancho, alto, píxeles BGRA) que ha dibujado el cargador."""
        alto, ancho, a, _ = PANTALLA.values()
        return ancho, alto, bytes(self.m.mem_read(a, ancho * alto * 4))

    def usbstar(self):
        m, arm = self.m, self.arm
        for reg, v in ((arm.UC_ARM_REG_SP, PILA), (arm.UC_ARM_REG_R9, GD), (arm.UC_ARM_REG_LR, RETORNO)):
            m.reg_write(reg, v)
        m.emu_start(USBSTAR, RETORNO)
        if self.fallo:
            raise self.fallo
        return self.env.get("UpgradeDone") == "1" and "reset" in self.ordenes


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("oficial", type=Path)
    p.add_argument("imagen", type=Path)
    a = p.parse_args()
    e = Arranque(extraer_uboot(a.oficial.read_bytes()), a.imagen.read_bytes())
    ok = e.usbstar()
    print("\n".join(e.ordenes))
    print("COMPLETADA" if ok else "DETENIDA", "- grabaciones:", [g[:3] for g in e.grabaciones])


if __name__ == "__main__":
    main()
