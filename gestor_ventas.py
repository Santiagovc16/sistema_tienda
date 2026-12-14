import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
from unicodedata import combining, normalize

MAX_SQLITE = 2**63 - 1
METODOS_PAGO = ("Efectivo", "Transferencia", "Tarjeta")
PAGO_SIN_REGISTRAR = "Sin registrar"
CARPETA_APP = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
BASE_PREDETERMINADA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "SistemaTienda" / "ventas.sqlite3"
LEGADO_PREDETERMINADO = CARPETA_APP / "datos" / "ventas.json"
CONSULTA_VENTAS = """
    SELECT v.fecha, v.producto, v.precio_centavos, v.cantidad, v.total_centavos, v.id, a.fecha, a.motivo, e.fecha,
           l.lote_id, p.metodo
    FROM ventas v LEFT JOIN anulaciones a ON a.venta_id = v.id
    LEFT JOIN ventas_eliminadas e ON e.venta_id = v.id
    LEFT JOIN ventas_lote l ON l.venta_id = v.id
    LEFT JOIN pagos_venta p ON p.operacion_id = COALESCE(l.lote_id, v.id)
"""


class ErrorDatos(RuntimeError):
    """Error al abrir, guardar o respaldar las ventas."""


class ErrorCampo(ValueError):
    def __init__(self, campo, mensaje):
        super().__init__(mensaje)
        self.campo = campo


@dataclass(frozen=True)
class Venta:
    fecha: str
    producto: str
    precio_centavos: int
    cantidad: int
    total_centavos: int
    id: int | None = None
    anulada_en: str | None = None
    motivo_anulacion: str | None = None
    eliminada_en: str | None = None
    lote_id: int | None = None
    metodo_pago: str | None = None

    @property
    def estado(self):
        if self.eliminada_en:
            return "En papelera"
        return "Anulada" if self.anulada_en else "Vigente"


@dataclass(frozen=True)
class ImporteVenta:
    producto: str
    precio_centavos: int
    cantidad: int
    total_centavos: int

    @classmethod
    def de_venta(cls, venta):
        return cls(venta.producto, venta.precio_centavos, venta.cantidad, venta.total_centavos)


@dataclass(frozen=True)
class CorreccionVenta:
    fecha: str
    motivo: str
    anterior: ImporteVenta
    nueva: ImporteVenta


def texto_busqueda(valor):
    descompuesto = normalize("NFKD", valor.casefold()).replace("n\u0303", "ñ")
    return "".join(caracter for caracter in descompuesto if not combining(caracter))


def nombre_producto(valor):
    nombre = " ".join(valor.split()) if isinstance(valor, str) else ""
    if not nombre:
        raise ErrorCampo("producto", "Escribe el nombre del producto.")
    if not nombre.isprintable() or not any(caracter.isalpha() for caracter in nombre):
        raise ErrorCampo("producto", "Incluye al menos una letra, por ejemplo Café 500 g.")
    return nombre


def validar_motivo(valor):
    motivo = " ".join(valor.split()) if isinstance(valor, str) else ""
    if not motivo.isprintable() or not any(caracter.isalpha() for caracter in motivo):
        raise ErrorCampo("motivo", "Escribe un motivo, por ejemplo Cantidad equivocada.")
    return motivo


def formatear_dinero(centavos):
    signo = "-" if centavos < 0 else ""
    entero, decimal = divmod(abs(centavos), 100)
    entero = f"{entero:,}".replace(",", ".")
    return f"{signo}$ {entero},{decimal:02d}"


def precio_en_centavos(valor):
    texto = str(valor).strip()
    if not texto:
        raise ErrorCampo("precio", "Escribe el precio unitario.")
    if re.fullmatch(r"-[0-9.,]+", texto):
        raise ErrorCampo("precio", "El precio debe ser mayor que cero.")
    if re.fullmatch(r"(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]{1,2})?", texto):
        texto = texto.replace(".", "").replace(",", ".")
    elif not re.fullmatch(r"[0-9]+\.[0-9]{1,2}", texto):
        raise ErrorCampo("precio", "Usa números y hasta dos decimales. Ejemplo 12.500,50.")

    precio = Decimal(texto)
    if precio <= 0:
        raise ErrorCampo("precio", "El precio debe ser mayor que cero.")
    if precio > Decimal(MAX_SQLITE) / 100:
        raise ErrorCampo("precio", "El precio supera el monto admitido.")
    return int(precio * 100)


