# make: compila el simulador (PC) y la biblioteca (ARM). El resultado NO es un firmware instalable.
CC ?= gcc
CC_ARM ?= arm-linux-gnueabihf-gcc
AVISOS = -std=gnu11 -Wall -Wextra -Werror -O2
NUCLEO = test_resina.c test_resina.h ../terceros/orbitos/sgmxmask.h
all: salida/simulador salida/test_resina.so
salida/simulador: simulador.c $(NUCLEO)
	mkdir -p salida
	$(CC) $(AVISOS) -o $@ simulador.c test_resina.c
# Sin versiones de glibc, para que sirva con la 2.28 de la impresora.
salida/test_resina.so: enganche.c ../comun/identidad.h $(NUCLEO)
	mkdir -p salida
	$(CC_ARM) $(AVISOS) -U_TIME_BITS -U_FILE_OFFSET_BITS -march=armv7-a -mfpu=neon -mfloat-abi=hard -fPIC \
		-fvisibility=hidden -shared -nostdlib -Wl,-soname,test_resina.so -Wl,-z,relro -o $@ enganche.c test_resina.c -lgcc
clean:
	rm -rf salida
.PHONY: all clean
