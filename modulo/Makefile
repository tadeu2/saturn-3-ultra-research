# make: compila el simulador para el PC. No genera nada instalable.
CC ?= gcc
AVISOS = -std=gnu11 -Wall -Wextra -Werror -O2
salida/simulador: simulador.c test_resina.c test_resina.h ../terceros/orbitos/sgmxmask.h
	mkdir -p salida
	$(CC) $(AVISOS) -o $@ simulador.c test_resina.c
clean:
	rm -rf salida
.PHONY: clean
