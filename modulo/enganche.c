/* SPDX-License-Identifier: AGPL-3.0-or-later
 * Conecta el test de resina con `chitu` (Saturn 3 Ultra, firmware V1.6.0).
 *
 * El programa muestra la capa, enciende la luz escribiendo en `duty_cycle` y solo después anota la hora de
 * inicio (0x4fbc0-0x4fbe8). Este módulo guarda una copia de cada imagen que pasa hacia la pantalla. Durante un
 * test, cuando el programa va a encender la luz, hace en su lugar la exposición por zonas y vuelve con la luz
 * apagada. El programa espera entonces a oscuras el tiempo que diga el archivo y sigue con la capa siguiente.
 *
 * Reglas:
 *  - Sin test en marcha no cambia ninguna llamada.
 *  - Solo se activa si el ejecutable es exactamente el esperado; también se apaga con /customer/test_off.
 *  - Si algo falla durante un test, la luz no vuelve a encenderse hasta la impresión siguiente.
 *  - Nunca usa más potencia que la que pide el programa.
 *
 * Orden de inicio, en /tmp/test_resina.conf (se borra al leerlo):
 *   TR1 inicial_ms salto_ms zonas luz_% capas_base capas_totales
 * Para detener: crear /tmp/test_resina.parar. Resultado: /tmp/test_resina.estado */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <sys/syscall.h>
#include <time.h>

#include "../comun/identidad.h"
#include "test_resina.h"

#ifndef MOD_RAIZ
#define MOD_RAIZ ""
#endif
#ifndef MOD_SHA256
#define MOD_SHA256 CHITU_V160_SHA256
#define MOD_TAMANO CHITU_V160_TAMANO
#endif
#ifndef MOD_CADUCA_MS
#define MOD_CADUCA_MS (15 * 60 * 1000)   /* orden sin usar: se descarta */
#endif

#define RUTA_SPI MOD_RAIZ "/dev/spidev0.0"
#define RUTA_UV MOD_RAIZ "/sys/class/pwm/pwmchip0/pwm0/duty_cycle"
#define RUTA_ORDEN MOD_RAIZ "/tmp/test_resina.conf"
#define RUTA_PARAR MOD_RAIZ "/tmp/test_resina.parar"
#define RUTA_ESTADO MOD_RAIZ "/tmp/test_resina.estado"
#define RUTA_APAGADO MOD_RAIZ "/customer/test_off"

#define TOPE_IMAGEN (4u << 20)
#define TROZO 4096u
#define PUBLICA __attribute__((visibility("default")))

static ssize_t (*real_write)(int, const void *, size_t);
static int (*real_open64)(const char *, int, ...);
static int (*real_close)(int);

/* Funciones del propio programa: eligen el canal y usan su mismo cerrojo. */
static int (*app_orden)(uint8_t);
static int (*app_datos)(const uint8_t *, uint16_t);
static const volatile uint8_t *app_canal;   /* 0 = pantalla; el otro canal lleva los motores */

static atomic_int activo, fd_spi = -1, fd_uv = -1;
static atomic_int hilo_test;     /* hilo que está exponiendo por zonas, o 0 */
static atomic_int intruso;       /* otro hilo ha tocado la pantalla durante la exposición */

enum { NADA, EN_MARCHA, ANULADO };
static struct {
    int estado, base, total, capa, abierta, completa, desborde;
    struct tr_ajustes a;
    uint64_t desde_us;
    uint8_t *imagen, *trabajo;
    uint32_t *indice;
    size_t n;
} t;

/* --- impresora ---------------------------------------------------------------- */

static uint64_t ahora(void *c)
{
    struct timespec x;
    (void)c;
    clock_gettime(CLOCK_MONOTONIC, &x);
    return (uint64_t)x.tv_sec * 1000000u + (uint64_t)x.tv_nsec / 1000u;
}

static void esperar(void *c, uint64_t us)
{
    struct timespec x = {(time_t)(us / 1000000u), (long)(us % 1000000u) * 1000};
    (void)c;
    nanosleep(&x, NULL);
}

static int parar(void *c)
{
    (void)c;
    return atomic_load(&intruso) || access(RUTA_PARAR, F_OK) == 0;
}

static int imagen(void *c, const uint8_t *d, size_t n)
{
    static const uint8_t limpiar[] = {0x00, 0x10, 0x20, 0xFD};   /* como hace 0x4e910 */
    (void)c;
    for (size_t i = 0; i < sizeof limpiar; i++)
        if (app_orden(limpiar[i]) != 0)
            return -1;
    while (n) {
        uint16_t k = (uint16_t)(n < TROZO ? n : TROZO);
        if (app_datos(d, k) != 0)
            return -1;
        d += k;
        n -= k;
    }
    return app_orden(0x08);
}

static int luz(void *c, int pct)
{
    char b[8];
    int fd = *(int *)c, k = snprintf(b, sizeof b, "%d", pct);
    return real_write(fd, b, (size_t)k) == k ? 0 : -1;
}

/* --- estado del test ------------------------------------------------------------ */

