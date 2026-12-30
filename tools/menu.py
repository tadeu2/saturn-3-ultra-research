#!/usr/bin/env python3
"""Lee y dibuja las pantallas del menú de la Saturn 3 Ultra (firmware V1.6.0).

Necesita la carpeta `customer/resources` extraída del firmware oficial, que no se
publica. El dibujo es una aproximación en el PC, no una captura de la impresora.
"""
import argparse
import struct
from dataclasses import dataclass, field
from pathlib import Path

MAGIA_MENU, MAGIA_TEXTOS = 0x12FD1001, 0x12FD1000
CAJA, BOTON, IMAGEN, TEXTO, CAMPO = 0, 1, 2, 3, 7
# Propiedades propias del menú; las demás son estilos de LVGL 8.
P_IMAGEN, P_TEXTO, P_FUENTE, P_PADRE = 1, 2, 3, 4
FONDO, FONDO_OPA, BORDE, BORDE_OPA, BORDE_ANCHO, RADIO, OPA, COLOR = 0x20, 0x21, 0x30, 0x31, 0x1032, 0x60, 0x62, 0x457
ANCHO, ALTO, X, Y, ALINEAR = 0x1001, 0x1004, 0x1007, 0x1008, 0x1009
CLICABLE, OCULTO = 2, 1


@dataclass
class Elemento:
    id: int
    tipo: int
    x: int = 0
    y: int = 0
    ancho: int = 0
    alto: int = 0
    dato: int = 0
    marcas: list = field(default_factory=list)  # (marca, activar)
    props: list = field(default_factory=list)  # (parte, propiedad, valor, estado)

    def valor(self, prop, parte=0, defecto=None):
        for q, p, v, estado in self.props:
            if (q, p, estado) == (parte, prop, 0):
                return v
        return defecto

    def bytes(self):
        s = struct.pack("<HHhhhhIHH", self.id, self.tipo, self.x, self.y, self.ancho, self.alto, self.dato,
                        len(self.marcas), len(self.props))
        s += b"".join(struct.pack("<II", *m) for m in self.marcas)
        for parte, p, v, estado in self.props:
            s += struct.pack("<III", parte << 17 | (p < 32) << 16 | p, v, estado)
        return s


class Menu:
    def __init__(self, datos):
        magia, self.r1, self.r2, n, self.total, self.maximo = struct.unpack_from("<IIHHHH", datos)
        if magia != MAGIA_MENU:
            raise ValueError("no es un archivo de menú")
        self.ventanas = {}
        for i in range(n):
            pos, _, cuantos, numero = struct.unpack_from("<IHBB", datos, 16 + 8 * i)
            self.ventanas[numero] = lista = []
            for _ in range(cuantos):
                *cab, nm, np = struct.unpack_from("<HHhhhhIHH", datos, pos)
                pos += 20
                e = Elemento(*cab)
                for _ in range(nm):
                    e.marcas.append(struct.unpack_from("<II", datos, pos))
                    pos += 8
                for _ in range(np):
                    clave, v, estado = struct.unpack_from("<III", datos, pos)
                    e.props.append((clave >> 17 & 7, clave & 0xFFFF, v, estado))
                    pos += 12
                lista.append(e)

    def bytes(self):
        tabla, cuerpo, base = b"", b"", 16 + 8 * len(self.ventanas)
        for numero, lista in self.ventanas.items():
            tabla += struct.pack("<IHBB", base + len(cuerpo), 0, len(lista), numero)
            cuerpo += b"".join(e.bytes() for e in lista)
        total, maximo = sum(map(len, self.ventanas.values())), max(map(len, self.ventanas.values()))
        return struct.pack("<IIHHHH", MAGIA_MENU, self.r1, self.r2, len(self.ventanas), total, maximo) + tabla + cuerpo


def leer_textos(datos):
    """Devuelve una lista por idioma; el texto n del menú es el elemento n - 1."""
    magia, _, _, prefijo, idiomas, n = struct.unpack_from("<IIHBBH", datos)
    if magia != MAGIA_TEXTOS:
        raise ValueError("no es un archivo de textos")
    bases = struct.unpack_from(f"<{idiomas}I", datos, 14 + prefijo)
    r = []
    for base in bases:
        entradas = [struct.unpack_from("<IHH", datos, base + 8 * i) for i in range(n)]
        r.append([datos[p:p + t].split(b"\0")[0].decode("utf-8", "replace") for p, t, _ in entradas])
    return r


