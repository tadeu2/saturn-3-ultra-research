#!/bin/sh
# Arranca chitu. Con la marca presente, lo hace UNA vez con el observador.
# La marca se borra antes de probar: si algo falla, basta apagar y encender.
MARCA=/customer/observador_una_vez
MODULO=/customer/observador.so
COPIA=/customer/copiar_registro.sh

if [ -e "$MARCA" ]; then
	rm -f "$MARCA"
	sync
	if [ ! -e "$MARCA" ] && [ -s "$MODULO" ]; then
		LD_PRELOAD="$MODULO" /customer/resources/chitu &
		[ -f "$COPIA" ] && nice -n 19 sh "$COPIA" >/dev/null 2>&1 &
		exit 0
	fi
fi
/customer/resources/chitu &
