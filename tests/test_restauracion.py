import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from gestor_ventas import ErrorDatos, GestorVentas
from inventario import RUTA_INVENTARIO
from restauracion import leer_respaldo


class RestauracionTest(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.carpeta = Path(temporal.name)
        self.tienda = GestorVentas(self.carpeta / "ventas.sqlite3")
        self.respaldo = self.carpeta / "respaldo.sqlite3"

    def test_recupera_historial_completo_y_permite_deshacer(self):
        venta = self.tienda.registrar_venta("Arroz", "2000", "2")
        self.tienda.corregir_venta(venta, "Arroz", "2500", "2", "Precio corregido")
        self.tienda.anular_venta(venta.id, "Cliente canceló")
        self.tienda.eliminar_venta(venta.id)
        lote = self.tienda.registrar_lote([("Pan", 1000, 1), ("Leche", 2000, 1)])
        self.tienda.configurar_inventario(RUTA_INVENTARIO, "original.xlsx", reemplazar=True)
        anteriores = self.tienda.consultar()
        self.tienda.respaldar(self.respaldo)
        copia = leer_respaldo(self.respaldo, self.tienda.archivo)
        self.assertEqual(copia.cantidad, 3)
        reciente = self.tienda.registrar_venta("Huevos", "500", "8")
        self.tienda.configurar_inventario(RUTA_INVENTARIO, "nueva.xlsx", reemplazar=True)
        seguridad = self.tienda.restaurar_respaldo(copia)

        self.assertEqual(self.tienda.consultar(), anteriores)
        self.assertEqual(self.tienda.obtener_venta(lote[1].id).lote_id, lote[0].id)
        self.assertEqual(self.tienda.obtener_venta(venta.id).estado, "En papelera")
        self.assertEqual(self.tienda.obtener_venta(venta.id).motivo_anulacion, "Cliente canceló")
        self.assertEqual(len(self.tienda.consultar_correcciones(venta.id)), 1)
        self.assertEqual(self.tienda.leer_configuracion(RUTA_INVENTARIO), {"original.xlsx"})
        self.assertEqual(seguridad.parent, self.carpeta / "respaldos")
        self.tienda.restaurar_respaldo(leer_respaldo(seguridad, self.tienda.archivo))
        self.assertEqual(self.tienda.obtener_venta(reciente.id), reciente)
        self.assertEqual(self.tienda.leer_configuracion(RUTA_INVENTARIO), {"nueva.xlsx"})

    def test_copia_anterior_sin_tablas_nuevas(self):
        with closing(sqlite3.connect(self.respaldo)) as conexion:
            conexion.executescript("""
                CREATE TABLE ventas (id INTEGER PRIMARY KEY, fecha TEXT, producto TEXT, precio_centavos INTEGER, cantidad INTEGER, total_centavos INTEGER);
                CREATE TABLE configuracion (clave TEXT PRIMARY KEY);
                INSERT INTO ventas VALUES (18, '2021-04-09 09:58:00', 'Arroz', 100000, 2, 200000);
            """)
        self.tienda.restaurar_respaldo(leer_respaldo(self.respaldo, self.tienda.archivo))
        recuperada = self.tienda.obtener_venta(18)
        self.assertEqual(recuperada.total_centavos, 200000)
        self.assertIsNone(recuperada.lote_id)

    def test_archivo_incompatible_y_base_actual_no_se_pueden_restaurar(self):
        with self.assertRaisesRegex(ErrorDatos, "distinta"):
            leer_respaldo(self.tienda.archivo, self.tienda.archivo)
        self.respaldo.write_bytes(b"bad backup")
        with self.assertRaises(ErrorDatos):
            leer_respaldo(self.respaldo, self.tienda.archivo)
        otra = self.carpeta / "otra.sqlite3"
        with closing(sqlite3.connect(otra)) as conexion:
            conexion.execute("CREATE TABLE cuentas (id INTEGER)")
        with self.assertRaisesRegex(ErrorDatos, "tablas"):
            leer_respaldo(otra, self.tienda.archivo)

    def test_falla_de_respaldo_o_insertado_conserva_datos_actuales(self):
        self.tienda.registrar_venta("Pan", 1000, 1)
        self.tienda.respaldar(self.respaldo)
        copia = leer_respaldo(self.respaldo, self.tienda.archivo)
        self.tienda.registrar_venta("Agua", 2000, 1)
        actuales = self.tienda.consultar()
        with patch.object(self.tienda, "respaldar", side_effect=ErrorDatos("No se pudo respaldar")):
            with self.assertRaisesRegex(ErrorDatos, "No se pudo respaldar"):
                self.tienda.restaurar_respaldo(copia)
        self.assertEqual(self.tienda.consultar(), actuales)
        with closing(sqlite3.connect(self.tienda.archivo)) as conexion:
            conexion.executescript("""
                CREATE TRIGGER bloquear_pan BEFORE INSERT ON ventas WHEN NEW.producto = 'Pan'
                BEGIN SELECT RAISE(ABORT, 'Prueba de restauración'); END;
            """)
        with self.assertRaisesRegex(ErrorDatos, "datos actuales se conservaron"):
            self.tienda.restaurar_respaldo(copia)
        self.assertEqual(self.tienda.consultar(), actuales)
