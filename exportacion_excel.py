import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.table import Table, TableStyleInfo

from gestor_ventas import PAGO_SIN_REGISTRAR, formatear_dinero

FILA_ENCABEZADOS = 8
MAX_FILAS = 1_048_576
MAX_NUMERO_EXACTO = 10**15 - 1
FORMATO_MONEDA = '"$" #,##0.00;"-$" #,##0.00'
FORMATO_FECHA = "dd/mm/yyyy hh:mm:ss"
CARACTERES_INVALIDOS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
ENCABEZADOS = ("Venta", "Fecha de registro", "Producto", "Precio unitario", "Cantidad", "Total", "Estado", "Cambio de estado", "Medio de pago", "Operación")


def _texto(celda, valor):
    limpio = CARACTERES_INVALIDOS.sub(lambda coincidencia: f"\\u{ord(coincidencia[0]):04X}", valor)
    if len(limpio) > 32_767:
        raise ValueError("Hay un texto que supera el límite de Excel. Revisa el nombre del producto o el filtro de búsqueda.")
    celda.value = limpio
    celda.data_type = "s"


def _numero(celda, valor):
    if abs(valor) <= MAX_NUMERO_EXACTO:
        celda.value = valor
    else:
        _texto(celda, str(valor))


def _monto(celda, centavos):
    if abs(centavos) <= MAX_NUMERO_EXACTO:
        celda.value = Decimal(centavos).scaleb(-2)
        celda.number_format = FORMATO_MONEDA
    else:
        _texto(celda, formatear_dinero(centavos))


def _fecha(celda, valor):
    if valor is None:
        return
    fecha = datetime.fromisoformat(valor)
    if fecha.year < 1900:
        _texto(celda, valor)
    else:
        celda.value = fecha.replace(tzinfo=None)
        celda.number_format = FORMATO_FECHA


def exportar_ventas_excel(destino, ventas, *, periodo, estado, busqueda, pago="Todos"):
    """Guarda una copia de consulta sin modificar la base de datos."""
    if not ventas:
        raise ValueError("No hay ventas para exportar con estos filtros.")
    if len(ventas) > MAX_FILAS - FILA_ENCABEZADOS:
        raise ValueError("Hay demasiadas ventas para una hoja de Excel. Selecciona un período más corto.")

    destino = Path(destino)
    if destino.suffix.lower() != ".xlsx":
        raise ValueError("Guarda la exportación con la extensión .xlsx.")
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Ventas"
    hoja.sheet_view.showGridLines = False
    hoja.sheet_properties.tabColor = "163249"
    hoja.freeze_panes = f"A{FILA_ENCABEZADOS + 1}"
    for columna, ancho in zip("ABCDEFGHIJ", (16, 23, 42, 23, 15, 23, 18, 23, 18, 16)):
        hoja.column_dimensions[columna].width = ancho

    hoja["A2"] = "Historial de ventas"
    hoja["A2"].font = Font(name="Arial", color="163249", size=15, bold=True)
    contexto = f"Período · {periodo}    Estado · {estado}"
    if pago != "Todos":
        contexto += f"    Pago · {pago}"
    if busqueda:
        contexto += f"    Búsqueda · {busqueda}"
    _texto(hoja["A3"], contexto)
    hoja["A3"].font = Font(name="Arial", color="485C70", size=10, italic=True)

    vigentes = [venta for venta in ventas if not venta.anulada_en and not venta.eliminada_en]
    for celda, etiqueta in (("A5", "Registros"), ("C5", "Ventas vigentes"), ("E5", "Total vigente al exportar")):
        hoja[celda] = etiqueta
        hoja[celda].font = Font(name="Arial", color="163249", size=10, bold=True)
    _numero(hoja["A6"], len(ventas))
    _numero(hoja["C6"], len(vigentes))
    _monto(hoja["E6"], sum(venta.total_centavos for venta in vigentes))

    for columna, encabezado in enumerate(ENCABEZADOS, 1):
        celda = hoja.cell(FILA_ENCABEZADOS, columna, encabezado)
        celda.alignment = Alignment(horizontal="center", vertical="center")

    for fila, venta in enumerate(ventas, start=FILA_ENCABEZADOS + 1):
        _numero(hoja.cell(fila, 1), venta.id)
        _fecha(hoja.cell(fila, 2), venta.fecha)
        _texto(hoja.cell(fila, 3), venta.producto)
        _monto(hoja.cell(fila, 4), venta.precio_centavos)
        _numero(hoja.cell(fila, 5), venta.cantidad)
        _monto(hoja.cell(fila, 6), venta.total_centavos)
        _texto(hoja.cell(fila, 7), venta.estado)
        _fecha(hoja.cell(fila, 8), venta.eliminada_en or venta.anulada_en)
        _texto(hoja.cell(fila, 9), venta.metodo_pago or PAGO_SIN_REGISTRAR)
        _numero(hoja.cell(fila, 10), venta.lote_id or venta.id)

    tabla = Table(displayName="VentasExportadas", ref=f"A{FILA_ENCABEZADOS}:J{hoja.max_row}")
    tabla.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    hoja.add_table(tabla)

    temporal = None
    try:
        with NamedTemporaryFile(dir=destino.parent, prefix=".ventas-", suffix=".xlsx", delete=False) as archivo:
            temporal = Path(archivo.name)
        libro.save(temporal)
        temporal.replace(destino)
    finally:
        libro.close()
        if temporal is not None:
            temporal.unlink(missing_ok=True)
