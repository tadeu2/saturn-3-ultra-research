#!/usr/bin/env python3
"""Simula en el PC un test de resina con una exposición distinta por zona.

Genera las imágenes que recibiría la pantalla en cada paso, las descodifica y
comprueba que cada píxel acumula el tiempo previsto. No habla con la impresora
ni crea archivos imprimibles.

Ejemplo:
    python3 tools/test_resina.py --tiempos 1.6 1.8 2.0 2.2 2.4 2.6 2.8 3.0
"""
import argparse
import struct
import zlib
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

from imagen_lcd import ALTO, ANCHO, NIVEL_MAX, codificar, descodificar

PASO_X_MM, PASO_Y_MM = 0.019, 0.024  # tamaño de píxel de la Saturn 3 Ultra
SPI_HZ = 30_000_000
MAX_ZONAS = 8
TIEMPO_MIN_MS, TIEMPO_MAX_MS = 500, 20_000
SALTO_MIN_MS = 50
ANCHURAS_MM = (0.10, 0.15, 0.20, 0.30, 0.40, 0.60)

FUENTE = {
    "0": "01110 10001 10011 10101 11001 10001 01110", "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00110 01000 10000 11111", "3": "01110 10001 00001 00110 00001 10001 01110",
    "4": "00010 00110 01010 10010 11111 00010 00010", "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "00110 01000 10000 11110 10001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110", "9": "01110 10001 10001 01111 00001 00010 01100",
    ".": "00000 00000 00000 00000 00000 01100 01100",
}


@dataclass(frozen=True)
class Rect:
    """Rectángulo en píxeles; x1 e y1 quedan fuera."""
    x0: int
    y0: int
    x1: int
    y1: int


@dataclass(frozen=True)
class Zona:
    area: Rect
    ms: int


@dataclass(frozen=True)
class Paso:
    ms: int            # tiempo con la luz encendida en este paso
    activas: tuple     # índices de las zonas que siguen expuestas


def rect_mm(x, y, w, h):
    return Rect(round(x / PASO_X_MM), round(y / PASO_Y_MM),
                round((x + w) / PASO_X_MM), round((y + h) / PASO_Y_MM))


# --- planificación -----------------------------------------------------------

