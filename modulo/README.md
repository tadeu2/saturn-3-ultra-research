# Módulo del test de resina

> Solo funciona en un simulador. No se puede instalar ni se ha probado en una impresora.

| Archivo | Contenido |
|---|---|
| `test_resina.c` / `.h` | Ajustes, exposición de una capa por zonas y perfiles de resina |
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

## Falta

- Conectarlo con el programa de la impresora: pantalla, luz, orden de las capas y botones del menú.
- Generar en la impresora las capas de la pieza de prueba, o cargarlas de un archivo.
- Aplicar un perfil guardado a una impresión normal.

El recorte de zonas usa `sgmxmask.h` de OrbitOS; véase [su origen](../terceros/orbitos/ORIGEN.md).
