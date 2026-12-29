import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from imagen_lcd import codificar
from test_resina import (Paso, Rect, Zona, capas_de_prueba, comprobar, crear_zonas, dibujar,
                         imagen_del_paso, planificar, simular)

W, H = 40, 10


def zonas_mini(*ms):
    a = W // len(ms)
    return [Zona(Rect(i * a, 0, (i + 1) * a, H), t) for i, t in enumerate(ms)]


def capa_mini(n):
    a = W // n
    return dibujar([Rect(i * a + 2, 2, (i + 1) * a - 2, 8) for i in range(n)], ancho=W, alto=H)


class Planificacion(unittest.TestCase):
    def test_pasos(self):
        self.assertEqual(planificar(zonas_mini(2000, 1500, 2500)),
                         [Paso(1500, (0, 1, 2)), Paso(500, (0, 2)), Paso(500, (2,))])

    def test_tiempos_repetidos_no_anaden_pasos(self):
        self.assertEqual(planificar(zonas_mini(2000, 2000)), [Paso(2000, (0, 1))])

    def test_limites(self):
        for malo in ([], [2000] * 9, [100], [60000], [2000, 2010]):
            with self.assertRaises(ValueError):
                crear_zonas(malo)

    def test_zonas_cubren_la_pantalla_sin_solaparse(self):
        for n in range(1, 9):
            z = crear_zonas([1000 + 100 * i for i in range(n)])
            self.assertEqual(len(z), n)
            self.assertTrue(all(a.area.x1 <= b.area.x0 or a.area.y1 <= b.area.y0
                                for i, a in enumerate(z) for b in z[i + 1:]))


class Simulacion(unittest.TestCase):
    def test_dosis_correcta(self):
        z = zonas_mini(2000, 1500, 2500, 1500)
        pasos, datos = simular(capa_mini(4), z, W, H)
        self.assertEqual((len(pasos), len(datos)), (3, 3))

    def test_conserva_los_grises(self):
        capa = [(0, 5), (60, 10), (0, W * H - 15)]
        simular(capa, zonas_mini(2000, 1500), W, H)

    def test_detecta_zona_que_no_se_apaga(self):
        z, capa = zonas_mini(1500, 2000), capa_mini(2)
        pasos = planificar(z)
        completa = codificar(capa, W)
        with self.assertRaisesRegex(ValueError, "dosis incorrecta"):
            comprobar(capa, z, pasos, [completa, completa], W, H)

    def test_detecta_duracion_equivocada(self):
        z, capa = zonas_mini(1500, 2000), capa_mini(2)
        pasos = planificar(z)
        datos = [codificar(imagen_del_paso(capa, z, p, W, H), W) for p in pasos]
        with self.assertRaisesRegex(ValueError, "dosis incorrecta"):
            comprobar(capa, z, [pasos[0], Paso(499, pasos[1].activas)], datos, W, H)

    def test_rechaza_dibujo_fuera_de_zona(self):
        z = [Zona(Rect(0, 0, 10, H), 1000)]
        with self.assertRaisesRegex(ValueError, "fuera de las zonas"):
            simular(capa_mini(2), z, W, H)

    def test_rechaza_zonas_solapadas(self):
        z = [Zona(Rect(0, 0, 25, H), 1000), Zona(Rect(20, 0, W, H), 1500)]
        with self.assertRaisesRegex(ValueError, "solapan"):
            simular(capa_mini(2), z, W, H)

    def test_pieza_real_con_ocho_zonas(self):
        z = crear_zonas([1600 + 200 * i for i in range(8)])
        for capa in capas_de_prueba(z).values():
            pasos, _ = simular(capa, z)
            self.assertEqual(sum(p.ms for p in pasos), 3000)


if __name__ == "__main__":
    unittest.main()
