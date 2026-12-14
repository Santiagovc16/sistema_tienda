import json
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from gestor_ventas import MAX_SQLITE, ErrorDatos, texto_busqueda

RUTA_INVENTARIO = "inventario:ruta:"
TARIFA_CONFIRMADA = "inventario:noche:"
CABECERAS = {
    "producto": {"producto", "nombre del producto"},
    "cantidad": {"cantidad", "existencia", "existencias"},
    "dia": {"precio venta", "precio de venta", "dia", "precio dia"},
    "noche": {"noche", "precio noche"},
}


@dataclass(frozen=True)
class ProductoInventario:
    fila: int
    nombre: str
    cantidad: int | None
    dia: int | None
    noche: int | None
    noche_invalida: bool
    aprobacion: str

    def precio_vigente(self, momento, aprobadas):
        if self.dia is None:
            raise ErrorDatos("Este producto requiere un precio diurno válido en Excel.")
        if es_diurno(momento):
            return self.dia
        if self.noche_invalida:
            raise ErrorDatos("Corrige el valor de Noche en Excel antes de usar este producto en caja.")
        if self.noche is not None:
            if self.aprobacion not in aprobadas:
                raise ErrorDatos("Confirma que el valor de Noche es un precio por unidad antes de cobrarlo.")
            return self.noche
        return self.dia


@dataclass(frozen=True)
class CatalogoInventario:
    archivo: Path
    hoja: str
    sello: tuple
    productos: tuple


class IndiceInventario:
    def __init__(self, productos):
        self._filas = [(producto, texto_busqueda(producto.nombre)) for producto in productos]
        repetidos = Counter(clave for _, clave in self._filas)
        self.nombres = {
            p.fila: f"{p.nombre} · fila {p.fila}" if repetidos[clave] > 1 else p.nombre for p, clave in self._filas
        }

    def filtrar(self, consulta, existencias, pendientes=None):
        palabras = texto_busqueda(consulta).split()
        resultado = []
        for producto, clave in self._filas:
            if pendientes is not None and producto.fila not in pendientes:
                continue
            cantidad = producto.cantidad
            if existencias == "Agotadas" and cantidad != 0:
                continue
            if existencias == "Sin dato" and cantidad is not None:
                continue
            if existencias == "5 o menos" and (cantidad is None or cantidad > 5):
                continue
            if all(palabra in clave for palabra in palabras):
                resultado.append(producto.fila)
        return resultado


def es_diurno(momento):
    return 9 <= momento.hour < 21


def estado_tarifa(momento):
    return "Tarifa diurna" if es_diurno(momento) else "Tarifa nocturna"


def precio_para_caja(centavos):
    return format(Decimal(centavos).scaleb(-2), "f")


def sello_archivo(archivo):
    info = archivo.stat()
    return info.st_mtime_ns, info.st_size, info.st_ino


def _clave_columna(valor):
    return texto_busqueda(" ".join(str(valor or "").replace("_", " ").split()))


def _decimal(celda):
    valor = celda.value
    if celda.data_type in ("f", "e") or isinstance(valor, bool):
        raise ValueError("Usa un valor numérico en Excel.")
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    try:
        moneda = Decimal(str(valor))
    except InvalidOperation as error:
        raise ValueError("Dato numérico inválido.") from error
    if not moneda.is_finite() or moneda < 0:
        raise ValueError("Dato numérico inválido.")
    return moneda


def _precio(celda):
    numero = _decimal(celda)
    if numero is None or numero == 0:
        return None
    if numero > Decimal(MAX_SQLITE) / 100:
        raise ValueError("Precio fuera de rango.")
    centavos = numero * 100
    if centavos != centavos.to_integral_value():
        raise ValueError("Usa hasta dos decimales para los precios.")
    return int(centavos)


def _cantidad(celda):
    numero = _decimal(celda)
    if numero is None:
        return None
    if numero > MAX_SQLITE or numero != numero.to_integral_value():
        raise ValueError("Escribe una cantidad entera.")
    return int(numero)


def _detectar_columnas(fila):
    nombres = [_clave_columna(celda.value) for celda in fila]
    columnas = {}
    for campo, aliases in CABECERAS.items():
        posiciones = [i for i, nombre in enumerate(nombres) if nombre in aliases]
        if len(posiciones) != 1:
            return None
        columnas[campo] = posiciones[0]
    return columnas


def _obtener_productos(hoja, archivo):
    # Las dimensiones guardadas por Excel pueden abarcar filas enteras sin datos.
    hoja.reset_dimensions()
    filas = hoja.iter_rows(min_row=1)
    try:
        inicio, encabezados = next(((num, fila) for num, fila in enumerate(filas, 1) if any(celda.value is not None for celda in fila)), (0, ()))
    finally:
        filas.close()
    columnas = _detectar_columnas(encabezados)
    if columnas is None:
        return None
    izquierda = min(columnas.values())
    derecha = max(columnas.values())
    columnas = {campo: posicion - izquierda for campo, posicion in columnas.items()}
    filas = hoja.iter_rows(min_row=inicio + 1, min_col=izquierda + 1, max_col=derecha + 1)
    productos = []
    for fila, celdas in enumerate(filas, inicio + 1):
        producto = celdas[columnas["producto"]]
        if producto.value is None or producto.data_type in ("f", "e"):
            continue
        nombre = " ".join(str(producto.value).split())
        if not nombre:
            continue
        try:
            cantidad = _cantidad(celdas[columnas["cantidad"]])
        except ValueError:
            cantidad = None
        try:
            dia = _precio(celdas[columnas["dia"]])
        except ValueError:
            dia = None
        noche_invalida = False
        try:
            noche = _precio(celdas[columnas["noche"]])
        except ValueError:
            noche = None
            noche_invalida = True
        identidad = (str(archivo), hoja.title, fila, texto_busqueda(nombre), dia, noche)
        aprobacion = sha256(json.dumps(identidad, ensure_ascii=False).encode("utf-8")).hexdigest()
        productos.append(ProductoInventario(fila, nombre, cantidad, dia, noche, noche_invalida, aprobacion))
    return tuple(productos)


def leer_inventario(archivo):
    try:
        archivo = Path(archivo).resolve(strict=True)
        if archivo.suffix.lower() != ".xlsx":
            raise ErrorDatos("Selecciona un libro de inventario con extensión .xlsx.")
        inicial = sello_archivo(archivo)
        with archivo.open("rb") as flujo:
            libro = load_workbook(flujo, read_only=True, keep_links=False)
            try:
                for hoja in libro.worksheets:
                    productos = _obtener_productos(hoja, archivo)
                    if productos is not None:
                        if not productos:
                            raise ErrorDatos("La hoja de inventario está vacía.")
                        if inicial != sello_archivo(archivo):
                            raise ErrorDatos("El Excel cambió durante la lectura. Pulsa Actualizar y vuelve a intentarlo.")
                        return CatalogoInventario(archivo, hoja.title, inicial, productos)
            finally:
                libro.close()
    except (OSError, InvalidFileException, BadZipFile, ParseError, DefusedXmlException, KeyError, ValueError) as error:
        raise ErrorDatos("No se pudo leer el inventario. Verifica que el archivo exista y que Excel haya terminado de guardarlo.") from error
    raise ErrorDatos("El Excel de inventario debe incluir Producto, Cantidad, Precio venta y Noche. La columna SIX se ignora.")
