# Cómo imprime una capa el firmware V1.6.0

Análisis estático de `chitu` (SHA-256 `fd34c8c5…1cf7b`). No se ha ejecutado en una impresora.
Las direcciones solo valen para ese archivo exacto.

**Confianza:** *Alta* = leído en el código y contrastado con otra evidencia.
*Media* = leído en el código. *Baja* = deducción.

## Ciclo de una capa

1. **Leer y enviar la imagen** (hilo en `0x4e854`). Prepara la pantalla y transmite la capa.
2. **Mover Z** (`0x4fc28`). Calcula posiciones, velocidades, exposición y esperas de la capa,
   y ordena elevar y bajar.
3. **Esperar** el reposo tras la bajada.
4. **Exponer** (`0x4f980`). Muestra la imagen, enciende la luz UV con la potencia de la capa,
   compara el tiempo transcurrido con el de exposición y apaga la luz.

El tiempo de exposición es un único valor por capa. No hay exposición por zonas de fábrica. *(Media)*

## Recorrido de la imagen

```
archivo .goo -> tramos (gris, longitud) -> [filtro opcional] -> codificador -> SPI -> pantalla
                                                                 0x4a690     0x4c078
```

El programa nunca reconstruye la imagen completa: trabaja con tramos. Eso conviene con solo
63 MB de memoria, y permite modificar la imagen al vuelo. *(Media)*

## Formato enviado a la pantalla *(Alta)*

- 11520 × 5120 píxeles, por filas.
- Byte `0x80 | nivel`: un píxel con ese nivel, de 0 a 124.
- Byte `0x01`–`0x7D`: repite el nivel anterior ese número de píxeles.
- Primer byte: `0x80` es un píxel negro y `0x00` uno blanco.
- Cada 5760 píxeles (media línea) se vuelve a indicar el nivel.
- Nivel = `(gris >> 1) × 124 / 127`, es decir, **125 niveles de gris**.
- SPI configurado a 30 MHz.

Comprobado con [`tools/imagen_lcd.py`](../tools/imagen_lcd.py): descodificar y volver a codificar
las tres imágenes de prueba de este firmware, y las tres de la Saturn 4 Ultra 12K V1.5.3, da
archivos idénticos byte a byte. Esas imágenes son solo blanco y negro; los niveles intermedios
se han leído en el código, no comprobado con un archivo oficial.

## Sensor de fuerza

En la Saturn 3 Ultra las funciones del sensor CS1237 están en el programa, pero **no se ha
encontrado nada que las llame**. Con el mismo método, en la Saturn 4 Ultra 12K aparecen decenas de
llamadas. La V1.6.0 parece no usar el sensor. *(Media)*

Esto apunta a que la placa no lo lleva, pero solo se confirma mirándola.

## Qué significa para el test de resina

| Método | Idea | A favor | Dudas |
|---|---|---|---|
| **Exposición por pasos** | Exponer la capa y, sin mover Z, reenviar la imagen quitando las zonas terminadas | Tiempos reales por zona | Si la pantalla admite otra imagen a mitad de capa |
| **Grises por zona** | Oscurecer cada zona al codificar | Una sola exposición por capa | La luz no es proporcional al gris: hay que calibrarla |

Se prefiere la exposición por pasos. Una imagen como las de prueba ocupa unos 580 KB: 0,16 s de
transmisión como mínimo, sin contar la lectura. La luz debe estar apagada durante el cambio.

**Conclusión:** el test de resina por zonas es realista. También lo son el pie de elefante y la
escala XY, porque actúan sobre los mismos tramos, aunque exigen más cálculo.

## Pendiente

- Comprobar en una impresora la segunda imagen dentro de la misma capa.
- Medir la memoria libre y el tiempo de lectura durante una impresión.
- Identificar el filtro opcional (`0x4af80` y `0x4d7e8`).
- Decidir desde dónde se lanza el test: archivo especial, panel web o pantalla.