def monto_no_negativo(valor):
    texto = str(valor).strip()
    if re.fullmatch(r"0+(?:[.,]0{1,2})?", texto):
        return 0
    return precio_en_centavos(valor)


def validar_pago(total, metodo, recibido=""):
    if metodo not in METODOS_PAGO:
        raise ErrorCampo("pago", "Elige el medio de pago.")
    if metodo != "Efectivo" or not str(recibido).strip():
        return total, 0
    try:
        entregado = precio_en_centavos(recibido)
    except ErrorCampo as error:
        raise ErrorCampo("pago", f"Efectivo recibido · {error}") from error
    if entregado < total:
        raise ErrorCampo("pago", "El efectivo recibido es menor que el total.")
    return entregado, entregado - total


def cantidad_entera(valor):
    texto = str(valor).strip()
    if not texto:
        raise ErrorCampo("cantidad", "Escribe la cantidad de unidades.")
    if not re.fullmatch(r"[0-9]+", texto):
        raise ErrorCampo("cantidad", "Escribe un número entero positivo, por ejemplo 3.")
    if len(texto.lstrip("0")) > len(str(MAX_SQLITE)):
        raise ErrorCampo("cantidad", "La cantidad supera el máximo admitido.")
    cantidad = int(texto.lstrip("0") or "0")
    if cantidad == 0:
        raise ErrorCampo("cantidad", "La cantidad debe ser mayor que cero.")
    if cantidad > MAX_SQLITE:
        raise ErrorCampo("cantidad", "La cantidad supera el máximo admitido.")
    return cantidad


def _multiplicar_monto(unitario, unidades):
    total = unitario * unidades
    if total > MAX_SQLITE:
        raise ErrorCampo("cantidad", "El total es demasiado alto. Revisa la cantidad y el precio.")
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


def avisos_venta(precio_centavos, unidades, precio_anterior=None):
    avisos = []
    if unidades >= 100:
        avisos.append(("cantidad", f"Estás registrando {unidades} unidades."))
    if precio_anterior and (precio_centavos >= precio_anterior * 2 or precio_centavos * 2 <= precio_anterior):
        avisos.append(("precio", f"El último precio de este producto fue {formatear_dinero(precio_anterior)}."))
    if precio_centavos * unidades >= 500_000_000:
        avisos.append(("precio", "El total de la venta supera o alcanza los $ 5.000.000,00."))
    return avisos


def formatear_fecha(fecha):
    return datetime.fromisoformat(fecha).strftime("%d/%m/%Y %H:%M")


