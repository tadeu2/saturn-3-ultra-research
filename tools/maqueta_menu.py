#!/usr/bin/env python3
"""Maqueta de un «Test de resina» dentro del menú de la Saturn 3 Ultra.

Las pantallas nuevas se construyen con los mismos elementos que usa widget.bin,
pero aquí solo se dibujan: los botones no hacen nada, porque su comportamiento
está dentro del programa de la impresora. No genera nada instalable.
"""
import argparse
from pathlib import Path

from menu import (ALINEAR, BORDE, BORDE_ANCHO, BOTON, COLOR, FONDO, P_FUENTE, P_IMAGEN, P_PADRE,
                  P_TEXTO, RADIO, TEXTO, X, Y, Dibujo, Elemento, Menu, leer_textos)

GRIS, PULSADO, VERDE, ROJO, BLANCO, APAGADO = 0x1A1A1A, 0x313131, 0x4FAE2A, 0xC0392B, 0xFFFFFF, 0x808080
CASILLA = 0x2D2D2D
CENTRO, IZQUIERDA = 9, 7
VENTANA = 39  # primer número libre
ESPANOL = 4


class Hoja:
    """Lista de elementos y los textos que el programa les pondría."""

    def __init__(self):
        self.elementos, self.textos = [], {}

    def poner(self, tipo, x, y, w=0, h=0, texto=None, padre=None, **props):
        e = Elemento(len(self.elementos), tipo, x, y, w, h)
        claves = {"fondo": (0, FONDO), "radio": (0, RADIO), "color": (0, COLOR), "letra": (0, P_FUENTE),
                  "icono": (0, P_IMAGEN), "alinear": (0, ALINEAR), "alinear_texto": (2, ALINEAR), "texto_x": (2, X),
                  "texto_y": (2, Y), "alinear_icono": (1, ALINEAR), "icono_x": (1, X), "borde": (0, BORDE),
                  "borde_ancho": (0, BORDE_ANCHO)}
        if padre is not None:
            e.props.append((0, P_PADRE, padre, 0))
        for k, v in props.items():
            parte, p = claves[k]
            e.props.append((parte, p, 0xFF000000 | v if k in ("fondo", "color", "borde") else v & 0xFFFFFFFF, 0))
        self.elementos.append(e)
        if texto:
            self.textos[e.id] = texto
        return e.id


def tiempos_de(inicial_ms, salto_ms, zonas):
    return [inicial_ms + salto_ms * i for i in range(zonas)]


def segundos(ms):
    return f"{ms / 1000:.2f}".rstrip("0").ljust(3, "0").replace(".", ",") + " s"


def placa(h, x, y, w, alto, tiempos, letra, terminadas=0, elegida=None):
    """Vista de la plataforma con el tiempo de cada zona: dos filas, como en modulo/test_resina.c."""
    cols = len(tiempos) // 2
    aw, ah = (w - 6 * (cols - 1)) // cols, (alto - 6) // 2
    for i, ms in enumerate(tiempos):
        hecho = i < terminadas
        h.poner(BOTON, x + i % cols * (aw + 6), y + i // cols * (ah + 6), aw, ah, segundos(ms)[:-2], radio=6,
                fondo=VERDE if i == elegida else CASILLA, color=APAGADO if hecho else BLANCO, letra=letra,
                alinear_texto=CENTRO, borde=APAGADO if hecho else VERDE, borde_ancho=2)


def ajustes(inicial_ms=1600, salto_ms=200, zonas=8, luz=100):
    h = Hoja()
    filas = (("Tiempo inicial", segundos(inicial_ms)), ("Aumento por zona", segundos(salto_ms)),
             ("Número de zonas", str(zonas)), ("Potencia de luz", f"{luz} %"))
    for i, (nombre, valor) in enumerate(filas):
        y = 84 + i * 68
        fila = h.poner(BOTON, 162, y, 342, 60, radio=12, fondo=GRIS)
        h.poner(TEXTO, 14, 0, texto=nombre, padre=fila, color=BLANCO, letra=20, alinear=IZQUIERDA)
        h.poner(BOTON, 184, 6, 44, 48, "–", padre=fila, radio=8, fondo=PULSADO, color=BLANCO, letra=26,
                alinear_texto=CENTRO)
        h.poner(BOTON, 228, 6, 66, 48, valor, padre=fila, color=BLANCO, letra=20, alinear_texto=CENTRO, fondo=GRIS)
        h.poner(BOTON, 294, 6, 44, 48, "+", padre=fila, radio=8, fondo=PULSADO, color=BLANCO, letra=26,
                alinear_texto=CENTRO)
    h.poner(BOTON, 512, 84, 224, 264, radio=12, fondo=GRIS)
    h.poner(TEXTO, 524, 94, texto="Segundos por zona", color=APAGADO, letra=18)
    placa(h, 522, 126, 204, 212, tiempos_de(inicial_ms, salto_ms, zonas), 18)
    h.poner(BOTON, 162, 364, 574, 64, "Imprimir test", radio=12, fondo=VERDE, color=BLANCO, letra=26,
            alinear_texto=CENTRO)
    return h


