/* SPDX-License-Identifier: AGPL-3.0-or-later
 * Usa sgmxmask.h de OrbitOS (GPL-3.0-or-later); véase terceros/orbitos/ORIGEN.md. */
#include "test_resina.h"

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define SG_LCD_W 11520u
#define SG_LCD_H 5120u
#define SG_RLE_MAXRUN 125u   /* el tramo más largo que usa la V1.6.0 */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#include "../terceros/orbitos/sgmxmask.h"
#pragma GCC diagnostic pop

_Static_assert(MXM_HALFROWS == TR_MEDIAS_LINEAS, "medidas de pantalla distintas");

#define TIEMPO_MAX_MS 20000
#define SONDEO_US 20000u     /* cada cuánto se mira si hay que parar */

/* --- ajustes ---------------------------------------------------------------- */

static const struct { int min, max, paso; } LIMITES[] = {
    [TR_INICIAL] = {500, 10000, 100},
    [TR_SALTO] = {50, 2000, 50},
    [TR_NZONAS] = {4, TR_ZONAS, 2},
    [TR_LUZ] = {30, 100, 5},
};

struct tr_ajustes tr_iniciales(void)
{
    return (struct tr_ajustes){1600, 200, 8, 100};
}

int tr_tiempo_ms(const struct tr_ajustes *a, int zona)
{
    return a->inicial_ms + a->salto_ms * zona;
}

static int en_rango(enum tr_campo c, int v)
{
    return v >= LIMITES[c].min && v <= LIMITES[c].max && (v - LIMITES[c].min) % LIMITES[c].paso == 0;
}

int tr_validar(const struct tr_ajustes *a)
{
    return en_rango(TR_INICIAL, a->inicial_ms) && en_rango(TR_SALTO, a->salto_ms) && en_rango(TR_NZONAS, a->zonas)
           && en_rango(TR_LUZ, a->luz_pct) && tr_tiempo_ms(a, a->zonas - 1) <= TIEMPO_MAX_MS;
}

int tr_pulsar(struct tr_ajustes *a, enum tr_campo c, int sentido)
{
    struct tr_ajustes b = *a;
    int *v[] = {&b.inicial_ms, &b.salto_ms, &b.zonas, &b.luz_pct};
    if (c > TR_LUZ || !sentido)
        return 0;
    *v[c] += sentido > 0 ? LIMITES[c].paso : -LIMITES[c].paso;
    if (!tr_validar(&b))
        return 0;
    *a = b;
    return 1;
}

/* --- exposición ------------------------------------------------------------- */

static int apagar(const struct tr_placa *p)
{
    for (int i = 0; i < 3; i++)
        if (p->luz(p->ctx, 0) == 0)
            return 0;
    return -1;
}

/* Enciende durante `us` y suma a `medido` el tiempo real. */
static int iluminar(const struct tr_placa *p, int pct, uint64_t us, uint64_t *medido)
{
    int r = TR_OK;
    uint64_t t0 = p->ahora_us(p->ctx), t = t0;
    if (p->luz(p->ctx, pct) != 0)
        r = TR_FALLO_LUZ;
    while (r == TR_OK && (t = p->ahora_us(p->ctx)) - t0 < us) {
        uint64_t falta = us - (t - t0);
        if (p->parar(p->ctx))
            r = TR_PARADO;
        else
            p->esperar_us(p->ctx, falta < SONDEO_US ? falta : SONDEO_US);
    }
    if (apagar(p) != 0)
        r = TR_LUZ_ENCENDIDA;
    *medido += p->ahora_us(p->ctx) - t0;
    return r;
}

static size_t recortar(int zonas, const uint8_t *s, size_t n, const uint32_t *ind, unsigned activas, uint8_t *out)
{
    return zonas == 8 ? mxm_build8(s, n, ind, activas, out)
         : zonas == 6 ? mxm_build6(s, n, ind, activas, out)
                      : mxm_build(s, n, ind, activas, out);
}

