from contextlib import closing
from datetime import date, datetime, time
from unicodedata import combining, normalize
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from gestor_ventas import ErrorDatos, preparar_venta

CABECERAS = {
    "fecha": {"fecha", "fecha de venta"},
    "producto": {"producto", "nombre del producto"},
    "precio": {"precio", "precio unitario"},
    "cantidad": {"cantidad", "unidades"},
}


def _nombre_columna(texto):
    clave = " ".join(str(texto or "").casefold().replace("_", " ").split())
    return "".join(caracter for caracter in normalize("NFKD", clave) if not combining(caracter))


def _fecha_excel(valor):
    if isinstance(valor, datetime):
        return valor
    if isinstance(valor, date):
        return datetime.combine(valor, time.min)
    if isinstance(valor, str):
        texto = valor.strip()
        try:
            fecha = datetime.fromisoformat(texto)
            if fecha.tzinfo is None:
                return fecha
        except ValueError:
            pass
        for formato in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
            try:
                return datetime.strptime(texto, formato)
            except ValueError:
                continue
    raise ValueError("Usa una fecha de Excel o el formato día/mes/año.")


def _leer_hoja(hoja):
    filas = enumerate(hoja.iter_rows(), start=1)
    encabezado = next((fila for _, fila in filas if any(celda.value is not None for celda in fila)), ())
    nombres = [_nombre_columna(celda.value) for celda in encabezado]
    columnas = {}
    for campo, aliases in CABECERAS.items():
        posiciones = [i for i, nombre in enumerate(nombres) if nombre in aliases]
        if len(posiciones) != 1:
            raise ErrorDatos("La primera fila debe tener Fecha, Producto, Precio unitario y Cantidad. Cada encabezado debe aparecer una sola vez.")
        columnas[campo] = posiciones[0]

    ventas = []
    errores = []
    for numero, fila in filas:
        if not any(celda.value is not None for celda in fila):
            continue

        try:
            campos = {campo: fila[posicion] for campo, posicion in columnas.items() if posicion < len(fila)}
            if len(campos) != len(columnas) or any(celda.value is None for celda in campos.values()):
                raise ValueError("Completa fecha, producto, precio y cantidad.")
            if any(celda.data_type in ("f", "e") for celda in campos.values()):
                raise ValueError("Usa valores en lugar de fórmulas o celdas con errores.")

            fecha = _fecha_excel(campos["fecha"].value)
            producto = campos["producto"].value
            precio = campos["precio"].value
            cantidad = campos["cantidad"].value
            if isinstance(cantidad, float) and cantidad.is_integer():
                cantidad = int(cantidad)
            ventas.append(preparar_venta(fecha, producto, precio, cantidad))
        except ValueError as error:
            errores.append(f"Fila {numero} · {error}")
            if len(errores) == 5:
                break

    if errores:
        raise ErrorDatos("Corrige estas filas antes de importar.\n\n" + "\n".join(errores))
    if not ventas:
        raise ErrorDatos("La hoja no contiene ventas.")
    return ventas


def leer_ventas_excel(archivo):
    try:
        with closing(load_workbook(archivo, read_only=True, keep_links=False)) as libro:
            if not libro.worksheets:
                raise ErrorDatos("El archivo no contiene hojas de cálculo.")
            hoja = next((hoja for hoja in libro.worksheets if hoja.title.casefold() == "ventas"), libro.worksheets[0])
            return _leer_hoja(hoja)
    except (OSError, BadZipFile, InvalidFileException, ParseError, DefusedXmlException, KeyError, ValueError) as error:
        raise ErrorDatos("No se pudo abrir el archivo. Guarda una copia válida en formato .xlsx.") from error
