import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook

from gestor_ventas import ErrorDatos, GestorVentas
from inventario import IndiceInventario, RUTA_INVENTARIO, TARIFA_CONFIRMADA, leer_inventario, precio_para_caja


class InventarioTest(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.carpeta = Path(temporal.name)
        self.archivo = self.carpeta / "Inventario.xlsx"
        self.tienda = GestorVentas(self.carpeta / "ventas.sqlite3")

    def guardar_excel(self, noche=3500):
        libro = Workbook()
        libro.active.title = "Portada"
        libro.active.append(["Lista de inventario"])
        hoja = libro.create_sheet("Inventario")
        for fila in (
            ["SIX", "Producto", "Cantidad", "Precio venta", "Noche"],
            [50000, "Cerveza", 12, 3000, noche],
            [50000, "Agua", None, 2000, None],
            [50000, "Agua", 0, 2500, 0],
            [50000, "Gaseosa", 3, 2500.25, "=B2"],
            [50000, "Café", 7, None, -3000],
            [50000, "Pan", 9, 1000, "sin confirmar"],
        ):
            hoja.append(fila)
        libro.save(self.archivo)
        libro.close()

    def test_lee_existencias_y_precios_sin_modificar_excel(self):
        self.guardar_excel()
        huella = hashlib.sha256(self.archivo.read_bytes()).digest()
        catalogo = leer_inventario(self.archivo)
        self.assertEqual(catalogo.hoja, "Inventario")
        self.assertEqual(len(catalogo.productos), 6)
        cerveza, agua, agua_cero, gaseosa, cafe, pan = catalogo.productos
        self.assertEqual((cerveza.cantidad, cerveza.dia, cerveza.noche), (12, 300000, 350000))
        self.assertIsNone(agua.cantidad)
        self.assertEqual(agua_cero.cantidad, 0)
        self.assertNotEqual(agua.fila, agua_cero.fila)
        self.assertEqual(gaseosa.dia, 250025)
        self.assertTrue(gaseosa.noche_invalida)
        self.assertIsNone(cafe.dia)
        self.assertTrue(pan.noche_invalida)
        self.assertEqual(hashlib.sha256(self.archivo.read_bytes()).digest(), huella)

    def test_busqueda_por_palabras_y_filtros_de_existencias(self):
        self.guardar_excel()
        productos = leer_inventario(self.archivo).productos
        indice = IndiceInventario(productos)
        self.assertEqual(indice.filtrar("  CAFE ", "Todas"), [productos[4].fila])
        self.assertEqual(indice.filtrar("veza cer", "Todas"), [productos[0].fila])
        self.assertEqual(indice.filtrar("AGUA", "Todas"), [p.fila for p in productos[1:3]])
        self.assertEqual(indice.filtrar("agua", "Agotadas"), [productos[2].fila])
        self.assertEqual(indice.filtrar("agua", "Sin dato"), [productos[1].fila])
        self.assertEqual(indice.filtrar("agua", "Todas", {productos[2].fila}), [productos[2].fila])
        self.assertIn(f"fila {productos[2].fila}", indice.nombres[productos[2].fila])

    def test_lee_columnas_desplazadas_y_omite_el_area_auxiliar(self):
        libro = Workbook()
        hoja = libro.active
        hoja["G3"], hoja["F3"], hoja["J3"], hoja["D3"] = "Precio venta", "Cantidad", "Noche", "Producto"
        hoja["G7"], hoja["F7"], hoja["J7"], hoja["D7"] = 2500, 4, 3000, "Café molido"
        hoja["XFD7"] = "dato auxiliar"
        hoja["A9"] = "texto posterior fuera del catálogo"
        libro.save(self.archivo)
        libro.close()
        producto, = leer_inventario(self.archivo).productos
        self.assertEqual((producto.fila, producto.nombre, producto.cantidad, producto.dia, producto.noche),
                         (7, "Café molido", 4, 250000, 300000))

    def test_cambio_de_horario_y_aprobacion_por_precio(self):
        self.guardar_excel()
        cerveza, agua, agua_cero, gaseosa, cafe, _ = leer_inventario(self.archivo).productos
        temprano = datetime(2026, 12, 14, 8, 59, 59)
        apertura = datetime(2026, 12, 14, 9)
        tarde = datetime(2026, 12, 14, 20, 59, 59)
        cierre = datetime(2026, 12, 14, 21)
        self.assertEqual(cerveza.precio_vigente(apertura, ()), 300000)
        self.assertEqual(cerveza.precio_vigente(tarde, ()), 300000)
        for hora in (temprano, cierre):
            with self.assertRaisesRegex(ErrorDatos, "Confirma"):
                cerveza.precio_vigente(hora, ())
            self.assertEqual(cerveza.precio_vigente(hora, {cerveza.aprobacion}), 350000)
            self.assertEqual(agua.precio_vigente(hora, ()), 200000)
            self.assertEqual(agua_cero.precio_vigente(hora, ()), 250000)
            with self.assertRaisesRegex(ErrorDatos, "Corrige"):
                gaseosa.precio_vigente(hora, ())
        with self.assertRaisesRegex(ErrorDatos, "precio diurno"):
            cafe.precio_vigente(apertura, ())
        self.tienda.configurar_inventario(RUTA_INVENTARIO, str(self.archivo), reemplazar=True)
        self.tienda.configurar_inventario(TARIFA_CONFIRMADA, cerveza.aprobacion)
        reabierta = GestorVentas(self.tienda.archivo)
        aprobadas = reabierta.leer_configuracion(TARIFA_CONFIRMADA)
        self.assertEqual(reabierta.leer_configuracion(RUTA_INVENTARIO), {str(self.archivo)})
        self.assertEqual(cerveza.precio_vigente(cierre, aprobadas), 350000)
        self.guardar_excel(noche=3600)
        cerveza_nueva = leer_inventario(self.archivo).productos[0]
        with self.assertRaisesRegex(ErrorDatos, "Confirma"):
            cerveza_nueva.precio_vigente(cierre, aprobadas)
        self.tienda.configurar_inventario(TARIFA_CONFIRMADA, cerveza.aprobacion, eliminar=True)
        self.assertFalse(reabierta.leer_configuracion(TARIFA_CONFIRMADA))

    def test_caja_registra_en_una_operacion_y_revierte_si_falla_una_linea(self):
        hora = datetime(2026, 12, 14, 21)
        self.guardar_excel()
        productos = leer_inventario(self.archivo).productos[:2]
        precios = [precio_para_caja(p.precio_vigente(hora, {p.aprobacion})) for p in productos]
        lineas = [(p.nombre, precio, 2) for p, precio in zip(productos, precios)]
        ventas = self.tienda.registrar_lote(lineas, fecha=hora)
        self.assertEqual([v.lote_id for v in ventas], [ventas[0].id] * 2)
        self.assertEqual(sum(v.total_centavos for v in self.tienda.consultar()), 1_100_000)
        with closing(sqlite3.connect(self.tienda.archivo)) as conexion:
            conexion.executescript("""
                CREATE TRIGGER bloquear_agua BEFORE INSERT ON ventas WHEN NEW.producto = 'Agua'
                BEGIN SELECT RAISE(ABORT, 'Prueba de reversión'); END;
            """)
        with self.assertRaises(ErrorDatos):
            self.tienda.registrar_lote(lineas, fecha=hora)
        self.assertEqual(self.tienda.consultar(), list(reversed(ventas)))
