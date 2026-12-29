/* Imita el modo en que chitu usa la pantalla y la luz. Solo para las pruebas. */
#define _LARGEFILE64_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static int spi;

static void pausa(int ms)
{
    struct timespec t = {ms / 1000, (ms % 1000) * 1000000L};
    nanosleep(&t, NULL);
}

static void orden(unsigned char c)
{
    unsigned char b[2] = {0xFE, c};
    if (write(spi, b, 2) != 2) exit(2);
}

static void luz(int v)
{
    char b[16];
    int n = snprintf(b, sizeof b, "%d", v);
    int fd = open64(OBS_RAIZ "/sys/class/pwm/pwmchip0/pwm0/duty_cycle", O_WRONLY | O_APPEND);
    if (fd < 0 || write(fd, b, n) != n || close(fd)) exit(3);
}

int main(int argc, char **argv)
{
    int capas = argc > 1 ? atoi(argv[1]) : 3, expo = argc > 2 ? atoi(argv[2]) : 60;
    static unsigned char trozo[4096];
    memset(trozo, 0x7D, sizeof trozo);
    if ((spi = open64(OBS_RAIZ "/dev/spidev0.0", O_RDWR | O_APPEND)) < 0) return 1;
    for (int c = 0; c < capas; c++) {
        orden(0x00), orden(0x10), orden(0x20), orden(0xFD);
        for (int i = 0; i < 5; i++)
            if (write(spi, trozo, sizeof trozo) != sizeof trozo) return 4;
        pausa(expo ? 5 : 0);
        orden(0x08);
        luz(100);
        pausa(expo);
        luz(0);
    }
    if (close(spi)) return 5;
    errno = 0;
    if (write(spi, "x", 1) != -1 || errno != EBADF) return 6; /* errores intactos */
    fflush(stdout);
    if (system("echo hijo=$LD_PRELOAD")) return 7;
    pausa(300);
    return 0;
}
