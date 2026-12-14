import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path

MAX_SQLITE = 2**63 - 1
CARPETA_APP = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
BASE_PREDETERMINADA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "SistemaTienda" / "ventas.sqlite3"
LEGADO_PREDETERMINADO = CARPETA_APP / "datos" / "ventas.json"


class ErrorDatos(RuntimeError):
    """Error al abrir, guardar o respaldar las ventas."""


@dataclass(frozen=True)
class Venta:
    fecha: str
    producto: str
    precio_centavos: int
    cantidad: int
    total_centavos: int


def formatear_dinero(centavos):
    signo = "-" if centavos < 0 else ""
    entero, decimal = divmod(abs(centavos), 100)
    entero = f"{entero:,}".replace(",", ".")
    return f"{signo}$ {entero},{decimal:02d}"


def precio_en_centavos(valor):
    texto = str(valor).strip()
    if re.fullmatch(r"(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]{1,2})?", texto):
        texto = texto.replace(".", "").replace(",", ".")
    elif not re.fullmatch(r"[0-9]+\.[0-9]{1,2}", texto):
        raise ValueError("Escribe un precio válido, por ejemplo 12.500,00.")

    precio = Decimal(texto)
    if not 0 < precio <= Decimal(MAX_SQLITE) / 100:
        raise ValueError("El precio debe ser positivo y estar dentro del rango admitido.")
    return int(precio * 100)


def cantidad_entera(valor):
    texto = str(valor).strip()
    if not re.fullmatch(r"[0-9]+", texto) or len(texto.lstrip("0")) > len(str(MAX_SQLITE)):
        raise ValueError("Escribe una cantidad entera mayor que cero.")
    cantidad = int(texto.lstrip("0") or "0")
    if not 0 < cantidad <= MAX_SQLITE:
        raise ValueError("La cantidad debe ser positiva y estar dentro del rango admitido.")
    return cantidad


def _multiplicar_monto(unitario, unidades):
    total = unitario * unidades
    if total > MAX_SQLITE:
        raise ValueError("El total supera el monto admitido por el sistema.")
    return total


def total_en_centavos(precio, cantidad):
    return _multiplicar_monto(precio_en_centavos(precio), cantidad_entera(cantidad))


def preparar_venta(fecha, producto, precio, cantidad):
    nombre = " ".join(str(producto or "").split())
    if not nombre:
        raise ValueError("Escribe el nombre del producto.")
    unitario = precio_en_centavos(precio)
    unidades = cantidad_entera(cantidad)
    fecha_texto = fecha.isoformat(sep=" ", timespec="seconds")
    return Venta(fecha_texto, nombre, unitario, unidades, _multiplicar_monto(unitario, unidades))