def comprobante_venta(venta):
    lineas = [
        "Sistema Tienda · Comprobante interno",
        f"Venta #{venta.id}",
        f"Fecha · {formatear_fecha(venta.fecha)}",
        f"Producto · {venta.producto}",
        f"Precio unitario · {formatear_dinero(venta.precio_centavos)}",
        f"Cantidad · {venta.cantidad}",
        f"Total · {formatear_dinero(venta.total_centavos)}",
        f"Estado · {venta.estado}",
    ]
    if venta.anulada_en:
        lineas.extend((f"Fecha de anulación · {formatear_fecha(venta.anulada_en)}", f"Motivo · {venta.motivo_anulacion}"))
    if venta.eliminada_en:
        lineas.append(f"Enviada a la papelera · {formatear_fecha(venta.eliminada_en)}")
    if venta.lote_id:
        lineas.append(f"Operación #{venta.lote_id}")
    if venta.metodo_pago:
        lineas.append(f"Medio de pago · {venta.metodo_pago}")
    return "\n".join(lineas)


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
                    CREATE TABLE IF NOT EXISTS anulaciones (
                        venta_id INTEGER PRIMARY KEY REFERENCES ventas(id),
                        fecha TEXT NOT NULL,
                        motivo TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS ventas_eliminadas (
                        venta_id INTEGER PRIMARY KEY REFERENCES ventas(id),
                        fecha TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS correcciones_venta (
                        id INTEGER PRIMARY KEY,
                        venta_id INTEGER NOT NULL REFERENCES ventas(id),
                        fecha TEXT NOT NULL,
                        motivo TEXT NOT NULL,
                        anterior TEXT NOT NULL,
                        nueva TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS correcciones_por_venta ON correcciones_venta(venta_id, id);
                    CREATE TABLE IF NOT EXISTS ventas_lote (
                        venta_id INTEGER PRIMARY KEY REFERENCES ventas(id),
                        lote_id INTEGER NOT NULL REFERENCES ventas(id)
                    );
                    CREATE TABLE IF NOT EXISTS pagos_venta (
                        operacion_id INTEGER PRIMARY KEY REFERENCES ventas(id),
                        metodo TEXT NOT NULL CHECK(metodo IN ('Efectivo', 'Transferencia', 'Tarjeta')),
                        recibido INTEGER NOT NULL CHECK(recibido > 0),
                        cambio INTEGER NOT NULL CHECK(cambio >= 0 AND cambio < recibido)
                    );
                    CREATE TABLE IF NOT EXISTS correcciones_pago (
                        id INTEGER PRIMARY KEY, operacion_id INTEGER NOT NULL REFERENCES ventas(id),
                        fecha TEXT NOT NULL, motivo TEXT NOT NULL, anterior TEXT NOT NULL, nuevo TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS correcciones_pago_por_operacion ON correcciones_pago(operacion_id, id);
                    CREATE TABLE IF NOT EXISTS bases_caja (
                        dia TEXT PRIMARY KEY, monto INTEGER NOT NULL CHECK(monto >= 0)
                    );
                    CREATE TABLE IF NOT EXISTS movimientos_caja (
                        id INTEGER PRIMARY KEY, dia TEXT NOT NULL, fecha TEXT NOT NULL,
                        monto INTEGER NOT NULL CHECK(monto <> 0), motivo TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS movimientos_por_dia ON movimientos_caja(dia, id);
                    CREATE TABLE IF NOT EXISTS cierres_caja (
                        id INTEGER PRIMARY KEY, dia TEXT NOT NULL, fecha TEXT NOT NULL,
                        efectivo_contado INTEGER NOT NULL CHECK(efectivo_contado >= 0), resumen TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS cierres_por_dia ON cierres_caja(dia, id);
                    """
                )
                if legado is not None:
                    self._migrar_json(conexion, Path(legado))
        except (OSError, sqlite3.Error) as error:
            raise ErrorDatos(f"No se pudo abrir el archivo de ventas.\n{self.archivo}") from error

    def _conectar(self):
        conexion = sqlite3.connect(self.archivo, timeout=5)
        conexion.execute("PRAGMA foreign_keys = ON")
        return conexion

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
        registro = conexion.execute(
            "INSERT INTO ventas (fecha, producto, precio_centavos, cantidad, total_centavos) VALUES (?, ?, ?, ?, ?)",
            (venta.fecha, venta.producto, venta.precio_centavos, venta.cantidad, venta.total_centavos),
        )
        return registro.lastrowid

    def registrar_venta(self, producto, precio, cantidad, *, metodo_pago=None, recibido=""):
        return self.registrar_lote([(producto, precio, cantidad)], metodo_pago=metodo_pago, recibido=recibido)[0]

    def registrar_lote(self, lineas, *, fecha=None, metodo_pago=None, recibido=""):
        momento = fecha if fecha is not None else datetime.now()
        preparadas = [preparar_venta(momento, nombre_producto(nombre), precio, cantidad) for nombre, precio, cantidad in lineas]
        if not preparadas:
            raise ValueError("Agrega al menos un producto a la venta.")
        if metodo_pago is not None:
            total = sum(venta.total_centavos for venta in preparadas)
            if total > MAX_SQLITE:
                raise ErrorCampo("pago", "El total supera el monto admitido para un cobro.")
            entregado, cambio = validar_pago(total, metodo_pago, recibido)
        try:
            with closing(self._conectar()) as conexion, conexion:
                ids = [self._insertar(conexion, venta) for venta in preparadas]
                lote = ids[0] if len(ids) > 1 else None
                if lote is not None:
                    conexion.executemany("INSERT INTO ventas_lote (venta_id, lote_id) VALUES (?, ?)", ((id_venta, lote) for id_venta in ids))
                if metodo_pago is not None:
                    conexion.execute("INSERT INTO pagos_venta VALUES (?, ?, ?, ?)", (ids[0], metodo_pago, entregado, cambio))
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo guardar la venta. Tus productos siguen en la lista.") from error
        return [replace(venta, id=id_venta, lote_id=lote, metodo_pago=metodo_pago) for venta, id_venta in zip(preparadas, ids)]

    @staticmethod
    def _operacion(conexion, numero):
        filas = conexion.execute(CONSULTA_VENTAS + " WHERE COALESCE(l.lote_id, v.id) = ? ORDER BY v.id", (numero,))
        ventas = [Venta(*fila) for fila in filas]
        if not ventas:
            raise ErrorDatos("La operación ya no está disponible.")
        pago = conexion.execute("SELECT metodo, recibido, cambio FROM pagos_venta WHERE operacion_id = ?", (numero,)).fetchone()
        return ventas, pago

    def consultar_pago(self, numero):
        try:
            with closing(self._conectar()) as conexion, conexion:
                conexion.execute("BEGIN")
                ventas, pago = self._operacion(conexion, numero)
                correcciones = conexion.execute(
                    "SELECT fecha, motivo, anterior, nuevo FROM correcciones_pago WHERE operacion_id = ? ORDER BY id DESC", (numero,),
                ).fetchall()
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudieron consultar los datos del pago.") from error
        return ventas, pago, correcciones

    def corregir_pago(self, numero, metodo, recibido, motivo, *, esperado):
        razon = validar_motivo(motivo)
        try:
            with closing(self._conectar()) as conexion, conexion:
                conexion.execute("BEGIN IMMEDIATE")
                ventas, previo = self._operacion(conexion, numero)
                vigentes = [venta for venta in ventas if venta.estado == "Vigente"]
                total = sum(venta.total_centavos for venta in vigentes)
                if (total, previo) != esperado:
                    raise ErrorDatos("La operación cambió. Vuelve a abrir el pago para actualizarlo.")
                if not vigentes or not 0 < total <= MAX_SQLITE:
                    raise ErrorDatos("La operación debe tener un total vigente válido para cambiar el pago.")
                entregado, cambio = validar_pago(total, metodo, recibido)
                nuevo = (metodo, entregado, cambio)
                if nuevo == previo:
                    raise ValueError("Cambia el medio o el efectivo recibido para guardar.")
                conexion.execute(
                    "INSERT INTO pagos_venta VALUES (?, ?, ?, ?) ON CONFLICT(operacion_id) DO UPDATE "
                    "SET metodo = excluded.metodo, recibido = excluded.recibido, cambio = excluded.cambio",
                    (numero, *nuevo),
                )
                fecha = datetime.now().isoformat(sep=" ", timespec="seconds")
                conexion.execute(
                    "INSERT INTO correcciones_pago (operacion_id, fecha, motivo, anterior, nuevo) VALUES (?, ?, ?, ?, ?)",
                    (numero, fecha, razon, json.dumps(previo, ensure_ascii=False), json.dumps(nuevo, ensure_ascii=False)),
                )
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo guardar la corrección del pago.") from error

    def comprobante_operacion(self, venta):
        if venta.lote_id is None and venta.metodo_pago is None:
            return comprobante_venta(venta)
        numero = venta.lote_id or venta.id
        ventas, pago, correcciones = self.consultar_pago(numero)
        lineas = ["Sistema Tienda · Comprobante interno", f"Operación #{numero}", formatear_fecha(ventas[0].fecha), ""]
        for renglon in ventas:
            texto = f"{renglon.cantidad} × {renglon.producto} · {formatear_dinero(renglon.total_centavos)}"
            if renglon.estado != "Vigente":
                texto += f" · {renglon.estado}"
            lineas.append(texto)
        total = sum(renglon.total_centavos for renglon in ventas if renglon.estado == "Vigente")
        lineas.extend(("", f"Total vigente · {formatear_dinero(total)}"))
        if pago:
            metodo, recibido, cambio = pago
            lineas.append(f"Medio de pago · {metodo}")
            if recibido - cambio != total:
                lineas.append(f"Importe del pago registrado · {formatear_dinero(recibido - cambio)}")
            if metodo == "Efectivo":
                lineas.extend((f"Efectivo recibido · {formatear_dinero(recibido)}", f"Cambio entregado · {formatear_dinero(cambio)}"))
            if correcciones:
                lineas.append(f"Pago corregido el {formatear_fecha(correcciones[0][0])}")
        return "\n".join(lineas)

    def leer_configuracion(self, prefijo):
        try:
            with closing(self._conectar()) as conexion:
                filas = conexion.execute("SELECT clave FROM configuracion WHERE substr(clave, 1, ?) = ?", (len(prefijo), prefijo))
                return {clave[len(prefijo):] for clave, in filas}
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo leer la configuración.") from error

    def guardar_configuracion(self, prefijo, valor, *, reemplazar=False, eliminar=False):
        clave = prefijo + valor
        try:
            with closing(self._conectar()) as conexion, conexion:
                if reemplazar:
                    conexion.execute("DELETE FROM configuracion WHERE substr(clave, 1, ?) = ?", (len(prefijo), prefijo))
                if eliminar:
                    conexion.execute("DELETE FROM configuracion WHERE clave = ?", (clave,))
                else:
                    conexion.execute("INSERT OR IGNORE INTO configuracion (clave) VALUES (?)", (clave,))
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo guardar la configuración.") from error

    configurar_inventario = guardar_configuracion

    def anular_venta(self, id_venta, motivo):
        motivo = validar_motivo(motivo)
        fecha = datetime.now().isoformat(sep=" ", timespec="seconds")
        try:
            with closing(self._conectar()) as conexion, conexion:
                registro = conexion.execute(
                    """
                    INSERT INTO anulaciones (venta_id, fecha, motivo)
                    SELECT v.id, ?, ? FROM ventas v
                    LEFT JOIN ventas_eliminadas e ON e.venta_id = v.id
                    WHERE v.id = ? AND e.venta_id IS NULL
                    ON CONFLICT (venta_id) DO NOTHING
                    """,
                    (fecha, motivo, id_venta),
                )
                if not registro.rowcount:
                    raise ErrorDatos("No se pudo anular. Actualiza el historial para verificar el estado de la venta.")
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo guardar la anulación. Inténtalo de nuevo.") from error

    def corregir_venta(self, venta, producto, precio, cantidad, motivo):
        motivo = validar_motivo(motivo)
        nueva = preparar_venta(datetime.fromisoformat(venta.fecha), nombre_producto(producto), precio, cantidad)
        anterior = ImporteVenta.de_venta(venta)
        cambios = ImporteVenta.de_venta(nueva)
        if anterior == cambios:
            raise ValueError("Cambia el producto, el precio o la cantidad antes de guardar.")
        fecha = datetime.now().isoformat(sep=" ", timespec="seconds")

        try:
            with closing(self._conectar()) as conexion, conexion:
                conexion.execute("BEGIN IMMEDIATE")
                actual = self._consultar_venta(conexion, venta.id)
                if actual != venta:
                    raise ErrorDatos("La venta cambió. Cierra el formulario y vuelve a seleccionarla.")
                if actual.anulada_en or actual.eliminada_en:
                    raise ErrorDatos("Selecciona una venta vigente para corregirla.")
                conexion.execute(
                    "UPDATE ventas SET producto = ?, precio_centavos = ?, cantidad = ?, total_centavos = ? WHERE id = ?",
                    (cambios.producto, cambios.precio_centavos, cambios.cantidad, cambios.total_centavos, venta.id),
                )
                conexion.execute(
                    "INSERT INTO correcciones_venta (venta_id, fecha, motivo, anterior, nueva) VALUES (?, ?, ?, ?, ?)",
                    (venta.id, fecha, motivo, json.dumps(asdict(anterior), ensure_ascii=False),
                     json.dumps(asdict(cambios), ensure_ascii=False)),
                )
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo guardar la corrección. Inténtalo de nuevo.") from error

    def consultar_correcciones(self, id_venta):
        try:
            with closing(self._conectar()) as conexion:
                filas = conexion.execute(
                    "SELECT fecha, motivo, anterior, nueva FROM correcciones_venta WHERE venta_id = ? ORDER BY id DESC",
                    (id_venta,),
                )
                return [
                    CorreccionVenta(fecha, motivo, ImporteVenta(**json.loads(anterior)), ImporteVenta(**json.loads(nueva)))
                    for fecha, motivo, anterior, nueva in filas
                ]
        except (sqlite3.Error, ValueError, TypeError) as error:
            raise ErrorDatos("No se pudieron leer las correcciones de esta venta.") from error

    def eliminar_venta(self, id_venta, *, esperada=None):
        fecha = datetime.now().isoformat(sep=" ", timespec="seconds")
        try:
            with closing(self._conectar()) as conexion, conexion:
                if esperada is not None:
                    conexion.execute("BEGIN IMMEDIATE")
                    if self._consultar_venta(conexion, id_venta) != esperada:
                        raise ErrorDatos("La venta cambió. Revisa sus datos antes de eliminarla.")
                registro = conexion.execute(
                    """
                    INSERT INTO ventas_eliminadas (venta_id, fecha)
                    SELECT id, ? FROM ventas WHERE id = ?
                    ON CONFLICT (venta_id) DO NOTHING
                    """,
                    (fecha, id_venta),
                )
                if not registro.rowcount:
                    raise ErrorDatos("Actualiza el historial para verificar si la venta ya está en la papelera.")
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo enviar la venta a la papelera. Inténtalo de nuevo.") from error

    def restaurar_venta(self, id_venta):
        try:
            with closing(self._conectar()) as conexion, conexion:
                registro = conexion.execute("DELETE FROM ventas_eliminadas WHERE venta_id = ?", (id_venta,))
                if not registro.rowcount:
                    raise ErrorDatos("Actualiza la papelera para verificar si la venta ya se restauró.")
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo restaurar la venta. Inténtalo de nuevo.") from error

    def precios_recientes(self):
        try:
            with closing(self._conectar()) as conexion:
                filas = conexion.execute(
                    """
                    WITH ordenadas AS (
                        SELECT v.producto, v.precio_centavos, v.fecha, v.id,
                               ROW_NUMBER() OVER (PARTITION BY v.producto ORDER BY v.fecha DESC, v.id DESC) AS orden
                        FROM ventas v LEFT JOIN anulaciones a ON a.venta_id = v.id
                        LEFT JOIN ventas_eliminadas e ON e.venta_id = v.id
                        WHERE a.venta_id IS NULL AND e.venta_id IS NULL AND v.precio_centavos > 0
                    )
                    SELECT producto, precio_centavos FROM ordenadas WHERE orden = 1 ORDER BY fecha DESC, id DESC
                    """
                )
                precios = {}
                for nombre, precio in filas:
                    if nombre.isprintable() and any(caracter.isalpha() for caracter in nombre):
                        precios.setdefault(texto_busqueda(nombre), (nombre, precio))
                return precios
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudieron consultar los últimos precios.") from error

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

    def consultar(self, desde=None, hasta=None, *, solo_vigentes=False, en_papelera=False):
        condiciones = ["e.venta_id IS NOT NULL" if en_papelera else "e.venta_id IS NULL"]
        parametros = []
        fecha = "e.fecha" if en_papelera else "v.fecha"
        if desde:
            condiciones.append(f"{fecha} >= ?")
            parametros.append(desde.isoformat())
        if hasta and hasta < date.max:
            condiciones.append(f"{fecha} < ?")
            parametros.append((hasta + timedelta(days=1)).isoformat())

        if solo_vigentes:
            condiciones.append("a.venta_id IS NULL")

        consulta = CONSULTA_VENTAS + " WHERE " + " AND ".join(condiciones)
        consulta += f" ORDER BY {fecha} DESC, v.id DESC"

        try:
            with closing(self._conectar()) as conexion:
                return [Venta(*fila) for fila in conexion.execute(consulta, parametros)]
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo leer el historial de ventas.") from error

    @staticmethod
    def _consultar_venta(conexion, id_venta):
        fila = conexion.execute(CONSULTA_VENTAS + " WHERE v.id = ?", (id_venta,)).fetchone()
        if fila is None:
            raise ErrorDatos("La venta ya no está disponible.")
        return Venta(*fila)

    def obtener_venta(self, id_venta):
        try:
            with closing(self._conectar()) as conexion:
                return self._consultar_venta(conexion, id_venta)
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo consultar el detalle de la venta.") from error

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

    def restaurar_respaldo(self, copia):
        carpeta = self.archivo.parent / "respaldos"
        seguridad = carpeta / f"antes-de-restaurar-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3"
        try:
            carpeta.mkdir(parents=True, exist_ok=True)
            with closing(self._conectar()) as conexion, conexion:
                conexion.execute("BEGIN IMMEDIATE")
                # Conserva una copia del último estado confirmado mientras se bloquean otras escrituras.
                self.respaldar(seguridad)
                for tabla, _, _ in reversed(copia.tablas):
                    conexion.execute(f"DELETE FROM {tabla}")
                for tabla, columnas, filas in copia.tablas:
                    marcadores = ", ".join("?" for _ in columnas)
                    conexion.executemany(f"INSERT INTO {tabla} ({', '.join(columnas)}) VALUES ({marcadores})", filas)
        except (OSError, sqlite3.Error) as error:
            raise ErrorDatos("No se pudo restaurar el respaldo. Los datos actuales se conservaron.") from error
        return seguridad
