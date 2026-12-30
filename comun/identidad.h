/* SPDX-License-Identifier: AGPL-3.0-or-later
 * Comprueba que el módulo se ha cargado en el programa exacto para el que se escribió. */
#ifndef IDENTIDAD_H
#define IDENTIDAD_H
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#define CHITU_V160_SHA256 "fd34c8c5d771c6d79325b351903e42fe436f5413b6e1e943eb145e548aa1cf7b"
#define CHITU_V160_TAMANO 1214132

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

/* Compara el ejecutable en marcha con un tamaño (0 = no mirar) y un SHA-256. */
static int es_el_programa(const char *esperado, long tamano, int (*abrir)(const char *, int, ...), int (*cerrar)(int))
{
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    uint8_t b[4096 + 72];
    uint64_t total = 0;
    size_t resto = 0;
    char hex[65];
    int fd = abrir("/proc/self/exe", O_RDONLY | O_CLOEXEC);
    if (fd < 0) return 0;
    if (tamano && (lseek(fd, 0, SEEK_END) != tamano || lseek(fd, 0, SEEK_SET) != 0)) {
        cerrar(fd);
        return 0;
    }
    for (;;) {
        ssize_t n = read(fd, b + resto, 4096 - resto);
        if (n < 0) {
            cerrar(fd);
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
    cerrar(fd);
    b[resto++] = 0x80;
    while (resto % 64 != 56) b[resto++] = 0;
    for (int i = 7; i >= 0; i--) b[resto++] = (uint8_t)(total * 8 >> (8 * i));
    for (size_t i = 0; i < resto; i += 64) bloque(h, b + i);
    for (int i = 0; i < 8; i++) snprintf(hex + 8 * i, 9, "%08x", (unsigned)h[i]);
    return !strcmp(hex, esperado);
}
#endif
