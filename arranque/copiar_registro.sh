#!/bin/sh
# Copia el registro del observador a un pendrive que tenga una carpeta "observador".
# LISTO.txt indica que la copia terminó; al borrarlo, se vuelve a copiar.
REGISTRO=/tmp/observador.csv

while sleep 5; do
	for USB in /media/sd*; do
		D="$USB/observador"
		[ -d "$D" ] && [ ! -e "$D/LISTO.txt" ] && [ -s "$REGISTRO" ] || continue
		mountpoint -q "$USB" || continue
		cp "$REGISTRO" "$D/registro.tmp" && fsync "$D/registro.tmp" &&
			mv -f "$D/registro.tmp" "$D/observador.csv" &&
			echo "Copia terminada" > "$D/LISTO.txt" && sync
	done
done
