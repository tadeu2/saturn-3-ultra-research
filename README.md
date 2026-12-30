# saturn-3-ultra-research

Investigación no oficial para añadir funciones al firmware de la **Elegoo Saturn 3 Ultra**,
con un enfoque inspirado en [OrbitOS](https://github.com/Patrykvel/Elegoo-Saturn4Ultra-Mars5Ultra-CFW)
(Saturn 4 Ultra / Mars 5 Ultra).

> **Estado: análisis.** Aquí no hay ningún firmware instalable y nada se ha probado en una impresora.
> No instales OrbitOS en una Saturn 3 Ultra: está hecho para otros modelos.

- [Análisis de viabilidad](docs/viabilidad.md)
- [Cómo imprime una capa la V1.6.0](docs/analisis-v1.6.0.md)
- [Simulación del test de resina](docs/test-de-resina.md)
- [Módulo del test de resina y su conexión con la impresora, probado solo en PC](modulo/README.md)
- [Módulo observador](docs/observador.md)
- [Prueba del USB sin grabar](docs/prueba-usb.md)
- [El menú de la impresora y la maqueta del test](docs/menu.md)
- [Plan de instalación y recuperación](docs/instalacion-y-recuperacion.md)
- [Plan de trabajo](docs/plan.md)

## Pruebas

```
python3 -m unittest discover -s tests
```

## Normas del repositorio

- No se suben firmwares de Elegoo ni archivos extraídos de ellos.
- No se publican IP, identificadores ni números de serie de impresoras.
- No se copia código de otros proyectos sin cumplir su licencia.

## Licencia

[AGPL-3.0](LICENSE). Incluye un archivo de OrbitOS, de Patrykvel y colaboradores, con licencia
[GPL-3.0-or-later](terceros/orbitos/ORIGEN.md). El firmware de Elegoo no forma parte de este repositorio.

Proyecto sin relación con Elegoo, ChiTu Systems ni OrbitOS.