def en_marcha(tiempos, capa=42, capas=100, terminadas=3):
    h = Hoja()
    h.poner(BOTON, 162, 84, 330, 264, radio=12, fondo=GRIS)
    h.poner(TEXTO, 182, 100, texto="Capa", color=APAGADO, letra=20)
    h.poner(TEXTO, 182, 124, texto=f"{capa} / {capas}", color=BLANCO, letra=44)
    h.poner(BOTON, 182, 192, 290, 12, radio=6, fondo=PULSADO)
    h.poner(BOTON, 182, 192, 290 * capa // capas, 12, radio=6, fondo=VERDE)
    h.poner(TEXTO, 182, 226, texto="Exponiendo ahora", color=APAGADO, letra=20)
    h.poner(TEXTO, 182, 252, texto=f"{len(tiempos) - terminadas} zonas de {len(tiempos)}", color=BLANCO, letra=28)
    h.poner(TEXTO, 182, 300, texto="Las zonas grises ya han\nterminado en esta capa", color=APAGADO, letra=18)
    h.poner(BOTON, 504, 84, 232, 264, radio=12, fondo=GRIS)
    placa(h, 514, 94, 212, 244, tiempos, 18, terminadas)
    h.poner(BOTON, 162, 364, 574, 64, "Detener", radio=12, fondo=ROJO, color=BLANCO, letra=26, alinear_texto=CENTRO)
    return h


def resultado(tiempos, elegida=3, nombre="Resina 1", luz=100):
    h = Hoja()
    h.poner(TEXTO, 162, 82, texto="Toca la zona que haya salido mejor", color=BLANCO, letra=22)
    placa(h, 162, 118, 574, 156, tiempos, 26, elegida=elegida)
    h.poner(BOTON, 162, 286, 574, 62, radio=12, fondo=GRIS)
    h.poner(TEXTO, 182, 306, texto=f"{nombre}:  {segundos(tiempos[elegida])},  luz {luz} %", color=BLANCO, letra=22)
    h.poner(BOTON, 162, 364, 574, 64, "Guardar perfil", radio=12, fondo=VERDE, color=BLANCO, letra=26,
            alinear_texto=CENTRO)
    return h


def herramientas(elementos):
    """La pantalla original con cuatro filas y un botón más (el icono es uno existente)."""
    nuevos, puestos = [], {11: 0, 12: 1, 13: 2, 14: 3, 15: 4, 27: 5}
    for e in elementos:
        if e.id in puestos:
            n = puestos[e.id]
            e = Elemento(e.id, e.tipo, 162 + 293 * (n % 2), 84 + 88 * (n // 2), 281, 80, e.dato, e.marcas, e.props)
        nuevos.append(e)
    base = next(e for e in nuevos if e.id == 14)
    props = [(q, p, 61 if (q, p) == (0, P_IMAGEN) else v, s) for q, p, v, s in base.props if p != P_TEXTO]
    nuevos.append(Elemento(len(elementos), BOTON, 162, 348, 281, 80, 0, base.marcas, props))
    return nuevos


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("recursos", type=Path, help="carpeta customer/resources extraída")
    p.add_argument("salida", type=Path, help="carpeta donde guardar los PNG")
    a = p.parse_args()
    menu = Menu((a.recursos / "widget.bin").read_bytes())
    t = leer_textos((a.recursos / "translation.bin").read_bytes())[ESPANOL]
    marco = {e.id: e for e in menu.ventanas[0]}
    volver = [e for e in menu.ventanas[8] if e.id in (0, 3)]
    a.salida.mkdir(parents=True, exist_ok=True)

    def dibujar(nombre, titulo, elementos, textos, ocultar=(), con_volver=True):
        d = Dibujo(a.recursos, t)
        d.ventana([marco[i] for i in (0, 3, 6, 8)], {6: titulo})
        if con_volver:
            d.ventana(volver)
        d.ventana(elementos, textos, ocultar).convert("RGB").save(a.salida / f"{nombre}.png")

    herr = herramientas(menu.ventanas[3])
    dibujar("1-herramientas", "Herramientas", herr,
            {12: t[2], 13: t[75], 14: t[3], 45: "Test de \nresina"}, {0, 1, 3, 28, 16, 43})
    aj = ajustes()
    dibujar("2-ajustes", "Test de resina", aj.elementos, aj.textos)
    ma = en_marcha(tiempos_de(1600, 200, 8))
    dibujar("3-en-marcha", "Test de resina", ma.elementos, ma.textos, con_volver=False)
    re = resultado(tiempos_de(1600, 200, 8))
    dibujar("4-resultado", "Resultado del test", re.elementos, re.textos)
    # Comprueba que las pantallas nuevas caben en el formato del archivo original.
    menu.ventanas[3], menu.ventanas[VENTANA], menu.ventanas[VENTANA + 1] = herr, aj.elementos, ma.elementos
    menu.ventanas[VENTANA + 2] = re.elementos
    datos = menu.bytes()
    if Menu(datos).bytes() != datos:
        raise SystemExit("error: el menú ampliado no se relee igual")
    print(f"4 maquetas en {a.salida}; menú ampliado de {len(menu.ventanas)} ventanas releído sin diferencias")


if __name__ == "__main__":
    main()
