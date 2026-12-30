/*
 * Observador para la Saturn 3 Ultra (firmware V1.6.0).
 *
 * Biblioteca que se carga junto a `chitu` y anota cuándo se envía cada imagen,
 * cuándo se enciende y se apaga la luz UV y cuánta memoria queda libre.
 *
 * Reglas:
 *  - Nunca cambia, retrasa a propósito ni bloquea una llamada del programa.
 *  - Solo se activa si el ejecutable es exactamente el esperado (SHA-256).
 *  - No escribe en la memoria interna: el registro va a /tmp y tiene tope.
 *  - Los hilos de impresión solo dejan un apunte en memoria; otro hilo de baja
 *    prioridad lo pasa al archivo. Si no da abasto, se pierden apuntes, no tiempo.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#include "../comun/identidad.h"

#ifndef OBS_RAIZ
#define OBS_RAIZ "" /* las pruebas anteponen una carpeta temporal */
#endif
#ifndef OBS_SHA256
#define OBS_SHA256 CHITU_V160_SHA256
#define OBS_TAMANO CHITU_V160_TAMANO
#endif
#ifndef OBS_TAMANO
#define OBS_TAMANO 0
#endif
#ifndef OBS_TOPE
#define OBS_TOPE (512 * 1024)
#endif
#ifndef OBS_ESPERA_MS
#define OBS_ESPERA_MS 500
#endif

#define RUTA_SPI OBS_RAIZ "/dev/spidev0.0"
#define RUTA_UV OBS_RAIZ "/sys/class/pwm/pwmchip0/pwm0/duty_cycle"
#define RUTA_REGISTRO OBS_RAIZ "/tmp/observador.csv"
#define RUTA_APAGADO OBS_RAIZ "/customer/observador_off"

/* ---- funciones originales ---- */

static ssize_t (*real_write)(int, const void *, size_t);
static int (*real_open64)(const char *, int, ...);
static int (*real_close)(int);

static void buscar_originales(void)
{
    if (!real_write) real_write = dlsym(RTLD_NEXT, "write");
    if (!real_open64) real_open64 = dlsym(RTLD_NEXT, "open64");
    if (!real_close) real_close = dlsym(RTLD_NEXT, "close");
}

/* ---- cola de apuntes: muchos escritores, un lector, sin bloqueos ---- */

enum { CAPACIDAD = 1024 };

typedef struct {
    atomic_uint turno;
    int64_t us;
    uint32_t a, b;
    char tipo;
} Apunte;

static Apunte cola[CAPACIDAD];
static atomic_uint cabeza;
static unsigned cola_lector;
static atomic_uint perdidos;
static atomic_int activo;
static atomic_int fd_spi = -1, fd_uv = -1;
static atomic_uint bytes_imagen, trozos_imagen;

/* Sustituye a atoi, que con compiladores nuevos pide funciones que la glibc 2.28 no tiene. */
static unsigned numero(const char *s, size_t n)
{
    unsigned v = 0;
    size_t i = 0;
    while (i < n && s[i] == ' ') i++;
    for (; i < n && s[i] >= '0' && s[i] <= '9'; i++) v = v * 10 + (unsigned)(s[i] - '0');
    return v;
}

static int64_t ahora_us(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}

static void apuntar(char tipo, int64_t us, uint32_t a, uint32_t b)
{
    unsigned pos = atomic_load_explicit(&cabeza, memory_order_relaxed);
    for (;;) {
        Apunte *p = &cola[pos % CAPACIDAD];
        int dif = (int)(atomic_load_explicit(&p->turno, memory_order_acquire) - pos);
        if (dif == 0) {
            if (atomic_compare_exchange_weak(&cabeza, &pos, pos + 1)) {
                p->us = us;
                p->a = a;
                p->b = b;
                p->tipo = tipo;
                atomic_store_explicit(&p->turno, pos + 1, memory_order_release);
                return;
            }
        } else if (dif < 0) { /* llena */
            atomic_fetch_add(&perdidos, 1);
            return;
        } else {
            pos = atomic_load_explicit(&cabeza, memory_order_relaxed);
        }
    }
}

static int sacar(Apunte *out)
{
    Apunte *p = &cola[cola_lector % CAPACIDAD];
    if (atomic_load_explicit(&p->turno, memory_order_acquire) != cola_lector + 1) return 0;
    out->us = p->us;
    out->a = p->a;
    out->b = p->b;
    out->tipo = p->tipo;
    atomic_store_explicit(&p->turno, cola_lector + CAPACIDAD, memory_order_release);
    cola_lector++;
    return 1;
}

/* ---- llamadas observadas ---- */

static void mirar_spi(const uint8_t *d, size_t n, int64_t t0, int64_t t1)
{
    if (n == 2 && d[0] == 0xFE) {
        if (d[1] == 0xFD) { /* empieza una imagen */
            atomic_store(&bytes_imagen, 0);
            atomic_store(&trozos_imagen, 0);
            apuntar('I', t0, 0, 0);
        } else if (d[1] == 0x08) { /* mostrar la imagen */
            apuntar('M', t1, atomic_load(&bytes_imagen), atomic_load(&trozos_imagen));
        }
    } else if (n >= 512) {
        atomic_fetch_add(&bytes_imagen, (unsigned)n);
        if (atomic_fetch_add(&trozos_imagen, 1) == 0) apuntar('P', t0, 0, 0);
    }
}

