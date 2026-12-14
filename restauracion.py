import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, fields
from datetime import date, datetime
from pathlib import Path

from cierre_caja import leer_cierre_caja
from gestor_ventas import ErrorDatos, ImporteVenta, METODOS_PAGO

TABLAS = (
    ("ventas", ("id", "fecha", "producto", "precio_centavos", "cantidad", "total_centavos"), (int, str, str, int, int, int)),
    ("configuracion", ("clave",), (str,)),
    ("anulaciones", ("venta_id", "fecha", "motivo"), (int, str, str)),
    ("ventas_eliminadas", ("venta_id", "fecha"), (int, str)),
    ("correcciones_venta", ("id", "venta_id", "fecha", "motivo", "anterior", "nueva"), (int, int, str, str, str, str)),
    ("ventas_lote", ("venta_id", "lote_id"), (int, int)),
    ("pagos_venta", ("operacion_id", "metodo", "recibido", "cambio"), (int, str, int, int)),
    ("correcciones_pago", ("id", "operacion_id", "fecha", "motivo", "anterior", "nuevo"), (int, int, str, str, str, str)),
    ("bases_caja", ("dia", "monto"), (str, int)),
    ("movimientos_caja", ("id", "dia", "fecha", "monto", "motivo"), (int, str, str, int, str)),
    ("cierres_caja", ("id", "dia", "fecha", "efectivo_contado", "resumen"), (int, str, str, int, str)),
)


@dataclass(frozen=True)
class CopiaRespaldo:
    archivo: Path
    tablas: tuple

    @property
    def cantidad(self):
        return len(self.tablas[0][2])


def _validar_registros(tablas):
    datos = {nombre: filas for nombre, _, filas in tablas}
    ventas = {fila[0] for fila in datos["ventas"]}
    for fila in datos["ventas"]:
        datetime.fromisoformat(fila[1])
    for tabla in ("anulaciones", "ventas_eliminadas"):
        for id_venta, fecha, *_ in datos[tabla]:
            if id_venta not in ventas:
                raise ValueError("Referencia de venta ausente.")
            datetime.fromisoformat(fecha)

    esquema_importe = {campo.name: str if campo.name == "producto" else int for campo in fields(ImporteVenta)}
    for _, id_venta, fecha, _, anterior, nueva in datos["correcciones_venta"]:
        if id_venta not in ventas:
            raise ValueError("Referencia de corrección ausente.")
        datetime.fromisoformat(fecha)
        for valores in (json.loads(anterior), json.loads(nueva)):
            if not isinstance(valores, dict) or valores.keys() != esquema_importe.keys() or any(
                type(valores[campo]) is not tipo for campo, tipo in esquema_importe.items()
            ):
                raise ValueError("Corrección inválida.")
    if any(venta not in ventas or lote not in ventas for venta, lote in datos["ventas_lote"]):
        raise ValueError("Referencia de operación ausente.")
    for operacion, metodo, recibido, cambio in datos["pagos_venta"]:
        if operacion not in ventas or metodo not in METODOS_PAGO or not 0 <= cambio < recibido:
            raise ValueError("Pago inválido.")
    for _, operacion, fecha, _, anterior, nuevo in datos["correcciones_pago"]:
        if operacion not in ventas:
            raise ValueError("Corrección de pago sin operación.")
        datetime.fromisoformat(fecha)
        previo = json.loads(anterior)
        pagos = [json.loads(nuevo)] if previo is None else [previo, json.loads(nuevo)]
        for pago in pagos:
            if not isinstance(pago, list) or (
                len(pago) != 3 or pago[0] not in METODOS_PAGO or type(pago[1]) is not int or type(pago[2]) is not int
                or not 0 <= pago[2] < pago[1]
            ):
                raise ValueError("Corrección de pago inválida.")
    for dia, monto in datos["bases_caja"]:
        date.fromisoformat(dia)
        if monto < 0:
            raise ValueError("Base de caja inválida.")
    for _, dia, fecha, monto, _ in datos["movimientos_caja"]:
        date.fromisoformat(dia)
        datetime.fromisoformat(fecha)
        if monto == 0:
            raise ValueError("Movimiento de caja inválido.")
    for _, dia, fecha, contado, resumen in datos["cierres_caja"]:
        date.fromisoformat(dia)
        datetime.fromisoformat(fecha)
        leer_cierre_caja(fecha, contado, resumen)
        if contado < 0:
            raise ValueError("Cierre de caja inválido.")


def leer_respaldo(archivo, actual):
    try:
        ruta = Path(archivo).resolve(strict=True)
        if Path(actual).exists() and ruta.samefile(actual):
            raise ErrorDatos("Selecciona una copia de seguridad distinta de la base de datos abierta.")

        with closing(sqlite3.connect(ruta.as_uri() + "?mode=ro", uri=True, timeout=3)) as conexion:
            conexion.execute("PRAGMA query_only = ON")
            conexion.execute("PRAGMA trusted_schema = OFF")
            conexion.execute("BEGIN")
            objetos = {nombre: tipo for _, nombre, tipo, *_ in conexion.execute("PRAGMA main.table_list") if not nombre.startswith("sqlite_")}
            permitidas = {tabla for tabla, _, _ in TABLAS}
            if not {"ventas", "configuracion"} <= objetos.keys() <= permitidas or any(tipo != "table" for tipo in objetos.values()):
                raise ErrorDatos("El archivo no tiene las tablas de un respaldo compatible de Sistema Tienda.")
            if conexion.execute("PRAGMA main.integrity_check(1)").fetchall() != [("ok",)]:
                raise ErrorDatos("La copia de seguridad está dañada. Elige otro respaldo.")

            tablas = []
            for nombre, columnas, tipos in TABLAS:
                filas = ()
                if nombre in objetos:
                    esquema = conexion.execute(f"PRAGMA main.table_xinfo({nombre})").fetchall()
                    if tuple(columna[1] for columna in esquema) != columnas or any(columna[6] for columna in esquema):
                        raise ErrorDatos("La estructura del respaldo no es compatible con esta versión.")
                    filas = tuple(conexion.execute(f"SELECT {', '.join(columnas)} FROM main.{nombre}"))
                    if len({fila[0] for fila in filas}) != len(filas) or any(
                        type(valor) is not tipo for fila in filas for valor, tipo in zip(fila, tipos)
                    ):
                        raise ValueError("Tipo de dato o identificador inválido.")
                tablas.append((nombre, columnas, filas))
            _validar_registros(tablas)
        return CopiaRespaldo(ruta, tuple(tablas))
    except (OSError, sqlite3.Error, ValueError, TypeError) as error:
        raise ErrorDatos("No se pudo validar esta copia. Elige un archivo SQLite de Sistema Tienda en buen estado.") from error