def colocar(al, x, y, w, h, W, H):
    """Posición de un objeto w×h dentro de otro W×H según la alineación de LVGL."""
    px = {1: 0, 4: 0, 7: 0, 0: 0, 2: (W - w) // 2, 5: (W - w) // 2, 9: (W - w) // 2}.get(al, W - w)
    py = {0: 0, 1: 0, 2: 0, 3: 0, 7: (H - h) // 2, 8: (H - h) // 2, 9: (H - h) // 2}.get(al, H - h)
    return px + x, py + y


def con_signo(v):
    return v - (1 << 32) if v >> 31 else v


class Dibujo:
    def __init__(self, recursos, textos, tamano=(800, 480)):
        from PIL import Image
        self.recursos, self.textos = Path(recursos), textos
        self.lienzo = Image.new("RGBA", tamano, "black")
        self.imagenes = {}  # sustituciones para maquetas

    def imagen(self, n):
        from PIL import Image
        if n in self.imagenes:
            return self.imagenes[n]
        ruta = self.recursos / f"image/{n}.png"
        return Image.open(ruta).convert("RGBA") if n and ruta.exists() else None

    def fuente(self, v):
        from PIL import ImageFont
        return ImageFont.truetype(str(self.recursos / "font.ttc"), v & 0xFF or 20, index=v >> 8 & 0xFF)

    def texto(self, n):
        return self.textos[n - 1] if n and n <= len(self.textos) else ""

    @staticmethod
    def color(v, opacidad=255):
        return v >> 16 & 255, v >> 8 & 255, v & 255, opacidad

    def ventana(self, elementos, textos_vivos=None, ocultar=()):
        from PIL import Image, ImageDraw
        vivos, cajas = textos_vivos or {}, {}
        for e in elementos:
            padre = e.valor(P_PADRE)
            px, py, W, H, visible = cajas.get(padre, (0, 0, *self.lienzo.size, True))
            texto = vivos.get(e.id, self.texto(e.valor(P_TEXTO, defecto=0) or e.valor(P_TEXTO, 2, 0)))
            im = self.imagen(e.valor(P_IMAGEN, defecto=0) or e.valor(P_IMAGEN, 1, 0))
            parte = 2 if e.tipo == BOTON else 0
            letra = self.fuente(e.valor(P_FUENTE, parte) or e.valor(P_FUENTE, defecto=20))
            tw = th = 0
            if texto:
                a, b, c, d = ImageDraw.Draw(self.lienzo).multiline_textbbox((0, 0), texto, font=letra)
                tw, th = c, d
            w = e.ancho or con_signo(e.valor(ANCHO, defecto=0)) or (im.width if im else tw)
            h = e.alto or con_signo(e.valor(ALTO, defecto=0)) or (im.height if im else th)
            al = e.valor(ALINEAR, defecto=0)
            x = con_signo(e.valor(X, defecto=e.x & 0xFFFFFFFF))
            y = con_signo(e.valor(Y, defecto=e.y & 0xFFFFFFFF))
            x, y = colocar(al, x, y, w, h, W, H)
            for q, p, v, estado in e.props:  # colocados junto a otro elemento
                if 5 <= p <= 16 and v in cajas and not estado:
                    rx, ry, rw, rh, _ = cajas[v]
                    x, y = self.junto(p + 5, e.x, e.y, w, h, rx - px, ry - py, rw, rh)
            x, y = px + x, py + y
            visible = visible and e.id not in ocultar and (OCULTO, 1) not in e.marcas and e.valor(OPA) != 0
            cajas[e.id] = (x, y, w, h, visible)
            if not visible or w <= 0 or h <= 0:
                continue
            capa = Image.new("RGBA", self.lienzo.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(capa)
            fondo = e.valor(FONDO)
            if fondo is not None or e.valor(BORDE_ANCHO):
                opa = e.valor(FONDO_OPA, defecto=255) if fondo is not None else 0
                borde = e.valor(BORDE_ANCHO, defecto=0)
                linea = self.color(e.valor(BORDE, defecto=0), e.valor(BORDE_OPA, defecto=255) & 255)
                d.rounded_rectangle((x, y, x + w - 1, y + h - 1), min(e.valor(RADIO, defecto=0), w // 2, h // 2),
                                    self.color(fondo or 0, opa & 255), linea if borde else None, borde)
            if im and e.valor(OPA, 1) != 0:
                q = 1 if e.tipo == BOTON else 0
                ix, iy = colocar(e.valor(ALINEAR, q, 9) if q else 0, con_signo(e.valor(X, q, 0)) if q else 0,
                                 con_signo(e.valor(Y, q, 0)) if q else 0, im.width, im.height, w, h)
                capa.alpha_composite(im, (max(x + ix, 0), max(y + iy, 0)))
            if texto and e.valor(OPA, parte) != 0:
                tx, ty = (0, 0) if not parte else colocar(
                    e.valor(ALINEAR, 2, 9), con_signo(e.valor(X, 2, 0)), con_signo(e.valor(Y, 2, 0)), tw, th, w, h)
                if not parte and e.valor(0x145D) == 2:
                    tx = (w - tw) // 2
                c = e.valor(COLOR, parte) or e.valor(COLOR, defecto=0xFFFFFF)
                d.multiline_text((x + tx, y + ty), texto, self.color(c), letra, align="center" if parte else "left")
            self.lienzo.alpha_composite(capa)
        return self.lienzo

    @staticmethod
    def junto(al, dx, dy, w, h, rx, ry, rw, rh):
        izq, med, der = rx, rx + (rw - w) // 2, rx + rw - w
        arr, cen, aba = ry, ry + (rh - h) // 2, ry + rh - h
        x, y = {10: (izq, ry - h), 11: (med, ry - h), 12: (der, ry - h), 13: (izq, ry + rh), 14: (med, ry + rh),
                15: (der, ry + rh), 16: (rx - w, arr), 17: (rx - w, cen), 18: (rx - w, aba), 19: (rx + rw, arr),
                20: (rx + rw, cen), 21: (rx + rw, aba)}[al]
        return x + dx, y + dy


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("recursos", type=Path, help="carpeta customer/resources extraída")
    p.add_argument("salida", type=Path, help="carpeta donde guardar los PNG")
    p.add_argument("--idioma", type=int, default=0)
    a = p.parse_args()
    menu = Menu((a.recursos / "widget.bin").read_bytes())
    textos = leer_textos((a.recursos / "translation.bin").read_bytes())
    a.salida.mkdir(parents=True, exist_ok=True)
    for n, elementos in menu.ventanas.items():
        Dibujo(a.recursos, textos[a.idioma]).ventana(elementos).convert("RGB").save(a.salida / f"{n:02d}.png")
    print(f"{len(menu.ventanas)} pantallas en {a.salida}")


if __name__ == "__main__":
    main()