int tr_capa(const struct tr_ajustes *a, const struct tr_placa *p, uint8_t *datos, size_t n,
            uint8_t *trabajo, size_t cabe, uint32_t *indice, struct tr_informe *inf)
{
    double t[TR_ZONAS] = {0}, dura[TR_ZONAS];
    unsigned activas[TR_ZONAS];
    uint64_t medido = 0;
    double objetivo = 0;
    int r = TR_OK;

    memset(inf, 0, sizeof *inf);
    if (!tr_validar(a))
        return TR_AJUSTES;
    if (!n || cabe < n + TR_EXTRA || (datos[0] != 0x00 && datos[0] != 0x80))
        return TR_IMAGEN;
    /* El firmware escribe el primer píxel blanco como 0x00; para recortar hace falta su nivel. */
    const uint8_t primero = datos[0];
    if (primero == 0x00)
        datos[0] = 0xFC;
    if (mxm_parse(datos, n, indice) != 0) {
        datos[0] = primero;
        return TR_IMAGEN;
    }
    for (int z = 0; z < a->zonas; z++)
        t[z] = tr_tiempo_ms(a, z) * 1000.0;
    inf->con_dibujo = a->zonas == 8 ? mxm_content8(datos, indice)
                    : a->zonas == 6 ? mxm_content6(datos, indice) : mxm_content(datos, indice);
    const int pasos = mxm_plan8(t, inf->con_dibujo, dura, activas);

    for (int k = 0; k < pasos && r == TR_OK; k++) {
        objetivo += dura[k];
        if (p->parar(p->ctx)) {
            r = TR_PARADO;
            break;
        }
        if (k > 0 || !p->mostrada) {   /* en el primer paso la imagen es la original */
            size_t m = recortar(a->zonas, datos, n, indice, activas[k], trabajo);
            if (trabajo[0] == 0xFC)
                trabajo[0] = 0x00;
            if (p->imagen(p->ctx, trabajo, m) != 0) {
                r = TR_ENVIO;
                break;
            }
        }
        /* Se descuenta la luz ya recibida: los retrasos no se acumulan de un paso al siguiente. */
        const uint64_t antes = medido, meta = (uint64_t)(objetivo + 0.5);
        if (meta > medido)
            r = iluminar(p, a->luz_pct, meta - medido, &medido);
        for (int z = 0; z < a->zonas; z++)
            if (activas[k] >> z & 1)
                inf->dosis_us[z] += (uint32_t)(medido - antes);
        if (r == TR_OK)
            inf->pasos++;
    }
    if (r != TR_OK && apagar(p) != 0)
        r = TR_LUZ_ENCENDIDA;
    inf->luz_us = (uint32_t)medido;
    datos[0] = primero;
    return r;
}

/* --- perfiles: una línea por resina, «milisegundos potencia nombre» ------------- */

static int perfil_valido(const struct tr_perfil *p)
{
    size_t n = strnlen(p->nombre, TR_NOMBRE);
    if (!n || n >= TR_NOMBRE || p->nombre[0] == ' ' || p->nombre[n - 1] == ' ')
        return 0;
    for (size_t i = 0; i < n; i++)
        if ((unsigned char)p->nombre[i] < 0x20 || p->nombre[i] == 0x7F)
            return 0;
    return p->exposicion_ms >= 500 && p->exposicion_ms <= TIEMPO_MAX_MS && en_rango(TR_LUZ, p->luz_pct);
}

int tr_perfil_poner(struct tr_perfil *v, int *n, const char *nombre, int ms, int pct)
{
    struct tr_perfil p = {.exposicion_ms = ms, .luz_pct = pct};
    int i = 0;
    if (strlen(nombre) >= TR_NOMBRE)
        return -1;
    strcpy(p.nombre, nombre);
    while (i < *n && strcmp(v[i].nombre, nombre) != 0)
        i++;
    if (!perfil_valido(&p) || i >= TR_PERFILES)
        return -1;
    v[i] = p;
    if (i == *n)
        ++*n;
    return 0;
}

static int numero(char **s)
{
    int v = 0, cifras = 0;
    for (; **s >= '0' && **s <= '9'; ++*s)
        if (++cifras <= 6)
            v = v * 10 + (**s - '0');
    if (!cifras || cifras > 6 || **s != ' ')
        return -1;
    ++*s;
    return v;
}

int tr_perfiles_leer(const char *ruta, struct tr_perfil *v)
{
    char linea[128];
    int n = 0;
    FILE *f = fopen(ruta, "r");
    if (!f)
        return access(ruta, F_OK) == 0 ? -1 : 0;   /* aún no hay perfiles */
    while (n >= 0 && fgets(linea, sizeof linea, f)) {
        char *s = linea, *fin = strchr(linea, '\n');
        if (!fin) {
            n = -1;
            break;
        }
        *fin = 0;
        int ms = numero(&s), pct = ms < 0 ? -1 : numero(&s), antes = n;
        if (pct < 0 || tr_perfil_poner(v, &n, s, ms, pct) != 0 || n == antes)
            n = -1;
    }
    if (ferror(f))
        n = -1;
    fclose(f);
    return n;
}

/* Escribe en un archivo aparte y lo cambia al final: un corte de luz deja el anterior. */
int tr_perfiles_guardar(const char *ruta, const struct tr_perfil *v, int n)
{
    char tmp[256];
    if (n < 0 || n > TR_PERFILES || snprintf(tmp, sizeof tmp, "%s.nuevo", ruta) >= (int)sizeof tmp)
        return -1;
    FILE *f = fopen(tmp, "w");
    if (!f)
        return -1;
    int mal = 0;
    for (int i = 0; i < n && !mal; i++)
        mal = !perfil_valido(&v[i]) || fprintf(f, "%d %d %s\n", v[i].exposicion_ms, v[i].luz_pct, v[i].nombre) < 0;
    mal |= fflush(f) != 0 || fsync(fileno(f)) != 0;
    mal |= fclose(f) != 0;
    if (mal || rename(tmp, ruta) != 0) {
        unlink(tmp);
        return -1;
    }
    return 0;
}
