import io
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rich.console import Console

import main
from gestor_ventas import (
    ErrorCampo, ErrorDatos, GestorVentas, avisos_venta, cantidad_entera, comprobante_venta,
    nombre_producto, precio_en_centavos, preparar_venta, total_en_centavos,
)


class ValidacionVentasTest(unittest.TestCase):
    def test_nombre_textual_admite_presentaciones_y_caracteres_unicode(self):
        self.assertEqual(nombre_producto("  Café   500 g  "), "Café 500 g")
        self.assertEqual(nombre_producto("7UP"), "7UP")
        self.assertEqual(nombre_producto("緑茶 500 ml"), "緑茶 500 ml")
        for entrada in ("", "21", "123-45", "😀", "Pan\0", 123, None):
            with self.subTest(entrada=entrada), self.assertRaises(ErrorCampo) as error:
                nombre_producto(entrada)
            self.assertEqual(error.exception.campo, "producto")

    def test_precio_local_y_calculo_exacto(self):
        for entrada, esperado in (("12.500,25", 1250025), ("12500.25", 1250025), ("0,10", 10), ("$ 500", None)):
            with self.subTest(entrada=entrada):
                if esperado is None:
                    with self.assertRaises(ErrorCampo):
                        precio_en_centavos(entrada)
                else:
                    self.assertEqual(precio_en_centavos(entrada), esperado)
        self.assertEqual(total_en_centavos("0,10", "3"), 30)

    def test_rechaza_entradas_numericas_incorrectas(self):
        for entrada in ("", "doce", "0", "-5", "NaN", "Infinity", "1e3", "1,2,3", "1,234", "999999999999999999999999"):
            with self.subTest(entrada=entrada), self.assertRaises(ErrorCampo) as error:
                precio_en_centavos(entrada)
            self.assertEqual(error.exception.campo, "precio")
        for entrada in ("", "miles", "0", "-6", "2,5", "2.0", "1.000", "1e3", "999999999999999999999999"):
            with self.subTest(entrada=entrada), self.assertRaises(ErrorCampo) as error:
                cantidad_entera(entrada)
            self.assertEqual(error.exception.campo, "cantidad")
        with self.assertRaises(ErrorCampo) as error:
            total_en_centavos("1000000000000", "1000000000000")
        self.assertEqual(error.exception.campo, "cantidad")

    def test_montos_inusuales_solicitan_revision_sin_imponer_tope_comercial(self):
        self.assertEqual(avisos_venta(5000, 99, 4500), [])
        self.assertEqual(avisos_venta(5000, 100)[0][0], "cantidad")
        self.assertEqual(avisos_venta(5000, 1, 10000)[0][0], "precio")
        self.assertEqual(avisos_venta(5000, 1, 2500)[0][0], "precio")
        self.assertEqual(avisos_venta(500_000_000, 1)[0][0], "precio")
        self.assertEqual(avisos_venta(499_999_999, 1), [])


