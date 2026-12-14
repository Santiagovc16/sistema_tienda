import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from exportacion_excel import exportar_ventas_excel
from gestor_ventas import Venta


class ExportacionExcelTest(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.destino = Path(carpeta.name) / "ventas.xlsx"
        self.venta = Venta("2026-12-13 15:00:24", "Café 500 g", 1250025, 2, 2500050, id=10)

    def exportar(self, ventas):
        exportar_ventas_excel(self.destino, ventas, periodo="Últimos 7 días", estado="Todas", busqueda="café")

    def test_tabla_editable_con_filtros_fechas_numeros_y_total_vigente(self):
        anulada = replace(self.venta, id=11, anulada_en="2026-12-13 16:30:00", lote_id=10, metodo_pago="Transferencia")
        papelera = replace(self.venta, id=12, eliminada_en="2026-12-13 18:00:03")
        self.exportar([self.venta, anulada, papelera])

        libro = load_workbook(self.destino)
        try:
            hoja = libro["Ventas"]
            self.assertEqual(hoja.freeze_panes, "A9")
            self.assertEqual(hoja.tables["VentasExportadas"].ref, "A8:J11")
            self.assertEqual(hoja.tables["VentasExportadas"].autoFilter.ref, "A8:J11")
            self.assertIn("Últimos 7 días", hoja["A3"].value)
            self.assertIn("café", hoja["A3"].value)
            self.assertEqual([hoja[celda].value for celda in ("A6", "C6", "E6")], [3, 1, 25000.50])
            self.assertEqual(hoja["B9"].value, datetime(2026, 12, 13, 15, 0, 24))
            self.assertEqual([hoja[celda].value for celda in ("D9", "E9", "F9")], [12500.25, 2, 25000.50])
            self.assertEqual([hoja[f"G{fila}"].value for fila in range(9, 12)], ["Vigente", "Anulada", "En papelera"])
            self.assertEqual(hoja["H11"].value, datetime(2026, 12, 13, 18, 0, 3))
            self.assertEqual([hoja[celda].value for celda in ("I9", "I10", "J10")], ["Sin registrar", "Transferencia", 10])
        finally:
            libro.close()

    def test_preserva_texto_de_productos_y_montos_fuera_de_precision(self):
        nombre = '=HYPERLINK("https://example.test")'
        grande = replace(self.venta, producto=nombre, id=1234567890123456, total_centavos=12345678901234561)
        self.exportar([grande])
        libro = load_workbook(self.destino)
        try:
            hoja = libro["Ventas"]
            self.assertEqual(hoja["C9"].value, nombre)
            self.assertEqual(hoja["C9"].data_type, "s")
            self.assertEqual(hoja["A9"].value, "1234567890123456")
            self.assertEqual(hoja["F9"].value, "$ 123.456.789.012.345,61")
            self.assertEqual(hoja["E6"].value, hoja["F9"].value)
        finally:
            libro.close()

    def test_no_reemplaza_un_archivo_existente_si_falla_la_escritura(self):
        self.destino.write_bytes(b"archivo anterior")
        with patch("exportacion_excel.Workbook.save", side_effect=OSError("Disco lleno")):
            with self.assertRaises(OSError):
                self.exportar([self.venta])
        self.assertEqual(self.destino.read_bytes(), b"archivo anterior")
        self.assertEqual(list(self.destino.parent.iterdir()), [self.destino])

    def test_no_exporta_una_lista_vacia_ni_utiliza_la_extension_del_respaldo(self):
        with self.assertRaises(ValueError):
            self.exportar([])
        self.assertFalse(self.destino.exists())

        self.destino = self.destino.with_suffix(".sqlite3")
        self.destino.write_bytes(b"respaldo de prueba")
        with self.assertRaises(ValueError):
            self.exportar([self.venta])
        self.assertEqual(self.destino.read_bytes(), b"respaldo de prueba")