static void publicar(int resultado, const struct tr_informe *inf)
{
    char b[256];
    int fd = real_open64(RUTA_ESTADO ".nuevo", O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC | O_NOFOLLOW, 0644);
    if (fd < 0)
        return;
    int k = snprintf(b, sizeof b, "{\"estado\": %d, \"capa\": %d, \"total\": %d, \"resultado\": %d, \"pasos\": %d, "
                     "\"luz_us\": %u}\n", t.estado, t.capa, t.total, resultado, inf ? inf->pasos : 0,
                     inf ? (unsigned)inf->luz_us : 0u);
    int bien = real_write(fd, b, (size_t)k) == k;
    if (real_close(fd) == 0 && bien)
        rename(RUTA_ESTADO ".nuevo", RUTA_ESTADO);
}

static void soltar(void)
{
    free(t.imagen);
    free(t.trabajo);
    free(t.indice);
    t.imagen = t.trabajo = NULL;
    t.indice = NULL;
    t.completa = 0;
}

static void anular(int resultado, const struct tr_informe *inf)
{
    t.estado = ANULADO;
    publicar(resultado, inf);
    soltar();
}

/* Lee «TR1 a b c d e f». Cualquier otra cosa se ignora. */
static int leer_orden(int v[6])
{
    char b[96];
    int fd = real_open64(RUTA_ORDEN, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        return 0;
    ssize_t n = read(fd, b, sizeof b - 1);
    real_close(fd);
    if (unlink(RUTA_ORDEN) != 0 || n < 4)   /* si no se puede borrar, se repetiría */
        return 0;
    b[n] = 0;
    const char *s = b + 3;
    if (memcmp(b, "TR1", 3) != 0)
        return 0;
    for (int i = 0; i < 6; i++) {
        int cifras = 0;
        if (*s++ != ' ')
            return 0;
        for (v[i] = 0; *s >= '0' && *s <= '9'; s++)
            if (++cifras <= 6)
                v[i] = v[i] * 10 + (*s - '0');
        if (!cifras || cifras > 6)
            return 0;
    }
    return *s == '\n' && !s[1];
}

static void empezar_si_hay_orden(void)
{
    int v[6];
    if (access(RUTA_ORDEN, F_OK) != 0 || !leer_orden(v))
        return;
    struct tr_ajustes a = {v[0], v[1], v[2], v[3]};
    if (!tr_validar(&a) || v[4] >= v[5] || v[5] > 5000)
        return;
    unlink(RUTA_PARAR);
    t.a = a;
    t.base = v[4];
    t.total = v[5];
    t.capa = 0;
    t.desde_us = ahora(NULL);
    t.estado = EN_MARCHA;
    t.imagen = malloc(TOPE_IMAGEN);
    t.trabajo = malloc(TOPE_IMAGEN + TR_EXTRA);
    t.indice = malloc((TR_MEDIAS_LINEAS + 1) * sizeof *t.indice);
    if (!t.imagen || !t.trabajo || !t.indice) {   /* sin memoria no hay test */
        t.estado = NADA;
        soltar();
        publicar(TR_IMAGEN, NULL);
    } else {
        publicar(TR_OK, NULL);
    }
}

/* Cada orden o trozo que el programa ha mandado a la pantalla. */
static void ver_pantalla(const uint8_t *d, size_t n)
{
    if (n == 2 && d[0] == 0xFE) {
        if (d[1] == 0xFD) {
            /* Dos inicios seguidos sin imagen: acabó una impresión o empieza otra. */
            if (t.estado != NADA && t.abierta && !t.n && t.capa > 0) {
                t.estado = NADA;
                soltar();
            }
            if (t.estado == EN_MARCHA && t.capa == 0 && ahora(NULL) - t.desde_us > MOD_CADUCA_MS * 1000ull) {
                t.estado = NADA;
                soltar();
            }
            if (t.estado == NADA)
                empezar_si_hay_orden();
            t.abierta = 1;
            t.completa = t.desborde = 0;
            t.n = 0;
        } else if (d[1] == 0x08) {
            t.completa = t.abierta && t.n && !t.desborde;
            t.abierta = 0;
        }
    } else if (t.abierta) {
        if (t.estado == EN_MARCHA && !t.desborde && n <= TOPE_IMAGEN - t.n)
            memcpy(t.imagen + t.n, d, n);
        else
            t.desborde = 1;
        t.n += n;
        if (t.n > TOPE_IMAGEN)
            t.n = TOPE_IMAGEN;
    }
}

/* El programa va a encender la luz. Devuelve 1 si ya se ha hecho aquí lo que tocaba. */
static int exponer(int fd, int pct)
{
    struct tr_informe inf;
    if (t.estado == NADA)
        return 0;
    if (t.estado == ANULADO)
        return 1;
    if (t.capa++ < t.base) {
        publicar(TR_OK, NULL);
        return 0;                 /* capa base: la expone el programa */
    }
    if (!t.completa) {
        anular(TR_IMAGEN, NULL);
        return 1;
    }
    struct tr_ajustes a = t.a;
    if (pct < a.luz_pct)
        a.luz_pct = pct;          /* si queda por debajo del mínimo, tr_capa lo rechaza */
    struct tr_placa p = {&fd, imagen, luz, ahora, esperar, parar, 1};
    atomic_store(&intruso, 0);
    atomic_store(&hilo_test, (int)syscall(SYS_gettid));
    int r = tr_capa(&a, &p, t.imagen, t.n, t.trabajo, TOPE_IMAGEN + TR_EXTRA, t.indice, &inf);
    atomic_store(&hilo_test, 0);
    t.completa = 0;               /* cada imagen se usa una vez */
    if (r != TR_OK) {
        anular(r, &inf);
        return 1;
    }
    publicar(r, &inf);
    if (t.capa >= t.total) {
        t.estado = NADA;
        publicar(r, &inf);
        soltar();
    }
    return 1;
}

/* --- llamadas interceptadas ------------------------------------------------------- */

static void buscar_originales(void)
{
#ifdef MOD_PRUEBAS
    real_write = dlsym(RTLD_DEFAULT, "sim_write");
#endif
    if (!real_write) real_write = dlsym(RTLD_NEXT, "write");
    if (!real_open64) real_open64 = dlsym(RTLD_NEXT, "open64");
    if (!real_close) real_close = dlsym(RTLD_NEXT, "close");
}

PUBLICA ssize_t write(int fd, const void *d, size_t n)
{
    if (!real_write) buscar_originales();
    if (!real_write) return syscall(SYS_write, fd, d, n);
    if (fd < 0 || !atomic_load_explicit(&activo, memory_order_relaxed)) return real_write(fd, d, n);
    const int spi = fd == atomic_load(&fd_spi), uv = fd == atomic_load(&fd_uv);
    if (!spi && !uv) return real_write(fd, d, n);

    const int hilo = atomic_load(&hilo_test), propio = hilo && hilo == (int)syscall(SYS_gettid);
    const int e = errno;
    if (uv && !propio) {
        const char *s = d;
        int v = 0;
        for (size_t i = 0; i < n && i < 6 && s[i] >= '0' && s[i] <= '9'; i++) v = v * 10 + (s[i] - '0');
        if (v > 0 && hilo) return (ssize_t)n;     /* otro hilo no enciende a mitad de un test */
        if (v > 0 && exponer(fd, v)) {
            errno = e;
            return (ssize_t)n;
        }
        errno = e;
    }
    const int pantalla = spi && !propio && *app_canal == 0;
    if (pantalla && hilo) atomic_store(&intruso, 1);
    ssize_t r = real_write(fd, d, n);
    if (pantalla && !hilo && r == (ssize_t)n) {
        const int e2 = errno;
        ver_pantalla(d, n);
        errno = e2;
    }
    return r;
}

PUBLICA int open64(const char *ruta, int flags, ...)
{
    mode_t modo = 0;
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list ap;
        va_start(ap, flags);
        modo = va_arg(ap, mode_t);
        va_end(ap);
    }
    if (!real_open64) buscar_originales();
    int fd = real_open64 ? real_open64(ruta, flags, modo) : (int)syscall(SYS_openat, AT_FDCWD, ruta, flags, modo);
    if (fd >= 0 && atomic_load_explicit(&activo, memory_order_relaxed)) {
        if (!strcmp(ruta, RUTA_SPI)) atomic_store(&fd_spi, fd);
        else if (!strcmp(ruta, RUTA_UV)) atomic_store(&fd_uv, fd);
    }
    return fd;
}

