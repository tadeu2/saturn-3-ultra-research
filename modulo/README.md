# Módulo del test de resina

> Solo se ha probado en un PC. No hay firmware instalable y no se ha usado en una impresora.

| Archivo | Contenido |
|---|---|
| `test_resina.c` / `.h` | Ajustes, exposición de una capa por zonas y perfiles de resina |
| `enganche.c` | Conexión con el programa de la impresora, para la V1.6.0 |
| `simulador.c` | Impresora simulada: reloj, pantalla, luz y errores provocados |

```sh
make -C modulo
mkdir -p salida
modulo/salida/simulador IMAGEN salida zonas- luz- perfil=3:Mi_resina
```

`IMAGEN` es una capa en el formato de la pantalla, sin cabecera. Las pruebas generan las suyas.

## Reglas

- Hay 4, 6 u 8 zonas, siempre en dos filas. Los botones no dejan salir de los límites: de 0,5 a 20 s y luz del 30 al 100 %.
- La luz está apagada mientras cambia la imagen.
- Ante cualquier error, o al pulsar Detener, se apaga la luz y termina la capa. Si no se confirma el apagado, se avisa
  con un error propio.
- Si la capa no tiene el formato esperado, no se enciende nada.
- El tiempo de cada paso descuenta la luz ya recibida. Un retraso constante de 10 ms al apagar deja 10 ms de más en cada
  zona, no 80 ms en la última. Solo corrige lo que el programa puede medir.
- Los perfiles se guardan en un archivo nuevo que sustituye al anterior al final. Un archivo dañado no se sobrescribe.

## Cómo se conecta con la impresora

`enganche.c` se cargaría junto a `chitu`, igual que el [observador](../docs/observador.md), sin modificar el programa.

1. Copia en memoria cada imagen que el programa manda a la pantalla durante un test.
2. Cuando el programa va a encender la luz, hace en su lugar la exposición por zonas y vuelve con la luz apagada.
3. El programa espera a oscuras el tiempo que diga el archivo y pasa a la capa siguiente. Conviene un tiempo corto.

Esto funciona porque la V1.6.0 enciende la luz y **después** empieza a contar. Se ha comprobado emulando esa función
real (`tests/test_orden_real.py`).

El test se pide con un archivo, `/tmp/test_resina.conf`. Las capas base las expone el programa como siempre.

- Sin test pedido no cambia ninguna llamada. Con otro programa, o si existe `/customer/test_off`, no se activa.
- Nunca usa más potencia que la que pide el programa.
- Si algo falla, no enciende la luz hasta la impresión siguiente. El programa sigue moviendo Z a oscuras: hay que pararlo.
- Si otro hilo toca la pantalla durante la exposición, para.

### Dudas que solo resuelve la impresora

- Si el programa tolera que esa llamada tarde varios segundos. No se ha encontrado un vigilante en sus textos.
- Si el botón de parar de la pantalla responde durante la exposición o solo al acabar la capa.
- Cuánta memoria queda libre: el test reserva hasta unos 8 MB, según el detalle de la capa.

## Falta

- Botones del menú.
- Generar en la impresora las capas de la pieza de prueba, o cargarlas de un archivo.
- Aplicar un perfil guardado a una impresión normal.

El recorte de zonas usa `sgmxmask.h` de OrbitOS; véase [su origen](../terceros/orbitos/ORIGEN.md).
