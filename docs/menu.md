# El menú de la impresora

Análisis de los archivos de menú del firmware V1.6.0 de la Saturn 3 Ultra. Todo se ha leído y dibujado en un PC; **no se
ha probado ningún menú modificado en una impresora**. Aquí no se publican archivos, iconos ni capturas de Elegoo.

## Qué se puede cambiar

| Parte | Dónde está | Cambio |
|---|---|---|
| Posición, tamaño, color e icono de cada elemento | `widget.bin` | Editando datos |
| Textos en 13 idiomas | `translation.bin` | Editando datos |
| Iconos y fondos | `image/N.png` | Editando archivos |
| Lo que hace cada botón | programa `chitu` | Requiere código propio |

Una pantalla nueva añadida solo a los datos no se abriría: ningún botón la llama. Hace falta un módulo cargado junto al
programa, igual que el observador, que cree la entrada, atienda sus botones y haga el test.

## widget.bin

Cabecera de 16 bytes: `u32` 0x12FD1001, 6 bytes a cero, `u16` ventanas (39), `u16` elementos (804) y `u16` máximo por
ventana (92). Sigue una tabla con 8 bytes por ventana: `u32` posición, `u16` cero, `u8` elementos, `u8` número.

Cada elemento ocupa 20 bytes, más sus marcas y propiedades:

| Campo | Tipo |
|---|---|
| id, tipo (0 caja, 1 botón, 2 imagen, 3 texto, 7 campo) | 2 × `u16` |
| x, y, ancho, alto | 4 × `i16` |
| dato (0 en todos los elementos) | `u32` |
| número de marcas, número de propiedades | 2 × `u16` |
| marcas: marca, activar | 2 × `u32` cada una |
| propiedades: clave, valor, estado | 3 × `u32` cada una |

En la clave, los 16 bits bajos son la propiedad, el bit 16 indica que es propia del menú y los bits 17 a 19 la parte del
elemento (0 cuerpo, 1 icono, 2 texto). Propias: 1 imagen, 2 texto, 3 fuente (tamaño y, en el byte alto, variante),
4 elemento padre y 5 a 16 colocación junto a otro elemento. El resto son estilos de LVGL 8. Estado 0x20 es «pulsado».

El programa reserva la memoria según la cabecera, así que el formato admite más ventanas y elementos.

## translation.bin

Cabecera de 14 bytes (`u32` 0x12FD1000, 6 bytes, `u8` longitud del prefijo, `u8` idiomas, `u16` textos), el prefijo, una
posición por idioma y, en cada idioma, 372 entradas de 8 bytes: `u32` posición, `u16` longitud y 2 bytes sin identificar.
El texto número *n* es la entrada *n* − 1.

## Herramientas

Con la carpeta `customer/resources` extraída del firmware oficial, Python y Pillow:

```sh
python3 tools/menu.py RECURSOS salida --idioma 4      # dibuja todas las ventanas
python3 tools/maqueta_menu.py RECURSOS salida         # dibuja la maqueta del test
```

`menu.py` vuelve a escribir los archivos reales idénticos byte a byte. El dibujo es aproximado: varias páginas comparten
ventana y aparecen superpuestas, y algunos textos los pone el programa.

## Maqueta del test de resina

1. **Herramientas**: los seis botones pasan a ocupar 80 píxeles de alto y queda sitio para «Test de resina».
2. **Ajustes**: tiempo inicial, aumento por zona, número de zonas y potencia de luz, con una vista de la placa.
3. **En marcha**: capa actual, zonas que siguen expuestas y botón de detener.
4. **Resultado**: se toca la mejor zona y se guarda como perfil de esa resina.

Falta para que funcione: confirmar con el observador cómo se ordenan imagen, luz y eje Z; conectar el [módulo](../modulo/README.md) con el programa; añadir los
textos y probarlo por fases, primero sin resina.
