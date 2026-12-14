import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from cierre_caja import ControlCaja
from gestor_ventas import ErrorCampo, ErrorDatos, GestorVentas
from restauracion import leer_respaldo


class CierreCajaTest(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.ruta = Path(carpeta.name)
        self.tienda = GestorVentas(self.ruta / "ventas.sqlite3")
        self.control = ControlCaja(self.tienda)
        self.hoy = date.today()

    def test_separa_medios_de_pago_y_guarda_el_cierre_original(self):
        self.control.guardar_base(self.hoy, "10000")
        self.control.registrar_movimiento(self.hoy, "Entrada", "3000", "Cambio traído de bodega")
        self.control.registrar_movimiento(self.hoy, "Salida", "2000", "Pago a proveedor")
        lote = self.tienda.registrar_lote([("Pan", 1000, 2), ("Leche", 3500, 1)], metodo_pago="Efectivo", recibido="6000")
        transferencia = self.tienda.registrar_venta("Café", "4000", 1, metodo_pago="Transferencia")
        tarjeta = self.tienda.registrar_venta("Galletas", "3000", 1, metodo_pago="Tarjeta")
        anterior = self.tienda.registrar_venta("Fruta", "1000", 1)
        self.tienda.registrar_lote([("Día anterior", "1000", 1)], fecha=datetime(2020, 1, 1), metodo_pago="Efectivo")
        resumen, movimientos, cierres = self.control.consultar(self.hoy)

        self.assertEqual((resumen.efectivo, resumen.transferencia, resumen.tarjeta, resumen.sin_registrar), (550000, 400000, 300000, 100000))
        self.assertEqual((resumen.esperado, resumen.ventas, resumen.operaciones), (1650000, 1350000, 4))
        self.assertEqual([m.monto for m in movimientos], [-200000, 300000])
        self.assertFalse(cierres)
        cierre = self.control.cerrar(self.hoy, "16000", resumen)
        self.assertEqual(cierre.diferencia, -50000)
        self.assertEqual(self.control.consultar(self.hoy)[2], [cierre])
        self.assertIn("Cambio entregado · $ 500,00", self.tienda.comprobante_operacion(lote[1]))
        self.assertIn("Pan", self.tienda.comprobante_operacion(lote[1]))
        with self.assertRaisesRegex(ErrorDatos, "Ya hay un cierre"):
            self.control.cerrar(self.hoy, "16000", resumen)

        self.tienda.eliminar_venta(tarjeta.id)
        self.tienda.anular_venta(transferencia.id, "Pedido cancelado")
        self.assertIsNone(self.tienda.obtener_venta(anterior.id).metodo_pago)
        actualizado, _, cierres = self.control.consultar(self.hoy)
        self.assertEqual(actualizado.ventas, 650000)
        self.assertEqual(actualizado.esperado, 1650000)
        self.assertEqual(cierres[0].resumen, resumen)
        with self.assertRaisesRegex(ErrorDatos, "caja cambió"):
            self.control.cerrar(self.hoy, "16500", resumen)

    def test_valida_pago_y_descarta_el_lote_si_falla_su_registro(self):
        with self.assertRaisesRegex(ErrorCampo, "menor que el total"):
            self.tienda.registrar_venta("Pan", 1600, 1, metodo_pago="Efectivo", recibido="1500")
        with self.assertRaises(ErrorCampo):
            self.tienda.registrar_venta("Pan", 1600, 1, metodo_pago="Bitcoin")
        self.assertFalse(self.tienda.consultar())
        with closing(sqlite3.connect(self.tienda.archivo)) as conexion:
            conexion.executescript("""
                CREATE TRIGGER impedir_pago BEFORE INSERT ON pagos_venta
                BEGIN SELECT RAISE(ABORT, 'Prueba de fallo al insertar pago'); END;
            """)
        with self.assertRaises(ErrorDatos):
            self.tienda.registrar_lote([("Pan", 1600, 1), ("Leche", 1400, 1)], metodo_pago="Efectivo")
        self.assertFalse(self.tienda.consultar())
        with self.assertRaises(ErrorCampo):
            self.control.registrar_movimiento(self.hoy, "Entrada", "0", "Movimiento vacío")
        with self.assertRaises(ErrorCampo):
            self.control.guardar_base(self.hoy, "-1000")
        self.control.guardar_base(self.hoy, "0,00")
        self.assertEqual(self.control.consultar(self.hoy)[0].base, 0)

    def test_pago_corregido_reclasifica_una_operacion_y_queda_en_el_respaldo(self):
        ventas = self.tienda.registrar_lote([("Pan", 1000, 1), ("Leche", 1800, 1)], metodo_pago="Tarjeta")
        numero = ventas[0].id
        _, anterior, _ = self.tienda.consultar_pago(numero)
        esperado = (280000, anterior)
        self.tienda.corregir_pago(numero, "Efectivo", "3000", "El cliente pagó en efectivo", esperado=esperado)
        lineas, pago, cambios = self.tienda.consultar_pago(numero)
        self.assertEqual([linea.metodo_pago for linea in lineas], ["Efectivo"] * 2)
        self.assertEqual(pago, ("Efectivo", 300000, 20000))
        self.assertEqual(len(cambios), 1)
        with self.assertRaisesRegex(ErrorDatos, "operación cambió"):
            self.tienda.corregir_pago(numero, "Transferencia", "", "Medio equivocado", esperado=esperado)
        self.control.guardar_base(self.hoy, "1000")
        self.control.registrar_movimiento(self.hoy, "Salida", "800", "Gasto de caja")
        resumen, movimientos, _ = self.control.consultar(self.hoy)
        self.assertEqual((resumen.efectivo, resumen.tarjeta, resumen.esperado), (280000, 0, 300000))
        cierre = self.control.cerrar(self.hoy, "3000", resumen)

        archivo = self.ruta / "respaldo.sqlite3"
        self.tienda.respaldar(archivo)
        nueva = GestorVentas(self.ruta / "nueva.sqlite3")
        nueva.restaurar_respaldo(leer_respaldo(archivo, nueva.archivo))
        self.assertEqual(nueva.consultar_pago(numero), (lineas, pago, cambios))
        self.assertEqual(ControlCaja(nueva).consultar(self.hoy), (resumen, movimientos, [cierre]))
