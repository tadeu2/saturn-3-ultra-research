# Módulo observador

Biblioteca que se cargaría junto a `chitu` para **medir sin cambiar nada**. Es el paso previo
al [test de resina](test-de-resina.md).

> Solo está el código fuente. No hay firmware instalable y no se ha probado en una impresora.

## Qué mide

| Dato | Para qué |
|---|---|
| Inicio, tamaño y fin del envío de cada imagen | Saber cuánto costaría cambiarla a mitad de capa |
| Encendido y apagado de la luz UV | Conocer la precisión real de la exposición |
| Memoria libre y memoria usada por `chitu` | Saber cuánto espacio queda para nuevas funciones |

Mide cuándo se da la orden a la luz, no cuándo responde físicamente.

## Cómo evita molestar

- Solo intercepta `write`, `open64` y `close`. Pasa cada llamada tal cual y devuelve el mismo resultado.
- Se activa únicamente con el `chitu` de la V1.6.0, comprobado por tamaño y SHA-256.
- No actúa si existe `/customer/observador_off`.
- Los hilos de impresión solo dejan un apunte en memoria. Otro hilo de baja prioridad lo guarda.
- Si no da abasto, pierde apuntes en vez de frenar la impresora, y lo deja anotado.
- El registro va a `/tmp`, que está en memoria: máximo 512 KiB, se pierde al apagar.

## Pruebas

```
python3 -m unittest discover -s tests          # PC, y ARM si hay compilador y qemu-arm
SATURN_SYSROOT=/ruta/al/rootfs python3 -m unittest tests.test_observador.Arm
make -C observador                             # compila la biblioteca ARM
```

Un programa que imita a `chitu` envía imágenes y enciende la luz. Se comprueba que:

- los datos enviados son idénticos con y sin el módulo, y los errores se conservan;
- mide todas las capas;
- se desactiva con otro programa o con el interruptor;
- respeta el tope del registro y no bloquea con la cola llena.

Con la glibc 2.28 extraída del firmware V1.6.0 pasan las mismas pruebas. También se ha comprobado,
sin ejecutarlo, que todas las funciones que necesita existen en las 51 bibliotecas que carga el
`chitu` real, y que el enlazador de la impresora une ambos sin errores (`ld.so --list`).

## Sin comprobar

- Funcionamiento con el `chitu` auténtico y con el hardware.
- Cuánto tiempo añade a cada llamada en la impresora.

## Leer el registro

Se carga con el [arranque de un solo intento](instalacion-y-recuperacion.md#un-solo-intento), que también lanza
[`copiar_registro.sh`](../arranque/copiar_registro.sh) para copiarlo a un pendrive.

`python3 tools/leer_registro.py observador.csv`

Cada línea es `us,tipo,a,b`: `I` empieza la imagen, `P` primer bloque, `M` se muestra (bytes, bloques),
`U` luz (potencia, µs de la llamada), `R` memoria (libre, usada, en kB), `X` apuntes perdidos, `E` error.