PUBLICA int close(int fd)
{
    if (!real_close) buscar_originales();
    if (fd >= 0 && atomic_load_explicit(&activo, memory_order_relaxed)) {
        int x = fd;
        atomic_compare_exchange_strong(&fd_spi, &x, -1);
        x = fd;
        atomic_compare_exchange_strong(&fd_uv, &x, -1);
    }
    return real_close ? real_close(fd) : (int)syscall(SYS_close, fd);
}

__attribute__((constructor)) static void iniciar(void)
{
    const int e = errno;
    buscar_originales();
    if (real_write && real_open64 && real_close && access(RUTA_APAGADO, F_OK) != 0
        && es_el_programa(MOD_SHA256, MOD_TAMANO, real_open64, real_close)) {
#ifdef MOD_PRUEBAS
        app_orden = dlsym(RTLD_DEFAULT, "sim_orden");
        app_datos = dlsym(RTLD_DEFAULT, "sim_datos");
        app_canal = dlsym(RTLD_DEFAULT, "sim_canal");
#else   /* direcciones fijas de la V1.6.0; el SHA-256 garantiza que es ese archivo */
        app_orden = (int (*)(uint8_t))0x53440;
        app_datos = (int (*)(const uint8_t *, uint16_t))0x53490;
        app_canal = (const volatile uint8_t *)0x15cd58;
#endif
        unsetenv("LD_PRELOAD");   /* que no lo hereden los programas que lance chitu */
        atomic_store(&activo, 1);
    }
    errno = e;
}
