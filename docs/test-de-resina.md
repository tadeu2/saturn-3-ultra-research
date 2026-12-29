# Test de resina por zonas: simulación

Hasta 8 piezas iguales en una impresión, cada una con su propio tiempo de exposición.

> Es una simulación en PC. No genera archivos imprimibles ni se ha probado en una impresora.

![Mapa de exposición: más claro es más tiempo](mapa-exposicion.png)

```
python3 tools/test_resina.py --tiempos 1.6 1.8 2.0 2.2 2.4 2.6 2.8 3.0 --mapa mapa.png
```

## Cómo funciona

1. Todas las zonas reciben luz durante el tiempo más corto.
2. Se apaga la luz y se envía la misma capa **sin las zonas terminadas**.
3. Se enciende la luz durante la diferencia hasta el siguiente tiempo.
4. Se repite hasta el tiempo más largo. Z no se mueve en todo el proceso.

La luz total es la de la zona más larga, no la suma de todas.

## Qué se comprueba

La herramienta codifica cada imagen con el [formato de la pantalla](analisis-v1.6.0.md), la
descodifica y suma la exposición de los 58 982 400 píxeles. Si uno solo no recibe el tiempo
previsto, falla. Las pruebas incluyen errores provocados para confirmar que los detecta.

## Resultado con 8 zonas, de 1,6 a 3,0 s

| | Resultado |
|---|---|
| Exposición de cada píxel | La prevista |
| Luz por capa | 3,00 s |
| Tiempo añadido por capa | Al menos 1,0 s, solo de transmisión |
| Desviación si cada encendido falla 10 ms | Hasta 2,7 % |

El error se acumula con cada encendido, así que las zonas largas son las más afectadas. Los
10 ms son una suposición: hay que medir el valor real.

## Límites

- De 1 a 8 zonas, de 0,5 a 20 s, con saltos de al menos 0,05 s. Son límites de la herramienta.
- Tamaño de píxel supuesto: 19 × 24 µm.
- Solo varía la exposición normal. Las capas base compartirían un tiempo, para que todas las
  piezas se agarren igual.
- Varias exposiciones cortas pueden no curar igual que una larga. Debe contrastarse imprimiendo
  la pieza ganadora con una exposición única.

## Falta comprobar en la impresora

- Que la pantalla acepte otra imagen a mitad de capa y cuánto tarda en estabilizarse.
- La precisión real del encendido y el apagado de la luz.
- La orientación: el texto podría salir en espejo.
