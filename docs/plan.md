# Plan de trabajo

1. **Análisis en PC.** Localizar el ciclo de exposición y el formato de imagen. Sin riesgo para la impresora. **Hecho:** ver [análisis](analisis-v1.6.0.md).
2. **Observador.** Módulo que solo registra memoria y tiempos por capa. No cambia nada. [Escrito y simulado](observador.md); falta probarlo en la impresora.
3. **Test de resina.** Zonas con distinta exposición, etiquetadas. [Simulado en PC](test-de-resina.md).
4. **Funciones de imagen.** Pie de elefante y escala XY.
5. **Panel web integrado.**

No se pasa de fase sin que la anterior funcione en una impresora real.

## Requisitos de seguridad

Detalle en el [plan de instalación y recuperación](instalacion-y-recuperacion.md).

- El módulo se desactiva solo si el firmware no es exactamente el esperado.
- Interruptor para arrancar con el comportamiento original.
- No se modifica el arranque de la impresora.
- Los límites de luz UV y de movimiento del programa oficial se mantienen.
- Antes de la primera prueba: firmware oficial en USB y método de recuperación ensayado.
- Primeras pruebas con la vasija vacía, sin plataforma y con la luz UV tapada.

## Datos que faltan

- Fotos de la placa base por ambas caras, tapando números de serie y códigos QR.
- Disponibilidad de un adaptador serie USB de 3,3 V.

## Licencias

OrbitOS usa ahora una licencia propia no comercial, con obligaciones de atribución, código
fuente y cambio de nombre. Antes de reutilizar su código hay que decidir la licencia de este
repositorio. UVtools es AGPL-3.0.
