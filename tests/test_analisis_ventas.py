from dataclasses import replace
from datetime import date, timedelta
from fractions import Fraction
import unittest

from analisis_ventas import estimar_reposicion, mas_vendidos
from gestor_ventas import Venta
from inventario import ProductoInventario


class AnalisisVentasTest(unittest.TestCase):
    hoy = date(2026, 12, 14)

    def venta(self, nombre, unidades, antiguedad, precio=100000):
        fecha = (self.hoy - timedelta(days=antiguedad)).isoformat() + " 10:00:00"
        return Venta(fecha, nombre, precio, unidades, precio * unidades)

    @staticmethod
    def producto(fila, nombre, existencias):
        return ProductoInventario(fila, nombre, existencias, 100000, None, False, str(fila))

    def test_ranking_agrupa_nombres_y_ignora_ventas_inactivas(self):
        ventas = [self.venta("Café", 4, 3), self.venta("CAFE", 3, 1), self.venta("Leche", 7, 1, 200000),
                  replace(self.venta("Pan", 50, 1), anulada_en="2026-12-13 10:42:00"),
                  replace(self.venta("Agua", 40, 1), eliminada_en="2026-12-13 10:42:00")]
        ordenados = mas_vendidos(ventas)
        self.assertEqual([(p.nombre, p.unidades, p.importe) for p in ordenados],
                         [("Leche", 7, 1400000), ("Café", 7, 700000)])

    def test_calcula_ritmos_con_dias_completos_y_distingue_alertas(self):
        ventas = [self.venta(nombre, unidades, dias) for nombre, unidades in (("Pan", 30), ("Agua", 10), ("Leche", 10))
                  for dias in (30, 15, 1)]
        ventas.extend((self.venta("Pan", 300, 0), self.venta("Pan", 300, 31), self.venta("Pan", 300, -1),
                       replace(self.venta("Pan", 300, 9), anulada_en="2026-12-05 11:30:00"),
                       replace(self.venta("Agua", 300, 9), eliminada_en="2026-12-05 11:30:00")))
        productos = [self.producto(2, "Pan", 9), self.producto(3, "Agua", 7), self.producto(4, "Leche", 8),
                     self.producto(5, "Arroz", 0), self.producto(6, "Jabón", 5), self.producto(7, "Sal", None)]
        proyecciones, dias = estimar_reposicion(productos, ventas, self.hoy)
        self.assertEqual(dias, 30)
        datos = {p.nombre: p for p in proyecciones}
        self.assertEqual((datos["Pan"].unidades_por_dia, datos["Pan"].dias_restantes, datos["Pan"].estado),
                         (Fraction(3), Fraction(3), "Hasta 3 días"))
        self.assertEqual((datos["Agua"].dias_restantes, datos["Agua"].estado), (Fraction(7), "Hasta 7 días"))
        self.assertEqual(datos["Leche"].estado, "Con existencias")
        self.assertEqual([p.estado for p in proyecciones[:4]], ["Agotado", "Hasta 3 días", "Hasta 7 días", "Stock bajo"])
        self.assertIsNone(datos["Jabón"].dias_restantes)
        self.assertEqual(datos["Sal"].estado, "Sin dato de stock")

    def test_no_proyecta_productos_ambiguos_o_con_poco_historial(self):
        productos = [self.producto(12, "Café", 20), self.producto(15, "cafe", 25), self.producto(16, "Dulce", 13),
                     self.producto(17, "Chocolate", 15), self.producto(20, "Jugo", 0)]
        ventas = [self.venta("CAFE", 3, dia) for dia in (7, 4, 2)]
        ventas.extend(self.venta("Dulce", 50, 3) for _ in range(4))
        proyecciones, dias = estimar_reposicion(productos, ventas, self.hoy)
        self.assertEqual(dias, 7)
        datos = {p.fila: p for p in proyecciones}
        self.assertEqual(datos[12].estado, "Nombre duplicado")
        self.assertEqual(datos[15].estado, "Nombre duplicado")
        self.assertIn("fila 15", datos[15].nombre)
        self.assertEqual(datos[16].estado, "Historial insuficiente")
        self.assertEqual(datos[17].estado, "Sin ventas recientes")
        self.assertEqual(datos[20].estado, "Agotado")
        self.assertTrue(all(p.dias_restantes is None for p in proyecciones))
        reciente = [self.venta("Dulce", 12, dia) for dia in (3, 2, 1)]
        proyecciones, dias = estimar_reposicion([productos[2]], reciente, self.hoy)
        self.assertEqual((dias, proyecciones[0].dias_restantes), (3, None))
