#!/usr/bin/env python3
"""Prepara la imagen de vuelta atrás: solo la partición `customer` original.

Parte del ChituUpgrade.bin oficial V1.6.0 que tenga el usuario. No añade código
propio a la impresora ni toca el cargador, el sistema o los ajustes.

La imagen contiene firmware de Elegoo: no se debe publicar.
"""
import argparse
import hashlib
import re
import sys
import zlib
from pathlib import Path

SHA_OFICIAL = "34aede921fd032706e69f490d4de3d120da0885a99fed48664499232540b84c2"
VERSION = "V1.6.0"
TAM_GUION = 0x4000
ALINEA = 0x1000
RAM = 0x21000000
CARGA = re.compile(r"fatload usb 0 0x21000000 \$\(UpgradeImage\) (0x[0-9a-f]+) (0x[0-9a-f]+)$")


class ErrorImagen(Exception):
    pass


def leer_guion(datos):
    return datos[:TAM_GUION].split(b"\xff", 1)[0].decode("ascii")


def partes_customer(datos):
    """Devuelve [(contenido, orden de grabación)] de `customer`, ya verificadas."""
    trozos = leer_guion(datos).split("# File Partition: customer.es\n")
    if len(trozos) != 2:
        raise ErrorImagen("el guion no tiene una única sección customer")
    lineas = [x.strip() for x in trozos[1].split("# File Partition:")[0].splitlines() if x.strip()]
    if not lineas or lineas.pop(0) != "ubi part UBI" or not lineas or len(lineas) % 3:
        raise ErrorImagen("la sección customer no tiene la forma esperada")
    partes = []
    for carga, control, graba in zip(*[iter(lineas)] * 3):
        m = CARGA.match(carga)
        if not m or not control.startswith("crccheck ") or not graba.startswith(f"ubi write.part {RAM:#x} customer "):
            raise ErrorImagen(f"orden inesperada: {carga} / {graba}")
        tam, pos = (int(x, 16) for x in m.groups())
        bloque = datos[pos:pos + tam]
        if len(bloque) != tam or bloque[-8:].lower() != b"%08x" % zlib.crc32(bloque[:-8]):
            raise ErrorImagen("una parte de customer está dañada")
        partes.append((bloque[:-8], graba))
    return partes


def empaquetar(contenidos):
    """Devuelve (órdenes que cargan y verifican cada contenido, cuerpo del archivo)."""
    ordenes, cuerpo = [], b""
    for contenido in contenidos:
        n, pos = len(contenido), TAM_GUION + len(cuerpo)
        # El arranque calcula el CRC en RAM y `cmp` detiene el guion si no coincide.
        # `crccheck`, la orden que usa el oficial, no comprueba nada en esta impresora.
        ordenes.append([f"fatload usb 0 {RAM:#x} $(UpgradeImage) {n + 8:#x} {pos:#x}",
                        f"crc32 {RAM:#x} {n:#x} {RAM + n + 4:#x}",
                        f"cmp.l {RAM + n:#x} {RAM + n + 4:#x} 1"])
        cuerpo += contenido + zlib.crc32(contenido).to_bytes(4, "little") + bytes(4)
        cuerpo += b"\xff" * (-len(cuerpo) % ALINEA)
    return ordenes, cuerpo


def montar(lineas, cuerpo):
    guion = ["# <- this is for comment / total file size must be less than 4KB",
             f"#upgrade_bin_version={VERSION}", "#upgrade_force=1", "", *lineas, "",
             "% <- this is end of script symbol", ""]
    texto = "\n".join(guion).encode("ascii")
    if len(texto) >= 4096:
        raise ErrorImagen("el guion es demasiado largo")
    return texto.ljust(TAM_GUION, b"\xff") + cuerpo + b"12345678" + texto[:16]


def construir(datos, sha=SHA_OFICIAL):
    if hashlib.sha256(datos).hexdigest() != sha:
        raise ErrorImagen(f"no es el ChituUpgrade.bin oficial {VERSION}, o está dañado")
    partes = partes_customer(datos)
    verificar, cuerpo = empaquetar([contenido for contenido, _ in partes])
    lineas = ["# Comprobar todo antes de grabar", *sum(verificar, []), "", "# Grabar customer", "ubi part UBI"]
    for ordenes, (_, graba) in zip(verificar, partes):
        lineas += [*ordenes, graba]
    return montar(lineas, cuerpo)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("oficial", type=Path, help="ChituUpgrade.bin oficial V1.6.0")
    p.add_argument("salida", type=Path, help="archivo que se crea, o que se revisa con --comprobar")
    p.add_argument("--comprobar", action="store_true", help="no escribe: revisa una copia, por ejemplo la del USB")
    a = p.parse_args()
    try:
        imagen = construir(a.oficial.read_bytes())
        if not a.comprobar:
            with open(a.salida, "xb") as f:  # nunca sobrescribe
                f.write(imagen)
        if a.salida.read_bytes() != imagen:
            raise ErrorImagen(f"{a.salida} no coincide: no lo uses")
    except (ErrorImagen, OSError) as e:
        sys.exit(f"ERROR: {e}")
    print(f"Correcto: {a.salida}\nSHA-256: {hashlib.sha256(imagen).hexdigest()}")


if __name__ == "__main__":
    main()
