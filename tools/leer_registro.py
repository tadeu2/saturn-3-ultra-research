#!/usr/bin/env python3
"""Resume el registro del observador: tiempos por capa y memoria."""
import argparse
import csv
import statistics


def analizar(filas):
    """Devuelve (capas, resumen) a partir de filas (us, tipo, a, b)."""
    capas, actual, luz = [], None, None
    res = {"memoria_min_kb": None, "rss_max_kb": None, "perdidos": 0, "errores": 0}
    for us, tipo, a, b in filas:
        if tipo == "I":
            actual = {"inicio": us, "envio": None, "bytes": 0, "luz_ms": 0.0, "encendidos": 0, "muestra_a_luz_ms": None}
        elif tipo == "P" and actual:
            actual["primer"] = us
        elif tipo == "M" and actual:
            actual.update(muestra=us, bytes=a, envio=(us - actual["inicio"]) / 1000)
            if not actual["encendidos"]:
                capas.append(actual)
        elif tipo == "U":
            if a and luz is None:
                luz = us
                if capas:
                    c = capas[-1]
                    c["encendidos"] += 1
                    if c["muestra_a_luz_ms"] is None:
                        c["muestra_a_luz_ms"] = (us - c["muestra"]) / 1000
            elif not a and luz is not None:
                if capas:
                    capas[-1]["luz_ms"] += (us - luz) / 1000
                luz = None
        elif tipo == "R":
            if a >= 0:
                res["memoria_min_kb"] = min(a, res["memoria_min_kb"] if res["memoria_min_kb"] is not None else a)
            if b >= 0:
                res["rss_max_kb"] = max(b, res["rss_max_kb"] or 0)
        elif tipo == "X":
            res["perdidos"] = a
        elif tipo == "E":
            res["errores"] += 1
    return capas, res


def leer(ruta):
    with open(ruta, newline="") as f:
        for r in csv.DictReader(f):
            if None not in r.values() and r["b"] != "":
                yield int(r["us"]), r["tipo"], int(r["a"]), int(r["b"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("registro")
    capas, res = analizar(leer(p.parse_args().registro))
    for i, c in enumerate(capas, 1):
        print(f"imagen {i}: {c['bytes'] / 1024:.0f} KiB, preparada en {c['envio']:.1f} ms, "
              f"luz {c['luz_ms']:.1f} ms en {c['encendidos']} encendido(s)")
    luz = [c["luz_ms"] for c in capas if c["luz_ms"]]
    if len(luz) > 1:
        print(f"luz: media {statistics.mean(luz):.1f} ms, variación {statistics.stdev(luz):.2f} ms")
    for k, v in res.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
