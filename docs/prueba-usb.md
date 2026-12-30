# Prueba del USB sin grabar nada

Comprueba que el arranque de la impresora lee bien un pendrive, que es la vía para instalar y para
recuperar. **No contiene firmware ni ninguna orden de grabación.** Probada solo con el cargador emulado.

## Preparar

```
python3 tools/imagen_prueba_usb.py ChituUpgrade.bin
```

SHA-256: `37ee9fe08af49012c7ca64c35ca93979d8cd3dcdd7b7644f8b905391c491035c`

Usa un pendrive **vacío**, en FAT32, y copia solo ese archivo, sin cambiarle el nombre. Expúlsalo bien.
El programa de Elegoo contempla formatear pendrives dañados, así que no uses uno con datos importantes.

## Hacer la prueba

1. Sin ninguna impresión a medias, apaga la impresora y conecta el pendrive.
2. Enciéndela y mira la pantalla. Grábala en vídeo si puedes.
3. Espera a que arranque como siempre. No toques el archivo en el menú.
4. Retira el pendrive, apaga y enciende otra vez.

| Qué se ve | Qué significa |
|---|---|
| Pantalla blanca con `USB_OK` y después arranque normal | El USB se lee y se verifica bien |
| Barra de progreso, sin `USB_OK`, y arranque normal | Encontró el archivo, pero la lectura falló. Probar otro pendrive |
| Arranque normal, sin nada especial | No miró el USB o no reconoció el pendrive |
| Se queda parada más de 5 minutos | Apagar, retirar el pendrive y encender. No había nada grabándose |

El texto puede salir girado o con la barra por encima.

Si no aparece `USB_OK`, no se continúa con ninguna grabación.

## Qué no demuestra

Que la grabación funcione. Solo prueba la lectura, la verificación y la parada ante un error.
