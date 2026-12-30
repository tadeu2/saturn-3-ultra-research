/* SPDX-License-Identifier: AGPL-3.0-or-later
 * Imita el orden en que chitu V1.6.0 imprime: un hilo manda la imagen, otro la muestra, enciende la luz y luego
 * mira la hora. Anota cada llamada que llega al «hardware». Solo para las pruebas.
 * Uso: imitacion IMAGEN CARPETA IMPRESIONES CAPAS EXPOSICION_MS POTENCIA [fallo] */
#define _GNU_SOURCE
#include <fcntl.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#define PUBLICA __attribute__((visibility("default")))
PUBLICA uint8_t sim_canal;
static pthread_mutex_t cerrojo = PTHREAD_MUTEX_INITIALIZER;
static int spi = -1, uv = -1, imagenes, en_imagen, envios, fallo_envio;
static const char *carpeta, *fallo = "";
static FILE *img;
static uint8_t *capa;
static size_t n_capa;

/* atoi pediría aquí funciones que la glibc 2.28 no tiene. */
static int numero(const char *s)
{
    int v = 0;
    while (*s >= '0' && *s <= '9') v = v * 10 + (*s++ - '0');
    return v;
}

static long long us(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000LL + t.tv_nsec / 1000;
}

static void pausa(int ms)
{
    struct timespec t = {ms / 1000, (ms % 1000) * 1000000L};
    nanosleep(&t, NULL);
}

/* Lo que de verdad llega al «hardware». */
PUBLICA ssize_t sim_write(int fd, const void *d, size_t n)
{
    const uint8_t *b = d;
    if (fd == uv && uv >= 0) {
        if (!strcmp(fallo, "apagar") && b[0] == '0') return -1;
        printf("U %lld %.*s\n", us(), (int)n, (const char *)d);
    } else if (fd == spi && spi >= 0 && sim_canal == 0) {
        if (n == 2 && b[0] == 0xFE) {
            if (b[1] == 0xFD) {
                char r[512];
                if (img) fclose(img);
                snprintf(r, sizeof r, "%s/%d.bin", carpeta, ++imagenes);
                img = fopen(r, "wb");
                en_imagen = 1;
            } else if (b[1] == 0x08) {
                if (img) fclose(img);
                img = NULL;
                en_imagen = 0;
                printf("M %lld %d\n", us(), imagenes);
            }
        } else {
            if (fallo_envio && ++envios == fallo_envio) return -1;
            if (!en_imagen) printf("X 0 0\n");
            fwrite(d, 1, n, img);
        }
    }
    return syscall(SYS_write, fd, d, n);
}

static int enviar(const void *d, size_t n, int canal)
{
    pthread_mutex_lock(&cerrojo);
    sim_canal = (uint8_t)canal;
    int r = write(spi, d, n) == (ssize_t)n ? 0 : -1;
    pthread_mutex_unlock(&cerrojo);
    return r;
}
PUBLICA int sim_orden(uint8_t c) { uint8_t b[2] = {0xFE, c}; return enviar(b, 2, 0); }
PUBLICA int sim_datos(const uint8_t *d, uint16_t n) { return enviar(d, n, 0); }

static void limpiar(void) { sim_orden(0x00); sim_orden(0x10); sim_orden(0x20); sim_orden(0xFD); }

static void luz(int v)
{
    char b[16];
    int n = snprintf(b, sizeof b, "%d", v);
    uv = open64(MOD_RAIZ "/sys/class/pwm/pwmchip0/pwm0/duty_cycle", O_WRONLY);
    if (uv < 0 || (write(uv, b, n) != n && strcmp(fallo, "apagar"))) exit(3);
    close(uv);
    uv = -1;
}

static void *hilo_imagen(void *x)
{
    limpiar();
    size_t n = n_capa;
    if (!strcmp(fallo, "cortada")) n -= 5000;
    for (size_t i = 0; i < n; i += 4096) {
        static const uint8_t motor[] = {0xFE, 0xFD}, motor2[] = {0xFE, 0x04, 1, 2, 3, 4, 5};
        sim_datos(capa + i, (uint16_t)(n - i < 4096 ? n - i : 4096));
        enviar(motor, sizeof motor, 1);
        enviar(motor2, sizeof motor2, 1);
    }
    return x;
}

static void *hilo_intruso(void *x) { pausa(100); limpiar(); luz(100); return x; }
static void *hilo_parar(void *x) { pausa(700); close(creat(MOD_RAIZ "/tmp/test_resina.parar", 0600)); return x; }

int main(int argc, char **argv)
{
    if (argc < 7) return 2;
    carpeta = argv[2];
    int impresiones = numero(argv[3]), capas = numero(argv[4]), expo = numero(argv[5]), pot = numero(argv[6]);
    if (argc > 7) fallo = argv[7];
    if (!strcmp(fallo, "envio")) fallo_envio = 1;
    FILE *f = fopen(argv[1], "rb");
    capa = malloc(8 << 20);
    if (!f || !capa) return 2;
    n_capa = fread(capa, 1, 8 << 20, f);
    fclose(f);
    if (fallo_envio) fallo_envio = (int)((n_capa + 4095) / 4096) + 3;   /* en el segundo paso */
    if ((spi = open64(MOD_RAIZ "/dev/spidev0.0", O_RDWR)) < 0) return 1;
    for (int p = 0; p < impresiones; p++) {
        printf("P %lld %d\n", us(), p);
        limpiar();                                    /* 0x4e9dc: empieza la impresión */
        for (int c = 0; c < capas; c++) {
            pthread_t h, i;
            int con_hilo = 0;
            pthread_create(&h, NULL, hilo_imagen, NULL);
            pthread_join(h, NULL);
            printf("C %lld %d\n", us(), c);
            sim_orden(0x08);
            if (!strcmp(fallo, "intruso") && c == 0) con_hilo = !pthread_create(&i, NULL, hilo_intruso, NULL);
            if (!strcmp(fallo, "parar") && c == 0) con_hilo = !pthread_create(&i, NULL, hilo_parar, NULL);
            luz(pot);
            printf("T %lld 0\n", us());                /* 0x4fbd8: empieza a contar */
            pausa(expo);
            luz(0);
            if (con_hilo) pthread_join(i, NULL);
        }
        limpiar();                                    /* 0x4e8d0: termina el hilo de imágenes */
    }
    close(spi);
    free(capa);
    printf("F %lld 0\n", us());
    return 0;
}
