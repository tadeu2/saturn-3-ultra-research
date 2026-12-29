#!/usr/bin/env python3
"""Codifica y descodifica las imágenes que la Saturn 3 Ultra envía a su pantalla.

Solo trabaja con archivos en el PC; no se comunica con la impresora.
El formato se explica en docs/analisis-v1.6.0.md. Sin dependencias.
"""
import argparse

ANCHO, ALTO = 11520, 5120
MAX_TRAMO = 0x7D
NIVEL_MAX = 124
CABECERA_TEST = 0x30  # los exposure_test_image*.bin llevan 48 bytes delante


def nivel(gris):
    """Gris de 8 bits -> nivel de la pantalla (0-124), igual que el firmware."""
    return (gris >> 1) * 0x7C // 0x7F


def descodificar(datos, total=ANCHO * ALTO):
    """Devuelve una lista de tramos (nivel, longitud) que suman `total` píxeles."""
    if not datos:
        raise ValueError("imagen vacía")
    if datos[0] not in (0x00, 0x80):
        raise ValueError("el primer byte debe ser 0x00 (blanco) o 0x80 (negro)")
    actual = NIVEL_MAX if datos[0] == 0x00 else 0
    tramos, n = [[actual, 1]], 1
    for b in datos[1:]:
        if n >= total:
            break  # lo que queda es relleno
        if b & 0x80:
            actual, largo = b & 0x7F, 1
        else:
            largo = b
        if tramos[-1][0] == actual:
            tramos[-1][1] += largo
        else:
            tramos.append([actual, largo])
        n += largo
    if n != total:
        raise ValueError(f"la imagen tiene {n} píxeles y se esperaban {total}")
    return [tuple(t) for t in tramos]


def codificar(tramos, ancho=ANCHO):
    """Inversa de `descodificar`. Reinicia el tramo en cada media línea."""
    media = ancho // 2
    out, x, anterior = bytearray(), 0, None
    for niv, largo in tramos:
        if not 0 <= niv <= NIVEL_MAX or largo < 1:
            raise ValueError(f"tramo no válido: {(niv, largo)}")
        while largo:
            if anterior is None:
                if niv not in (0, NIVEL_MAX):
                    raise ValueError("el primer píxel debe ser negro o blanco")
                out.append(0x80 if niv == 0 else 0x00)
                paso = 1
            elif niv != anterior or x == media:
                out.append(0x80 | niv)
                paso = 1
                if x == media:
                    x = 0
            else:
                paso = min(largo, media - x, MAX_TRAMO)
                out.append(paso)
            anterior = niv
            x += paso
            largo -= paso
    return bytes(out)


def main():
    p = argparse.ArgumentParser(description="Comprueba una imagen de pantalla")
    p.add_argument("archivo")
    p.add_argument("--cabecera", type=lambda v: int(v, 0), default=CABECERA_TEST)
    a = p.parse_args()
    with open(a.archivo, "rb") as f:
        datos = f.read()[a.cabecera:]
    tramos = descodificar(datos)
    rehecho = codificar(tramos)
    print("píxeles:", sum(n for _, n in tramos))
    print("niveles distintos:", len({v for v, _ in tramos}))
    print("bytes útiles:", len(rehecho), "de", len(datos))
    igual = datos.startswith(rehecho) and not any(datos[len(rehecho):])
    print("recodificación idéntica:", "sí" if igual else "NO")
    return 0 if igual else 1


if __name__ == "__main__":
    raise SystemExit(main())