__attribute__((visibility("default"))) ssize_t write(int fd, const void *d, size_t n)
{
    if (!real_write) buscar_originales();
    if (!real_write) return syscall(SYS_write, fd, d, n);
    if (!atomic_load_explicit(&activo, memory_order_relaxed) || fd < 0) return real_write(fd, d, n);

    int spi = fd == atomic_load(&fd_spi), uv = fd == atomic_load(&fd_uv);
    if (!spi && !uv) return real_write(fd, d, n);

    int64_t t0 = ahora_us();
    ssize_t r = real_write(fd, d, n);
    int e = errno;
    if (r == (ssize_t)n) {
        if (spi) {
            mirar_spi(d, n, t0, ahora_us());
        } else {
            int64_t t1 = ahora_us();
            apuntar('U', t1, numero(d, n), (uint32_t)(t1 - t0));
        }
    } else {
        apuntar('E', t0, spi ? 1 : 2, r < 0 ? (uint32_t)e : 0);
    }
    errno = e;
    return r;
}

__attribute__((visibility("default"))) int open64(const char *ruta, int flags, ...)
{
    mode_t modo = 0;
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list ap;
        va_start(ap, flags);
        modo = va_arg(ap, mode_t);
        va_end(ap);
    }
    if (!real_open64) buscar_originales();
    int fd = real_open64 ? real_open64(ruta, flags, modo)
                         : (int)syscall(SYS_openat, AT_FDCWD, ruta, flags, modo);
    if (fd >= 0 && atomic_load_explicit(&activo, memory_order_relaxed)) {
        int e = errno;
        if (!strcmp(ruta, RUTA_SPI)) atomic_store(&fd_spi, fd);
        else if (!strcmp(ruta, RUTA_UV)) atomic_store(&fd_uv, fd);
        errno = e;
    }
    return fd;
}

__attribute__((visibility("default"))) int close(int fd)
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

/* ---- hilo que guarda el registro ---- */

static int registro = -1;
static size_t escritos;

static int leer_kb(const char *ruta, const char *clave)
{
    char b[2048], *p;
    int fd = real_open64(ruta, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return -1;
    ssize_t n = read(fd, b, sizeof b - 1);
    real_close(fd);
    if (n <= 0) return -1;
    b[n] = 0;
    p = strstr(b, clave);
    if (!p) return -1;
    p += strlen(clave);
    while (*p == '\t') p++;
    return (int)numero(p, strlen(p));
}

static int guardar(const char *l, int n)
{
    if (n <= 0 || escritos + (size_t)n > OBS_TOPE) return 0;
    if (real_write(registro, l, (size_t)n) != n) return 0;
    escritos += (size_t)n;
    return 1;
}

static void *hilo_registro(void *nada)
{
    char l[96];
    int64_t memoria = 0;
    unsigned avisados = 0;
    setpriority(PRIO_PROCESS, (id_t)syscall(SYS_gettid), 19);
    for (;;) {
        Apunte p;
        int sigue = 1;
        while (sigue && sacar(&p))
            sigue = guardar(l, snprintf(l, sizeof l, "%lld,%c,%u,%u\n", (long long)p.us, p.tipo, p.a, p.b));
        unsigned per = atomic_load(&perdidos);
        if (sigue && per != avisados) {
            sigue = guardar(l, snprintf(l, sizeof l, "%lld,X,%u,0\n", (long long)ahora_us(), per));
            avisados = per;
        }
        if (sigue && ahora_us() >= memoria) {
            sigue = guardar(l, snprintf(l, sizeof l, "%lld,R,%d,%d\n", (long long)ahora_us(),
                                        leer_kb("/proc/meminfo", "MemAvailable:"),
                                        leer_kb("/proc/self/status", "VmRSS:")));
            memoria = ahora_us() + 5000000;
        }
        if (!sigue) break; /* tope alcanzado o error: dejar de observar */
        struct timespec t = {OBS_ESPERA_MS / 1000, (OBS_ESPERA_MS % 1000) * 1000000L};
        nanosleep(&t, NULL);
    }
    atomic_store(&activo, 0);
    real_close(registro);
    return nada;
}

/* ---- inicio ---- */

__attribute__((constructor)) static void iniciar(void)
{
    int e = errno;
    buscar_originales();
    if (!real_write || !real_open64 || !real_close) goto fin;
    if (access(RUTA_APAGADO, F_OK) == 0 || !es_el_programa(OBS_SHA256, OBS_TAMANO, real_open64, real_close)) goto fin;
    unsetenv("LD_PRELOAD"); /* que no lo hereden los programas que lance chitu */

    for (unsigned i = 0; i < CAPACIDAD; i++) atomic_store(&cola[i].turno, i);
    registro = real_open64(RUTA_REGISTRO, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (registro < 0) goto fin;
    static const char titulo[] = "us,tipo,a,b\n";
    if (!guardar(titulo, sizeof titulo - 1)) goto cerrar;

    pthread_t h;
    pthread_attr_t at;
    sigset_t todas, antes;
    sigfillset(&todas);
    pthread_sigmask(SIG_SETMASK, &todas, &antes); /* las señales, para chitu */
    pthread_attr_init(&at);
    pthread_attr_setdetachstate(&at, PTHREAD_CREATE_DETACHED);
    pthread_attr_setstacksize(&at, 64 * 1024);
    atomic_store(&activo, 1);
    int mal = pthread_create(&h, &at, hilo_registro, NULL);
    pthread_attr_destroy(&at);
    pthread_sigmask(SIG_SETMASK, &antes, NULL);
    if (!mal) goto fin;
    atomic_store(&activo, 0);
cerrar:
    real_close(registro);
fin:
    errno = e;
}
