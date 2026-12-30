/* SPDX-License-Identifier: AGPL-3.0-or-later
 * Test de resina: ajustes, exposición de una capa por zonas y perfiles.
 * Solo contiene la lógica. No toca la pantalla, la luz ni los motores: quien lo use
 * aporta esas funciones en `struct tr_placa`. De momento solo existe un simulador. */
#ifndef TEST_RESINA_H
#define TEST_RESINA_H
#include <stddef.h>
#include <stdint.h>

#define TR_ZONAS 8
#define TR_PERFILES 16
#define TR_NOMBRE 32            /* bytes, con el cero final */
#define TR_MEDIAS_LINEAS 10240  /* 5120 líneas de 11520 píxeles */
#define TR_EXTRA (TR_MEDIAS_LINEAS * 4u)

enum tr_campo { TR_INICIAL, TR_SALTO, TR_NZONAS, TR_LUZ };

struct tr_ajustes { int inicial_ms, salto_ms, zonas, luz_pct; };

enum tr_error {
    TR_OK = 0,
    TR_AJUSTES = -1,       /* valores fuera de límites */
    TR_IMAGEN = -2,        /* la capa no tiene el formato esperado o no cabe */
    TR_ENVIO = -3,         /* la pantalla no aceptó la imagen */
    TR_FALLO_LUZ = -4,     /* la luz no se encendió */
    TR_PARADO = -5,        /* el usuario pulsó Detener */
    TR_LUZ_ENCENDIDA = -6  /* grave: no se pudo confirmar el apagado */
};

struct tr_placa {
    void *ctx;
    int (*imagen)(void *ctx, const uint8_t *datos, size_t n);  /* 0 = correcto */
    int (*luz)(void *ctx, int pct);                            /* 0 % = apagar */
    uint64_t (*ahora_us)(void *ctx);
    void (*esperar_us)(void *ctx, uint64_t us);
    int (*parar)(void *ctx);                                   /* distinto de 0 = detener */
    int mostrada;                                              /* la capa completa ya está en la pantalla */
};

struct tr_informe {
    int pasos;                     /* encendidos completados */
    uint32_t luz_us;               /* luz total medida */
    unsigned con_dibujo;           /* zonas con algo que curar */
    uint32_t dosis_us[TR_ZONAS];   /* luz recibida por cada zona */
};

struct tr_perfil { char nombre[TR_NOMBRE]; int exposicion_ms, luz_pct; };

struct tr_ajustes tr_iniciales(void);
int tr_validar(const struct tr_ajustes *a);
int tr_pulsar(struct tr_ajustes *a, enum tr_campo c, int sentido);  /* 1 = ha cambiado */
int tr_tiempo_ms(const struct tr_ajustes *a, int zona);

/* Expone una capa. `datos` es la imagen tal como la envía el firmware; `trabajo` necesita
 * n + TR_EXTRA bytes e `indice` TR_MEDIAS_LINEAS + 1 elementos. La luz queda apagada al volver. */
int tr_capa(const struct tr_ajustes *a, const struct tr_placa *p, uint8_t *datos, size_t n,
            uint8_t *trabajo, size_t cabe, uint32_t *indice, struct tr_informe *inf);

int tr_perfiles_leer(const char *ruta, struct tr_perfil *v);                /* número, o -1 */
int tr_perfiles_guardar(const char *ruta, const struct tr_perfil *v, int n); /* 0 = correcto */
int tr_perfil_poner(struct tr_perfil *v, int *n, const char *nombre, int ms, int pct);
#endif
