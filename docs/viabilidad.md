# Análisis de viabilidad

Comparación estática de dos firmwares oficiales descargados de la
[wiki de Elegoo](https://wiki.elegoo.com/en/download-center/firmware/saturn).
No se ha ejecutado ninguno.

| | Saturn 3 Ultra V1.6.0 | Saturn 4 Ultra 12K V1.5.3 |
|---|---|---|
| SHA-256 de `chitu` | `fd34c8c5…1cf7b` | `3739edbc…a9c02` |
| Núcleo de los módulos | Linux 4.9.84 | No comprobado; OrbitOS documenta 4.9.84 |
| Biblioteca C | glibc 2.28 | glibc 2.28 |
| Tamaño de `chitu` | 1 214 132 bytes | 2 859 596 bytes |
| Memoria para Linux (`LX_MEM`) | 63 MB | 127 MB |
| Libre en `customer` | ~4,5 MiB | ~3,7 MiB |
| Eje basculante configurado | No | Sí |
| Protocolo de red | SDCP V1.0.0 (MQTT) | SDCP V3 |

## ¿Sirve el método de OrbitOS?

OrbitOS conserva el programa oficial y carga junto a él una biblioteca que intercepta
llamadas al sistema.

**A favor.** El `chitu` de la Saturn 3 Ultra está enlazado dinámicamente e importa las
funciones relevantes (`open64`, `read`, `write`, `ioctl`, `mmap64`, `fork`, `tcsetattr`).
Es un ejecutable de dirección fija, igual que el de la 4 Ultra.

**En contra.** Las direcciones internas son distintas y hay que localizarlas de nuevo.
La memoria disponible es la mitad.

**Conclusión:** el método es plausible, pero no está demostrado en una impresora.

## Funciones

| Función | Viabilidad | Necesita |
|---|---|---|
| Panel web integrado | Probable | Caber en memoria |
| Test de resina multiexposición | **Realista** ([análisis](analisis-v1.6.0.md)) | Probar el cambio de imagen a mitad de capa |
| Compensación de pie de elefante | Posible | Formato de imagen ya conocido; falta medir el coste de cálculo |
| Escala XY | Posible | Igual que la anterior |
| Perfiles de resina, ajuste de exposición en curso | Posible | Localizar las estructuras internas |
| Esperas dinámicas y telemetría de fuerza | Improbable | Un sensor que la V1.6.0 parece no usar |
| Basculación | No | Un motor que no aparece en la configuración |

El programa ya calcula por capa la exposición, la elevación, la bajada y las esperas.
Es el punto de partida para el test de resina.

## Sin confirmar

- Si la V1.6.0 acepta una imagen modificada en una impresora real. Hay un
  [precedente con la V1.5.0](https://github.com/weashadow/UltraFirmwareToolkit/releases).
- Si la placa monta el sensor CS1237. El firmware incluye su código, pero no se ha encontrado nada que lo llame.
- Cuánta memoria queda libre durante una impresión.
- Si existen varias revisiones de placa de la Saturn 3 Ultra.
