# Plan de instalación y recuperación

Para probar el [observador](observador.md) en una Saturn 3 Ultra con firmware V1.6.0.

> **Es un plan, no una guía para instalar.** Todavía no existe ningún archivo instalable y ningún
> paso se ha ensayado. Ningún método garantiza recuperar una impresora dañada.

## Qué se sabe del arranque

Leído en el firmware oficial V1.6.0:

- El cargador de arranque (U-Boot) sabe instalar `ChituUpgrade.bin` desde un USB.
- **No comprueba si el archivo oficial se leyó bien.** El guion usa la orden `crccheck`, pero en esta
  impresora solo muestra `skip CRC` y responde que todo va bien. Un USB defectuoso puede grabar datos corruptos.
- **Mira el USB en cada encendido** y, si encuentra `ChituUpgrade.bin`, lo instala sin preguntar. Solo se
  salta el arranque inmediatamente posterior a una actualización completada.
- Si una orden del guion falla, se detiene ahí y lo vuelve a intentar en el siguiente encendido.
- El archivo oficial reescribe **todo**, incluido el propio cargador, que es la parte más delicada.
  También borra los ajustes de la impresora.
- El programa de impresión está en una partición aparte, `customer`, y se inicia desde `app0.sh`.

Está leído en el código del cargador, no observado en una impresora. La consecuencia es buena: mientras
el cargador siga intacto, un fallo en `customer` debería poder repararse por USB.

## Qué se modificaría

| Parte | ¿Se toca? |
|---|---|
| Cargador de arranque, núcleo y sistema | No |
| Ajustes de la impresora (`appconfigs`, `parameter`) | No |
| `chitu` | No |
| `customer` | Sí: se añade la biblioteca y se cambia `app0.sh` |

La partición `customer` se graba entera, aunque solo cambien esos dos archivos.

### Un solo intento

[`app0.sh`](../arranque/app0.sh) usa una marca de un solo uso:

1. Si no hay marca, arranca `chitu` como siempre.
2. Si la hay, la **borra primero**, confirma que se ha borrado y arranca con el observador.
3. Si algo falla, basta con apagar y encender: ya no hay marca y arranca sin el módulo.

Esto protege de un fallo del módulo, no de una grabación defectuosa. Si la marca no se puede borrar, o
falta el módulo, arranca como siempre. Probado con el intérprete de órdenes real del firmware, pero no
en la impresora: falta confirmar allí que `customer` admite escritura y que el borrado resiste un apagado.

## Imagen de vuelta atrás

`tools/imagen_vuelta_atras.py` la prepara a partir del archivo oficial. Solo contiene la partición
`customer` original y no se publica, porque es firmware de Elegoo.

```
python3 tools/imagen_vuelta_atras.py oficial/ChituUpgrade.bin vuelta/ChituUpgrade.bin
python3 tools/imagen_vuelta_atras.py oficial/ChituUpgrade.bin E:/ChituUpgrade.bin --comprobar
```

La segunda orden revisa la copia del USB. SHA-256 esperado:
`28b529f84a60844e6ed8da32d2d30d1d6bf174cd44cef5210058477277d3351a`

A diferencia del oficial, comprueba todo **antes de grabar nada** y repite la comprobación antes de
cada escritura, con las órdenes `crc32` y `cmp` del propio cargador.

### Cómo se ha probado

`tools/emular_arranque.py` ejecuta en el PC el cargador auténtico, extraído del archivo oficial. El USB
y la memoria son simulados.

| Caso | Resultado |
|---|---|
| Imagen correcta | Graba solo `customer`, con el contenido original |
| Cualquiera de las dos partes dañada | Se detiene sin grabar |
| Archivo cortado | Se detiene sin grabar |
| Lectura que falla solo la segunda vez | Se detiene sin grabar |
| Archivo **oficial** dañado | Lo graba igualmente |

No cubre la escritura real en la memoria, un corte de luz ni un USB que falle entre las dos partes.
En esos casos `customer` quedaría incompleta y habría que repetir la grabación.

```
pip install unicorn
SATURN_FIRMWARE=oficial/ChituUpgrade.bin python3 -m unittest tests.test_vuelta_atras
```

## Antes de empezar

No se continúa si falta algo:

- [ ] La pantalla indica V1.6.0.
- [ ] [Prueba del USB](prueba-usb.md) superada, con `USB_OK` en pantalla.
- [ ] USB FAT32 con tabla de particiones MBR, probado y sin otros archivos.
- [ ] Archivo oficial verificado **en el propio USB**, tras expulsarlo y volver a conectarlo.
- [ ] Imagen de vuelta atrás preparada: solo la partición `customer` original.
- [ ] Impresora vacía: sin resina, sin vasija y sin plataforma.
- [ ] Corriente estable, sin riesgo de cortes durante la grabación.

### Huellas del firmware oficial V1.6.0

| Archivo | SHA-256 |
|---|---|
| ZIP descargado | `143cbdd9a63b9438416c033de28aaee79f1e20a6565f8bed83bb351cb314c0d8` |
| `ChituUpgrade.bin` | `34aede921fd032706e69f490d4de3d120da0885a99fed48664499232540b84c2` |

Calculadas sobre la descarga de la web de Elegoo del 29-12-2026. Elegoo no publica huellas con las
que contrastarlas. Para comprobarlas:

```
Windows:  Get-FileHash E:\ChituUpgrade.bin
Linux:    sha256sum /ruta/ChituUpgrade.bin
macOS:    shasum -a 256 /Volumes/USB/ChituUpgrade.bin
```

**No dejes `ChituUpgrade.bin` en un USB conectado a la impresora.** Se instalaría al encenderla. Tras una
grabación, retira el USB cuando la impresora haya arrancado.

## Sin abrir la impresora

Todo puede hacerse por el USB. El puerto serie solo añade diagnóstico: sin él, si la impresora no
arrancara y tampoco leyera el USB, habría que abrirla o cambiar la placa.

Si se abre, antes de conectar un adaptador hay que localizar GND, TX y RX y medir que sean 3,3 V.

## Orden de las pruebas

Cada paso debe salir bien antes del siguiente.

1. **[Prueba del USB](prueba-usb.md).** No graba nada.
2. **Ensayar la vuelta atrás.** Grabar la partición `customer` original sobre sí misma. Prueba el
   método sin introducir código nuevo.
3. **Observador sin imprimir.** Un arranque, comprobar pantalla y menús, y apagar.
4. **Segundo arranque.** Confirmar que vuelve a iniciar sin el módulo.
5. **Impresión en vacío,** con la luz UV tapada, sin resina y revisando antes que Z no pueda chocar.
6. **Recoger el registro.** Con la impresora encendida, conectar un pendrive con una carpeta vacía llamada
   `observador`, esperar un minuto y comprobar en el PC que contiene `LISTO.txt`.

El paso 2 ya graba en la impresora: es el primero con riesgo real.

## Si algo falla

| Síntoma | Qué hacer |
|---|---|
| Arranca, pero algo va mal | Apagar y encender: arranca sin el módulo |
| Se queda en el logotipo | Imagen de vuelta atrás por USB |
| Pantalla negra, hay mensajes por el puerto serie | El cargador vive: guardar los mensajes y probar la vuelta atrás |
| Lo anterior no funciona | Firmware oficial completo, verificado. Último recurso: reescribe el cargador y borra los ajustes |
| Ni pantalla ni mensajes | Revisar conexiones. Puede haberse dañado el cargador: haría falta un programador externo o cambiar la placa |

No desconectar durante una grabación. No repetir intentos a ciegas: guardar antes los mensajes.

## Cuándo parar

- El voltaje del puerto serie no es de 3,3 V.
- Los mensajes o la placa no coinciden con lo esperado.
- Falla el paso 2.
- Ruido raro del eje Z, olor, calor excesivo o luz UV encendida cuando no toca.

## Por resolver

- Confirmar con los mensajes de arranque que la impresora se comporta como el cargador emulado.
- Confirmar la placa abriendo la impresora. Las tiendas venden dos distintas:
  - [3DS005 V1.0.4](https://www.123-3d.co.uk/products/elegoo-saturn-3-ultra-mainboard), como «Saturn 3 Ultra».
    Es la que encaja: tiene Wi-Fi y conector de alimentación automática, como espera el firmware.
  - [3DS007 V1.0.0](https://www.makerlab-electronics.com/products/elegoo-saturn-3-3-ultra-mainboard-20-111-0055),
    como «Saturn 3 / 3 Ultra». No encaja: parece llevar un microcontrolador y no se ve Wi-Fi.
    Probablemente sea la de la Saturn 3 normal.
- Localizar el puerto serie en la 3DS005: las fotos no permiten leer las etiquetas de sus pines.
- Saber si hay varias revisiones de placa con la V1.6.0.
