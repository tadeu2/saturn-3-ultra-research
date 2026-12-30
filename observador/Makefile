# make            compila para la impresora (ARM). El resultado NO es un firmware.
# Se enlaza sin versiones de glibc para que sirva con la 2.28 de la impresora.
CC_ARM ?= arm-linux-gnueabihf-gcc
AVISOS = -std=gnu11 -Wall -Wextra -Werror -O2 -U_TIME_BITS -U_FILE_OFFSET_BITS

salida/observador.so: observador.c ../comun/identidad.h
	mkdir -p salida
	$(CC_ARM) $(AVISOS) -march=armv7-a -mfpu=neon -mfloat-abi=hard -fPIC -fvisibility=hidden \
		-shared -nostdlib -Wl,-soname,observador.so -Wl,-z,relro -o $@ $< -lgcc

clean:
	rm -rf salida
.PHONY: clean
