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

#ifndef OBS_RAIZ
#define OBS_RAIZ "" /* las pruebas anteponen una carpeta temporal */
#endif
#ifndef OBS_SHA256
#define OBS_SHA256 "fd34c8c5d771c6d79325b351903e42fe436f5413b6e1e943eb145e548aa1cf7b"
#define OBS_TAMANO 1214132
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

/* ---- comprobación del ejecutable ---- */

static const uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

#define ROT(x, n) ((x) >> (n) | (x) << (32 - (n)))

static void bloque(uint32_t h[8], const uint8_t *p)
{
    uint32_t w[64], s[8];
    for (int i = 0; i < 16; i++)
        w[i] = (uint32_t)p[4 * i] << 24 | (uint32_t)p[4 * i + 1] << 16 | (uint32_t)p[4 * i + 2] << 8 | p[4 * i + 3];
    for (int i = 16; i < 64; i++)
        w[i] = w[i - 16] + w[i - 7] + (ROT(w[i - 15], 7) ^ ROT(w[i - 15], 18) ^ w[i - 15] >> 3)
             + (ROT(w[i - 2], 17) ^ ROT(w[i - 2], 19) ^ w[i - 2] >> 10);
    memcpy(s, h, sizeof s);
    for (int i = 0; i < 64; i++) {
        uint32_t a = s[7] + (ROT(s[4], 6) ^ ROT(s[4], 11) ^ ROT(s[4], 25))
                   + ((s[4] & s[5]) ^ (~s[4] & s[6])) + K[i] + w[i];
        uint32_t b = (ROT(s[0], 2) ^ ROT(s[0], 13) ^ ROT(s[0], 22)) + ((s[0] & s[1]) ^ (s[0] & s[2]) ^ (s[1] & s[2]));
        memmove(s + 1, s, 7 * sizeof *s);
        s[4] += a;
        s[0] = a + b;
    }
    for (int i = 0; i < 8; i++) h[i] += s[i];
}

static int es_el_programa_esperado(void)
{
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    uint8_t b[4096 + 72];
    uint64_t total = 0;
    size_t resto = 0;
    char hex[65];
    int fd = real_open64("/proc/self/exe", O_RDONLY | O_CLOEXEC);
    if (fd < 0) return 0;
#ifdef OBS_TAMANO
    if (lseek(fd, 0, SEEK_END) != OBS_TAMANO || lseek(fd, 0, SEEK_SET) != 0) {
        real_close(fd);
        return 0;
    }
#endif
    for (;;) {
        ssize_t n = read(fd, b + resto, 4096 - resto);
        if (n < 0) {
            real_close(fd);
            return 0;
        }
        if (n == 0) break;
        total += (uint64_t)n;
        resto += (size_t)n;
        size_t i = 0;
        for (; i + 64 <= resto; i += 64) bloque(h, b + i);
        memmove(b, b + i, resto - i);
        resto -= i;
    }
    real_close(fd);
    b[resto++] = 0x80;
    while (resto % 64 != 56) b[resto++] = 0;
    for (int i = 7; i >= 0; i--) b[resto++] = (uint8_t)(total * 8 >> (8 * i));
    for (size_t i = 0; i < resto; i += 64) bloque(h, b + i);
    for (int i = 0; i < 8; i++) snprintf(hex + 8 * i, 9, "%08x", (unsigned)h[i]);
    return !strcmp(hex, OBS_SHA256);
}

__attribute__((constructor)) static void iniciar(void)
{
    int e = errno;
    buscar_originales();
    if (!real_write || !real_open64 || !real_close) goto fin;
    if (access(RUTA_APAGADO, F_OK) == 0 || !es_el_programa_esperado()) goto fin;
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