def _dinero_anterior(valor):
    numero = Decimal(str(valor))
    if not numero.is_finite() or abs(numero) > Decimal(MAX_SQLITE) / 100:
        raise ValueError("Monto fuera de rango.")
    return int((numero * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


class GestorVentas:
    def __init__(self, archivo=None, legado=None):
        self.archivo = Path(archivo) if archivo is not None else BASE_PREDETERMINADA
        if archivo is None and legado is None:
            legado = LEGADO_PREDETERMINADO
        try:
            self.archivo.parent.mkdir(parents=True, exist_ok=True)
            with closing(self._conectar()) as conexion, conexion:
                conexion.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS ventas (
                        id INTEGER PRIMARY KEY,
                        fecha TEXT NOT NULL,
                        producto TEXT NOT NULL,
                        precio_centavos INTEGER NOT NULL,
                        cantidad INTEGER NOT NULL,
                        total_centavos INTEGER NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS ventas_fecha ON ventas(fecha);
                    CREATE TABLE IF NOT EXISTS configuracion (
                        clave TEXT PRIMARY KEY
                    );
                    """
                )
                if legado is not None:
                    self._migrar_json(conexion, Path(legado))
        except (OSError, sqlite3.Error) as error:
            raise ErrorDatos(f"No se pudo abrir el archivo de ventas.\n{self.archivo}") from error

    def _conectar(self):
        return sqlite3.connect(self.archivo, timeout=5)

    def _migrar_json(self, conexion, legado):
        if not legado.is_file():
            return

        conexion.execute("BEGIN IMMEDIATE")
        migrado = conexion.execute(
            "SELECT 1 FROM configuracion WHERE clave = ?", ("ventas_json",)
        ).fetchone()
        if migrado:
            return

        try:
            texto = legado.read_text(encoding="utf-8-sig")
            registros = json.loads(texto, parse_float=Decimal) if texto.strip() else []
            if not isinstance(registros, list):
                raise ValueError("Se esperaba una lista de ventas.")
        except (OSError, ValueError) as error:
            raise ErrorDatos(f"No se pudo leer el historial anterior.\n{legado}") from error

        for fila, registro in enumerate(registros, 1):
            try:
                fecha = datetime.fromisoformat(registro["fecha"]).isoformat(sep=" ", timespec="seconds")
                if not isinstance(registro["producto"], str):
                    raise ValueError("El producto no es texto.")
                precio = _dinero_anterior(registro["precio"])
                unidades = Decimal(str(registro["cantidad"]))
                if not unidades.is_finite() or unidades != unidades.to_integral_value() or abs(unidades) > MAX_SQLITE:
                    raise ValueError("La cantidad no es válida.")
                cantidad = int(unidades)
                total = _dinero_anterior(registro.get("total", Decimal(str(registro["precio"])) * cantidad))
            except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError) as error:
                raise ErrorDatos(f"El historial anterior contiene una venta inválida en la fila {fila}.\n{legado}") from error

            self._insertar(conexion, Venta(fecha, registro["producto"], precio, cantidad, total))

        conexion.execute("INSERT INTO configuracion (clave) VALUES (?)", ("ventas_json",))

    @staticmethod
    def _insertar(conexion, venta):
        conexion.execute(
            "INSERT INTO ventas (fecha, producto, precio_centavos, cantidad, total_centavos) VALUES (?, ?, ?, ?, ?)",
            (venta.fecha, venta.producto, venta.precio_centavos, venta.cantidad, venta.total_centavos),
        )

    def registrar_venta(self, producto, precio, cantidad):
        venta = preparar_venta(datetime.now(), producto, precio, cantidad)
        try:
            with closing(self._conectar()) as conexion, conexion:
                self._insertar(conexion, venta)
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo guardar la venta. Tus datos siguen en el formulario.") from error
        return venta

    def importar_ventas(self, ventas):
        if not ventas:
            return False
        identificador = sha256()
        for venta in sorted(ventas, key=lambda fila: (fila.fecha, fila.producto, fila.precio_centavos, fila.cantidad)):
            registro = (venta.fecha, venta.producto, venta.precio_centavos, venta.cantidad, venta.total_centavos)
            identificador.update((json.dumps(registro, ensure_ascii=False) + "\n").encode("utf-8"))
        clave = "xlsx:" + identificador.hexdigest()
        try:
            with closing(self._conectar()) as conexion, conexion:
                control = conexion.execute("INSERT OR IGNORE INTO configuracion (clave) VALUES (?)", (clave,))
                if control.rowcount == 0:
                    return False
                for venta in ventas:
                    self._insertar(conexion, venta)
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo completar la importación. Vuelve a intentarlo.") from error
        return True

    def consultar(self, desde=None, hasta=None):
        condiciones = []
        parametros = []
        if desde:
            condiciones.append("fecha >= ?")
            parametros.append(desde.isoformat())
        if hasta and hasta < date.max:
            condiciones.append("fecha < ?")
            parametros.append((hasta + timedelta(days=1)).isoformat())

        consulta = "SELECT fecha, producto, precio_centavos, cantidad, total_centavos FROM ventas"
        if condiciones:
            consulta += " WHERE " + " AND ".join(condiciones)
        consulta += " ORDER BY fecha DESC, id DESC"

        try:
            with closing(self._conectar()) as conexion:
                return [Venta(*fila) for fila in conexion.execute(consulta, parametros)]
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo leer el historial de ventas.") from error

    def respaldar(self, archivo):
        destino = Path(archivo)
        try:
            with destino.open("xb"):
                pass
        except OSError as error:
            raise ErrorDatos("No se pudo crear el respaldo. Elige un archivo que no exista.") from error

        try:
            with closing(self._conectar()) as origen, closing(sqlite3.connect(destino)) as copia:
                origen.backup(copia)
        except (OSError, sqlite3.Error) as error:
            try:
                destino.unlink(missing_ok=True)
            except OSError:
                pass
            raise ErrorDatos("No se pudo completar el respaldo.") from error
