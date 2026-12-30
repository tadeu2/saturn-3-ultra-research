#!/usr/bin/env python3
"""Crea un ChituUpgrade.bin que prueba el USB sin grabar nada en la impresora.

Al encender, el cargador lee datos de relleno del USB, los verifica, muestra
USB_OK y se detiene a propósito. Después la impresora arranca como siempre.
No contiene firmware ni ninguna orden de escritura.
"""
import argparse
import hashlib
import sys
from pathlib import Path

from imagen_vuelta_atras import empaquetar, montar

# Los mismos tamaños que la imagen de vuelta atrás, para que la prueba sea equivalente.
TAMANOS = (0x2300000, 0x7B000)
REPETICIONES = 3


def construir_prueba():
    relleno = [hashlib.shake_256(b"saturn-3-ultra-research %d" % i).digest(n) for i, n in enumerate(TAMANOS)]
    verificar, cuerpo = empaquetar(relleno)
    verificar = sum(verificar, [])
    lineas = ["# Prueba del USB: no graba nada", *verificar]
    for _ in range(REPETICIONES):  # mantiene el mensaje a la vista y repite la lectura
        lineas += ["bootframebuffer progressbar 100 USB_OK", *verificar]
    # Orden inexistente a propósito: el cargador se detiene y sigue el arranque normal.
    return montar([*lineas, "bootframebuffer progressbar 100 USB_OK", "fin_de_la_prueba"], cuerpo)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("salida", type=Path)
    a = p.parse_args()
    imagen = construir_prueba()
    try:
        with open(a.salida, "xb") as f:
            f.write(imagen)
    except OSError as e:
        sys.exit(f"ERROR: {e}")
    print(f"Creada: {a.salida}\nSHA-256: {hashlib.sha256(imagen).hexdigest()}")


if __name__ == "__main__":
    main()
