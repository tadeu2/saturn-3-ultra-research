/* SPDX-License-Identifier: AGPL-3.0-or-later
 * Impresora simulada para test_resina.c: reloj virtual, pantalla y luz de mentira.
 *
 * Uso: simulador IMAGEN CARPETA [orden...]
 *   inicial+ inicial- salto+ salto- zonas+ zonas- luz+ luz-   pulsa ese botón
 *   retraso=US     la luz tarda US de más en apagarse        parar=MS   pulsa Detener
 *   fallo=imagen:N | fallo=luz:N | fallo=apagar              provoca un error
 *   perfil=ZONA:NOMBRE                                       guarda la zona elegida
 * Guarda en CARPETA cada imagen mostrada y escribe el resultado en JSON. */
#include "test_resina.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct sim {
    uint64_t t, encendida, parar_us;
    unsigned retraso, imagenes, encendidos;
    int fallo_imagen, fallo_luz, fallo_apagar, luz, luz_en_cambio;
    uint32_t luz_us[TR_ZONAS];
    const char *carpeta;
};

static int imagen(void *c, const uint8_t *d, size_t n)
{
    struct sim *s = c;
    char ruta[512];
    if (s->luz)
        s->luz_en_cambio = 1;
    s->t += 28 + (uint64_t)n * 8 / 30;            /* SPI a 30 MHz */
    if ((int)++s->imagenes == s->fallo_imagen)
        return -1;
    snprintf(ruta, sizeof ruta, "%s/%u.bin", s->carpeta, s->imagenes);
    FILE *f = fopen(ruta, "wb");
    if (!f || fwrite(d, 1, n, f) != n || fclose(f))
        abort();
    return 0;
}

static int luz(void *c, int pct)
{
    struct sim *s = c;
    if (pct) {
        if ((int)++s->encendidos == s->fallo_luz)
            return -1;
        s->luz = pct;
        s->encendida = s->t;
    } else {
        if (s->fallo_apagar)
            return -1;
        if (s->luz) {
            s->t += s->retraso;
            if (s->imagenes && s->imagenes <= TR_ZONAS)
                s->luz_us[s->imagenes - 1] += (uint32_t)(s->t - s->encendida);
        }
        s->luz = 0;
    }
    return 0;
}

static uint64_t ahora(void *c) { return ((struct sim *)c)->t; }
static void esperar(void *c, uint64_t us) { ((struct sim *)c)->t += us; }
static int parar(void *c) { struct sim *s = c; return s->parar_us && s->t >= s->parar_us; }

int main(int argc, char **argv)
{
    static const char *CAMPOS[] = {"inicial", "salto", "zonas", "luz"};
    struct sim s = {0};
    struct tr_ajustes a = tr_iniciales();
    const char *perfil = NULL;
    if (argc < 3)
        return 2;
    s.carpeta = argv[2];
    for (int i = 3; i < argc; i++) {
        const char *o = argv[i];
        int c, usada = 0;
        for (c = 0; c < 4; c++) {
            size_t l = strlen(CAMPOS[c]);
            if (!strncmp(o, CAMPOS[c], l) && (o[l] == '+' || o[l] == '-') && !o[l + 1]) {
                tr_pulsar(&a, c, o[l] == '+' ? 1 : -1);
                usada = 1;
            }
        }
        if (usada) continue;
        if (!strncmp(o, "retraso=", 8)) s.retraso = (unsigned)atoi(o + 8);
        else if (!strncmp(o, "parar=", 6)) s.parar_us = (uint64_t)atoi(o + 6) * 1000;
        else if (!strncmp(o, "fallo=imagen:", 13)) s.fallo_imagen = atoi(o + 13);
        else if (!strncmp(o, "fallo=luz:", 10)) s.fallo_luz = atoi(o + 10);
        else if (!strcmp(o, "fallo=apagar")) s.fallo_apagar = 1;
        else if (!strncmp(o, "perfil=", 7) && o[7] >= '1' && o[7] <= '8' && o[8] == ':') perfil = o + 7;
        else { fprintf(stderr, "orden desconocida: %s\n", o); return 2; }
    }
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    fseek(f, 0, SEEK_END);
    size_t n = (size_t)ftell(f);
    rewind(f);
    uint8_t *d = malloc(n + 1), *orig = malloc(n + 1), *w = malloc(n + TR_EXTRA);
    uint32_t *ind = malloc((TR_MEDIAS_LINEAS + 1) * sizeof *ind);
    if (!d || !orig || !w || !ind || fread(d, 1, n, f) != n) return 2;
    fclose(f);
    memcpy(orig, d, n);

    struct tr_placa p = {&s, imagen, luz, ahora, esperar, parar, 0};
    struct tr_informe inf;
    int r = tr_capa(&a, &p, d, n, w, n + TR_EXTRA, ind, &inf);

    int guardado = 0;
    if (perfil && r == TR_OK && perfil[0] - '0' <= a.zonas) {
        char ruta[512];
        struct tr_perfil v[TR_PERFILES];
        snprintf(ruta, sizeof ruta, "%s/perfiles.txt", s.carpeta);
        int k = tr_perfiles_leer(ruta, v);
        guardado = k >= 0 && !tr_perfil_poner(v, &k, perfil + 2, tr_tiempo_ms(&a, perfil[0] - '1'), a.luz_pct)
                   && !tr_perfiles_guardar(ruta, v, k);
    }
    printf("{\"resultado\": %d, \"inicial_ms\": %d, \"salto_ms\": %d, \"zonas\": %d, \"luz_pct\": %d, \"pasos\": %d, "
           "\"total_us\": %llu, \"luz_final\": %d, \"luz_en_cambio\": %d, \"original_intacto\": %d, \"perfil\": %d",
           r, a.inicial_ms, a.salto_ms, a.zonas, a.luz_pct, inf.pasos, (unsigned long long)s.t, s.luz,
           s.luz_en_cambio, !memcmp(orig, d, n), guardado);
    printf(", \"dosis_us\": [");
    for (int i = 0; i < TR_ZONAS; i++) printf("%s%u", i ? ", " : "", inf.dosis_us[i]);
    printf("], \"luz_us\": [");
    for (int i = 0; i < TR_ZONAS; i++) printf("%s%u", i ? ", " : "", s.luz_us[i]);
    printf("]}\n");
    free(d); free(orig); free(w); free(ind);
    return 0;
}