def crear_zonas(tiempos_ms, ancho=ANCHO, alto=ALTO):
    """Reparte la pantalla en una cuadrícula, una celda por tiempo."""
    n = len(tiempos_ms)
    if not 1 <= n <= MAX_ZONAS:
        raise ValueError(f"se admiten de 1 a {MAX_ZONAS} zonas")
    for t in tiempos_ms:
        if not TIEMPO_MIN_MS <= t <= TIEMPO_MAX_MS:
            raise ValueError(f"tiempo fuera de límites: {t} ms")
    orden = sorted(set(tiempos_ms))
    if any(b - a < SALTO_MIN_MS for a, b in zip(orden, orden[1:])):
        raise ValueError(f"los tiempos deben diferir al menos {SALTO_MIN_MS} ms")
    filas = 1 if n < 4 else 2  # mismo reparto que modulo/test_resina.c
    cols = -(-n // filas)
    return [Zona(Rect(ancho * (i % cols) // cols, alto * (i // cols) // filas,
                      ancho * (i % cols + 1) // cols, alto * (i // cols + 1) // filas), t)
            for i, t in enumerate(tiempos_ms)]


def planificar(zonas):
    """Un paso por tiempo distinto. Las zonas terminadas se quitan de la imagen."""
    pasos, previo = [], 0
    for t in sorted({z.ms for z in zonas}):
        pasos.append(Paso(t - previo, tuple(i for i, z in enumerate(zonas) if z.ms >= t)))
        previo = t
    return pasos


# --- imágenes: listas de tramos (nivel, longitud) -----------------------------

def _unir(tramos):
    out = []
    for v, n in tramos:
        if n and out and out[-1][0] == v:
            out[-1] = (v, out[-1][1] + n)
        elif n:
            out.append((v, n))
    return out


def dibujar(blancos, huecos=(), ancho=ANCHO, alto=ALTO):
    """Pinta rectángulos blancos y después recorta los huecos."""
    ys = sorted({0, alto, *(y for r in (*blancos, *huecos) for y in (r.y0, r.y1))})
    if ys[0] < 0 or ys[-1] > alto:
        raise ValueError("dibujo fuera de la pantalla")
    out = []
    for a, b in zip(ys, ys[1:]):
        bl = [r for r in blancos if r.y0 <= a < r.y1]
        hu = [r for r in huecos if r.y0 <= a < r.y1]
        xs = sorted({0, ancho, *(x for r in (*bl, *hu) for x in (r.x0, r.x1))})
        if xs[0] < 0 or xs[-1] > ancho:
            raise ValueError("dibujo fuera de la pantalla")
        fila = [(NIVEL_MAX if any(r.x0 <= x < r.x1 for r in bl)
                 and not any(r.x0 <= x < r.x1 for r in hu) else 0, x2 - x)
                for x, x2 in zip(xs, xs[1:])]
        out += _unir(fila) * (b - a)
    return _unir(out)


def _segmentos(zonas, ancho, alto):
    """Recorre la pantalla como tramos (índice de zona o None, longitud)."""
    ys = sorted({0, alto, *(y for z in zonas for y in (z.area.y0, z.area.y1))})
    for a, b in zip(ys, ys[1:]):
        fila, x = [], 0
        for i, z in sorted(((i, z) for i, z in enumerate(zonas) if z.area.y0 <= a < z.area.y1),
                           key=lambda p: p[1].area.x0):
            if z.area.x0 < x:
                raise ValueError("las zonas se solapan")
            fila += [(None, z.area.x0 - x), (i, z.area.x1 - z.area.x0)]
            x = z.area.x1
        fila.append((None, ancho - x))
        fila = [t for t in fila if t[1]]
        for _ in range(b - a):
            yield from fila


def cruzar(*listas):
    """Recorre varias listas de tramos a la vez: (valores, longitud)."""
    its = [iter(x) for x in listas]
    act = [list(next(i)) for i in its]
    while True:
        n = min(a[1] for a in act)
        yield tuple(a[0] for a in act), n
        fin = 0
        for k, a in enumerate(act):
            a[1] -= n
            if a[1] == 0:
                sig = next(its[k], None)
                if sig is None:
                    fin += 1
                else:
                    act[k] = list(sig)
        if fin:
            if fin != len(act):
                raise ValueError("las imágenes no miden lo mismo")
            return


def imagen_del_paso(capa, zonas, paso, ancho=ANCHO, alto=ALTO):
    """La capa original con las zonas ya terminadas en negro."""
    activas = set(paso.activas)
    out = []
    for (niv, zona), n in cruzar(capa, _segmentos(zonas, ancho, alto)):
        if niv and zona is None:
            raise ValueError("hay dibujo fuera de las zonas")
        out.append((niv if zona in activas else 0, n))
    return _unir(out)


# --- pieza de calibración -------------------------------------------------------

def _texto(texto, x, y, celda):
    out = []
    for k, c in enumerate(texto):
        for f, fila in enumerate(FUENTE[c].split()):
            out += [rect_mm(x + (k * 6 + i) * celda, y + f * celda, celda, celda)
                    for i, p in enumerate(fila) if p == "1"]
    return out


def pieza(zona):
    """Devuelve (placa, relieves, huecos): barras, ranuras, pilares y el tiempo."""
    a = zona.area
    ancho, alto = 40.0, 32.0
    x = ((a.x0 + a.x1) * PASO_X_MM - ancho) / 2
    y = ((a.y0 + a.y1) * PASO_Y_MM - alto) / 2
    if x < a.x0 * PASO_X_MM or y < a.y0 * PASO_Y_MM:
        raise ValueError("la pieza no cabe en la zona")
    placa = [rect_mm(x, y, ancho, alto)]
    relieves = _texto(f"{zona.ms / 1000:.2f}", x + 3, y + 3, 0.8)
    relieves.append(rect_mm(x + 20, y + 13, 18, 7))  # bloque con ranuras
    huecos = []
    for k, w in enumerate(ANCHURAS_MM):
        relieves.append(rect_mm(x + 3 + 2.5 * k, y + 13, w, 7))
        huecos.append(rect_mm(x + 22 + 2.5 * k, y + 14, w, 5))
        relieves.append(rect_mm(x + 3 + 5 * k, y + 24, w, w))
    return placa, relieves, huecos


def capas_de_prueba(zonas):
    """Las dos secciones distintas de la pieza: placa y detalle."""
    p, r, h = [], [], []
    for z in zonas:
        a, b, c = pieza(z)
        p, r, h = p + a, r + b, h + c
    return {"placa": dibujar(p), "detalle": dibujar(r, h)}


# --- simulación -------------------------------------------------------------------

def simular(capa, zonas, ancho=ANCHO, alto=ALTO):
    """Codifica cada paso, lo descodifica y comprueba la dosis de cada píxel."""
    pasos = planificar(zonas)
    bytes_paso = [codificar(imagen_del_paso(capa, zonas, p, ancho, alto), ancho) for p in pasos]
    comprobar(capa, zonas, pasos, bytes_paso, ancho, alto)
    return pasos, bytes_paso


def comprobar(capa, zonas, pasos, bytes_paso, ancho=ANCHO, alto=ALTO):
    vistas = [descodificar(b, ancho * alto) for b in bytes_paso]
    pos = 0
    for (orig, zona, *niveles), n in cruzar(capa, _segmentos(zonas, ancho, alto), *vistas):
        dosis = sum(niv * p.ms for niv, p in zip(niveles, pasos))
        previsto = orig * zonas[zona].ms if zona is not None else 0
        if dosis != previsto or any(niv not in (0, orig) for niv in niveles):
            raise ValueError(f"dosis incorrecta en x={pos % ancho}, y={pos // ancho}")
        pos += n


def transmision_ms(datos):
    """Tiempo mínimo de envío por SPI, sin contar lectura ni preparación."""
    return len(datos) * 8 * 1000 / SPI_HZ


# --- vista previa -------------------------------------------------------------------

def guardar_mapa(ruta, capa, zonas, escala=8):
    """PNG en gris: más claro significa más exposición."""
    finales, total = [], 0
    valores = []
    ts = [z.ms for z in zonas]
    lo, hi = min(ts), max(ts)
    for (niv, zona), n in cruzar(capa, _segmentos(zonas, ANCHO, ALTO)):
        total += n
        finales.append(total)
        g = 0 if not niv or zona is None else 90 + 165 * (zonas[zona].ms - lo) // max(hi - lo, 1)
        valores.append(255 if niv and hi == lo else g)
    w, h = ANCHO // escala, ALTO // escala
    filas = bytearray()
    for y in range(h):
        filas.append(0)
        base = (y * escala + escala // 2) * ANCHO + escala // 2
        filas += bytes(valores[bisect_right(finales, base + x * escala)] for x in range(w))

    def trozo(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    Path(ruta).write_bytes(b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
                           + trozo(b"IDAT", zlib.compress(bytes(filas), 9)) + trozo(b"IEND", b""))


def main():
    p = argparse.ArgumentParser(description="Simula un test de resina por zonas")
    p.add_argument("--tiempos", type=float, nargs="+", required=True, metavar="S",
                   help="segundos de exposición de cada zona (1 a 8)")
    p.add_argument("--error-ms", type=float, default=10,
                   help="error supuesto en cada encendido, para estimar la desviación")
    p.add_argument("--mapa", metavar="PNG", help="guarda un mapa de exposición")
    a = p.parse_args()
    try:
        zonas = crear_zonas([round(t * 1000) for t in a.tiempos])
        capas = capas_de_prueba(zonas)
        for nombre, capa in capas.items():
            pasos, datos = simular(capa, zonas)
            print(f"Capa «{nombre}»: {len(pasos)} pasos, dosis correcta en {ANCHO * ALTO} píxeles")
            for k, (paso, d) in enumerate(zip(pasos, datos), 1):
                print(f"  paso {k}: luz {paso.ms / 1000:.2f} s, zonas activas "
                      f"{', '.join(str(i + 1) for i in paso.activas)}; "
                      f"{len(d) / 1024:.0f} KiB, envío mínimo {transmision_ms(d):.0f} ms")
            extra = sum(map(transmision_ms, datos[1:]))
            print(f"  luz total {sum(x.ms for x in pasos) / 1000:.2f} s; "
                  f"cambios de imagen: al menos {extra / 1000:.2f} s más por capa")
        orden = sorted({z.ms for z in zonas})
        peor = max((orden.index(z.ms) + 1) * a.error_ms / z.ms * 100 for z in zonas)
        print(f"Con {a.error_ms:g} ms de error por encendido, la desviación máxima sería del {peor:.1f} %")
        if a.mapa:
            guardar_mapa(a.mapa, capas["detalle"], zonas)
            print("Mapa guardado en", a.mapa)
    except ValueError as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