class HistorialVentasTest(unittest.TestCase):
    def setUp(self):
        temporal = TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.archivo = Path(temporal.name) / "ventas.sqlite3"
        self.tienda = GestorVentas(self.archivo)

    def test_entrada_invalida_nunca_se_escribe_y_los_ids_son_estables(self):
        with self.assertRaises(ErrorCampo):
            self.tienda.registrar_venta("21", "500", "1")
        self.assertEqual(self.tienda.consultar(), [])
        primera = self.tienda.registrar_venta("Arroz 500 g", "2200", "2")
        segunda = self.tienda.registrar_venta("Pan", "800", "1")
        self.assertNotEqual(primera.id, segunda.id)
        self.assertEqual(self.tienda.obtener_venta(primera.id), primera)

    def test_una_base_v1_se_actualiza_sin_perder_registros_anteriores(self):
        antigua = self.archivo.with_name("base-anterior.sqlite3")
        with closing(sqlite3.connect(antigua)) as conexion, conexion:
            conexion.execute(
                "CREATE TABLE ventas (id INTEGER PRIMARY KEY, fecha TEXT, producto TEXT, "
                "precio_centavos INTEGER, cantidad INTEGER, total_centavos INTEGER)"
            )
            conexion.execute("INSERT INTO ventas VALUES (12, '2026-12-10 10:40:00', '21', 50000, 2, 100000)")
        tienda = GestorVentas(antigua)
        venta = tienda.obtener_venta(12)
        self.assertEqual((venta.producto, venta.total_centavos), ("21", 100000))
        self.assertIsNone(venta.anulada_en)
        tienda.anular_venta(12, "Pedido duplicado")
        self.assertIsNotNone(GestorVentas(antigua).obtener_venta(12).anulada_en)

    def test_anulacion_auditable_y_excluida_de_totales_y_sugerencias(self):
        primera = self.tienda.registrar_venta("Café", "3000", "1")
        reciente = self.tienda.registrar_venta("CAFE", "4500", "2")
        self.assertEqual(self.tienda.precios_recientes()["cafe"][1], 450000)
        with self.assertRaises(ErrorCampo):
            self.tienda.anular_venta(reciente.id, "123")
        self.tienda.anular_venta(reciente.id, "Cantidad equivocada")
        anulada = self.tienda.obtener_venta(reciente.id)
        self.assertEqual(anulada.total_centavos, reciente.total_centavos)
        self.assertEqual(anulada.motivo_anulacion, "Cantidad equivocada")
        self.assertIn("Anulada", comprobante_venta(anulada))
        self.assertIn(f"Venta #{anulada.id}", comprobante_venta(anulada))
        hoy = date.today()
        self.assertEqual(self.tienda.consultar(hoy, hoy, solo_vigentes=True), [primera])
        self.assertEqual(len(self.tienda.consultar(hoy, hoy)), 2)
        self.assertEqual(self.tienda.precios_recientes()["cafe"], ("Café", 300000))

    def test_dos_ventanas_solo_pueden_anular_una_vez(self):
        venta = self.tienda.registrar_venta("Pan", "800", "1")

        def anular(motivo):
            try:
                GestorVentas(self.archivo).anular_venta(venta.id, motivo)
                return motivo
            except ErrorDatos:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(anular, ("Duplicada", "Producto equivocado")))
        motivos = [motivo for motivo in resultados if motivo]
        self.assertEqual(len(motivos), 1)
        self.assertEqual(self.tienda.obtener_venta(venta.id).motivo_anulacion, motivos[0])
        self.assertEqual(self.tienda.consultar(solo_vigentes=True), [])

    def test_papelera_oculta_venta_de_historial_totales_y_precios_hasta_restaurarla(self):
        anterior = self.tienda.registrar_venta("Café", "5000", "1")
        reciente = self.tienda.registrar_venta("Café", "7000", "2")
        self.tienda.eliminar_venta(reciente.id)

        reabierta = GestorVentas(self.archivo)
        self.assertEqual(reabierta.consultar(), [anterior])
        self.assertEqual(reabierta.consultar(solo_vigentes=True), [anterior])
        self.assertEqual(reabierta.precios_recientes()["cafe"][1], 500000)
        eliminada, = reabierta.consultar(en_papelera=True)
        self.assertEqual(eliminada.id, reciente.id)
        self.assertEqual(eliminada.total_centavos, reciente.total_centavos)
        self.assertEqual(eliminada.estado, "En papelera")
        with self.assertRaises(ErrorDatos):
            reabierta.eliminar_venta(reciente.id)
        with self.assertRaises(ErrorDatos):
            reabierta.anular_venta(reciente.id, "Cantidad equivocada")

        reabierta.restaurar_venta(reciente.id)
        self.assertEqual(reabierta.consultar(en_papelera=True), [])
        self.assertEqual(reabierta.consultar(solo_vigentes=True), [reciente, anterior])
        self.assertEqual(reabierta.precios_recientes()["cafe"][1], 700000)
        with self.assertRaises(ErrorDatos):
            reabierta.restaurar_venta(reciente.id)

    def test_papelera_filtra_por_fecha_de_eliminacion_y_restaura_anuladas_como_anuladas(self):
        fecha_venta = datetime(2023, 1, 15, 10, 30)
        self.assertTrue(self.tienda.importar_ventas([preparar_venta(fecha_venta, "Arroz", "1000", "1")]))
        anterior, = self.tienda.consultar()
        self.tienda.anular_venta(anterior.id, "Venta de prueba")
        self.tienda.eliminar_venta(anterior.id)

        hoy = date.today()
        eliminada, = self.tienda.consultar(hoy, hoy, en_papelera=True)
        self.assertEqual(eliminada.fecha, anterior.fecha)
        self.assertEqual(eliminada.motivo_anulacion, "Venta de prueba")
        self.assertEqual(self.tienda.consultar(fecha_venta.date(), fecha_venta.date(), en_papelera=True), [])
        self.tienda.restaurar_venta(anterior.id)
        recuperada, = self.tienda.consultar()
        self.assertEqual(recuperada.estado, "Anulada")
        self.assertEqual(recuperada.motivo_anulacion, "Venta de prueba")
        self.assertEqual(self.tienda.consultar(solo_vigentes=True), [])

    def test_corregir_preserva_id_y_fecha_y_registra_valores_anteriores_y_nuevos(self):
        original = self.tienda.registrar_venta("Café", "3000", "1")
        self.tienda.corregir_venta(original, "Café 500 g", "3200", "2", "Cantidad y presentación incorrectas")
        reabierta = GestorVentas(self.archivo)
        actual = reabierta.obtener_venta(original.id)
        self.assertEqual((actual.id, actual.fecha), (original.id, original.fecha))
        self.assertEqual((actual.producto, actual.total_centavos), ("Café 500 g", 640000))
        self.assertEqual(reabierta.consultar(solo_vigentes=True), [actual])
        self.assertEqual(reabierta.precios_recientes()["cafe 500 g"], ("Café 500 g", 320000))
        cambio, = reabierta.consultar_correcciones(original.id)
        self.assertEqual(cambio.motivo, "Cantidad y presentación incorrectas")
        self.assertEqual((cambio.anterior.producto, cambio.anterior.total_centavos), ("Café", 300000))
        self.assertEqual((cambio.nueva.cantidad, cambio.nueva.total_centavos), (2, 640000))

    def test_una_correccion_antigua_no_puede_sobrescribir_otra_ni_eliminar_la_venta_actualizada(self):
        original = self.tienda.registrar_venta("Pan", "800", "1")
        otra_ventana = GestorVentas(self.archivo)
        otra_ventana.corregir_venta(original, "Pan", "900", "1", "Precio equivocado")

        with self.assertRaises(ErrorDatos):
            self.tienda.corregir_venta(original, "Pan", "1200", "1", "Otro precio")
        with self.assertRaises(ErrorDatos):
            self.tienda.eliminar_venta(original.id, esperada=original)
        actual = self.tienda.obtener_venta(original.id)
        self.assertEqual(actual.total_centavos, 90000)
        self.assertEqual(len(self.tienda.consultar_correcciones(original.id)), 1)
        self.tienda.anular_venta(actual.id, "Venta duplicada")
        with self.assertRaises(ErrorDatos):
            self.tienda.corregir_venta(self.tienda.obtener_venta(actual.id), "Pan", "1200", "1", "Cambio")

    def test_si_falla_el_registro_de_cambios_se_revierte_la_correccion(self):
        original = self.tienda.registrar_venta("Pan", "800", "1")
        with closing(sqlite3.connect(self.archivo)) as conexion, conexion:
            conexion.execute(
                "CREATE TRIGGER error_controlado BEFORE INSERT ON correcciones_venta "
                "BEGIN SELECT RAISE(ABORT, 'falla de prueba'); END"
            )

        with self.assertRaises(ErrorDatos):
            self.tienda.corregir_venta(original, "Pan", "900", "1", "Precio equivocado")
        self.assertEqual(self.tienda.obtener_venta(original.id), original)
        self.assertEqual(self.tienda.consultar_correcciones(original.id), [])

    def test_compatibilidad_con_registros_preparados_antes_del_control_manual(self):
        venta = preparar_venta(datetime.now(), "21", "500", "1")
        self.assertTrue(self.tienda.importar_ventas([venta]))
        self.assertFalse(self.tienda.importar_ventas([venta]))
        self.assertEqual(self.tienda.consultar()[0].producto, "21")

    def test_consola_pide_de_nuevo_solo_el_campo_incorrecto(self):
        salida = io.StringIO()
        with patch.object(main, "consola", Console(file=salida)), patch.object(
            main.Prompt, "ask", side_effect=["21", "Pan", "caro", "800", "2,5", "2"]
        ) as pedir:
            main.registrar(self.tienda)
        preguntas = [llamada.args[0] for llamada in pedir.call_args_list]
        self.assertEqual(preguntas, ["Producto", "Producto", "Precio unitario", "Precio unitario", "Cantidad", "Cantidad"])
        self.assertEqual(self.tienda.consultar()[0].total_centavos, 160000)


if __name__ == "__main__":
    unittest.main()
