import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta

from gestor_ventas import (
    CONSULTA_VENTAS, MAX_SQLITE, ErrorCampo, ErrorDatos, PAGO_SIN_REGISTRAR, Venta, cantidad_entera,
    formatear_dinero, monto_no_negativo, precio_en_centavos, validar_motivo,
)

BILLETES = (100000, 50000, 20000, 10000, 5000, 2000)
MONEDAS = (1000, 500, 200, 100, 50)


@dataclass(frozen=True)
class ResumenCaja:
    base: int
    efectivo: int
    transferencia: int
    tarjeta: int
    sin_registrar: int
    entradas: int
    salidas: int
    operaciones: int
    fondo_registrado: bool | None = field(default=None, compare=False)

    @property
    def esperado(self):
        return self.base + self.efectivo + self.entradas - self.salidas

    @property
    def ventas(self):
        return self.efectivo + self.transferencia + self.tarjeta + self.sin_registrar


@dataclass(frozen=True)
class MovimientoCaja:
    fecha: str
    monto: int
    motivo: str


@dataclass(frozen=True)
class ConteoEfectivo:
    piezas: tuple[tuple[int, int], ...]
    otros: int = 0

    @property
    def total(self):
        return 100 * sum(valor * unidades for valor, unidades in self.piezas) + self.otros

    def __post_init__(self):
        if type(self.otros) is not int or self.otros < 0 or any(
            type(valor) is not int or valor not in BILLETES + MONEDAS or type(unidades) is not int or unidades <= 0
            for valor, unidades in self.piezas
        ) or len({valor for valor, _ in self.piezas}) != len(self.piezas):
            raise ValueError("El conteo de efectivo contiene cantidades inválidas.")
        if self.total > MAX_SQLITE:
            raise ValueError("El total contado supera el monto admitido.")


@dataclass(frozen=True)
class CierreCaja:
    fecha: str
    contado: int
    resumen: ResumenCaja
    conteo: ConteoEfectivo | None = None
    nota: str = ""

    @property
    def diferencia(self):
        return self.contado - self.resumen.esperado


def resultado_caja(diferencia):
    if diferencia < 0:
        return f"Faltan {formatear_dinero(-diferencia)}"
    if diferencia > 0:
        return f"Sobran {formatear_dinero(diferencia)}"
    return "Caja cuadrada"


def contar_efectivo(cantidades, otros=""):
    piezas = []
    for valor in BILLETES + MONEDAS:
        texto = cantidades.get(valor, "").strip()
        if not texto or not texto.lstrip("0"):
            continue
        try:
            piezas.append((valor, cantidad_entera(texto)))
        except ErrorCampo as error:
            raise ValueError(f"En {formatear_dinero(valor * 100)} escribe una cantidad de piezas entera.") from error
    try:
        adicional = monto_no_negativo(otros) if otros.strip() else 0
    except ErrorCampo as error:
        raise ValueError("Escribe un importe válido en Otros importes.") from error
    return ConteoEfectivo(tuple(piezas), adicional)


def _leer_resumen(valores):
    columnas = {campo.name for campo in fields(ResumenCaja)} - {"fondo_registrado"}
    if (
        not isinstance(valores, dict) or valores.keys() - {"fondo_registrado"} != columnas
        or any(type(valores[nombre]) is not int for nombre in columnas)
        or (valores.get("fondo_registrado") is not None and type(valores["fondo_registrado"]) is not bool)
        or any(valores[nombre] < 0 for nombre in ("base", "entradas", "salidas", "operaciones"))
    ):
        raise ValueError("Resumen de cierre inválido.")
    return ResumenCaja(**valores)


def _nota_cierre(nota):
    texto = " ".join(nota.split())
    if len(texto) > 250 or (texto and not texto.isprintable()):
        raise ValueError("Escribe una observación de hasta 250 caracteres.")
    return texto


def leer_cierre_caja(fecha, contado, texto):
    datos = json.loads(texto)
    if not isinstance(datos, dict) or "resumen" not in datos:
        return CierreCaja(fecha, contado, _leer_resumen(datos))
    if datos.keys() != {"resumen", "conteo", "nota"} or not isinstance(datos["nota"], str):
        raise ValueError("Datos del cierre inválidos.")
    detalle = datos["conteo"]
    conteo = None
    if detalle is not None:
        if not isinstance(detalle, dict) or detalle.keys() != {"piezas", "otros"} or not isinstance(detalle["piezas"], list):
            raise ValueError("Detalle de efectivo inválido.")
        if any(not isinstance(pieza, list) or len(pieza) != 2 for pieza in detalle["piezas"]):
            raise ValueError("Piezas de efectivo inválidas.")
        conteo = ConteoEfectivo(tuple(tuple(pieza) for pieza in detalle["piezas"]), detalle["otros"])
        if conteo.total != contado:
            raise ValueError("El conteo por denominación no coincide con el efectivo registrado.")
    return CierreCaja(fecha, contado, _leer_resumen(datos["resumen"]), conteo, _nota_cierre(datos["nota"]))


class ControlCaja:
    def __init__(self, tienda):
        self.tienda = tienda

    @staticmethod
    def _movimientos(conexion, dia):
        filas = conexion.execute("SELECT fecha, monto, motivo FROM movimientos_caja WHERE dia = ? ORDER BY id DESC", (dia.isoformat(),))
        return [MovimientoCaja(*fila) for fila in filas]

    @staticmethod
    def _resumen(conexion, dia, movimientos):
        registro = conexion.execute("SELECT monto FROM bases_caja WHERE dia = ?", (dia.isoformat(),)).fetchone()
        limites = (dia.isoformat(), (dia + timedelta(days=1)).isoformat())
        consulta = CONSULTA_VENTAS + " WHERE v.fecha >= ? AND v.fecha < ? AND a.venta_id IS NULL AND e.venta_id IS NULL"
        ventas_por_medio = Counter()
        operaciones = set()
        for fila in conexion.execute(consulta, limites):
            venta = Venta(*fila)
            ventas_por_medio[venta.metodo_pago or PAGO_SIN_REGISTRAR] += venta.total_centavos
            operaciones.add(venta.lote_id or venta.id)
        return ResumenCaja(
            registro[0] if registro else 0, ventas_por_medio["Efectivo"], ventas_por_medio["Transferencia"],
            ventas_por_medio["Tarjeta"], ventas_por_medio[PAGO_SIN_REGISTRAR],
            sum(m.monto for m in movimientos if m.monto > 0), -sum(m.monto for m in movimientos if m.monto < 0), len(operaciones),
            fondo_registrado=registro is not None,
        )

    @staticmethod
    def _fecha(dia):
        if type(dia) is not date or dia > date.today() or dia == date.max:
            raise ValueError("Elige una fecha de hoy o anterior.")
        return dia.isoformat()

    def consultar(self, dia):
        clave = self._fecha(dia)
        try:
            with closing(self.tienda._conectar()) as conexion, conexion:
                conexion.execute("BEGIN")
                movimientos = self._movimientos(conexion, dia)
                resumen = self._resumen(conexion, dia, movimientos)
                filas = conexion.execute("SELECT fecha, efectivo_contado, resumen FROM cierres_caja WHERE dia = ? ORDER BY id DESC", (clave,))
                cierres = [leer_cierre_caja(fecha, contado, datos) for fecha, contado, datos in filas]
                return resumen, movimientos, cierres
        except (sqlite3.Error, ValueError) as error:
            raise ErrorDatos("No se pudo consultar la caja del día elegido.") from error

    def guardar_base(self, dia, monto):
        clave = self._fecha(dia)
        base = monto_no_negativo(monto)
        try:
            with closing(self.tienda._conectar()) as conexion, conexion:
                conexion.execute("INSERT INTO bases_caja VALUES (?, ?) ON CONFLICT(dia) DO UPDATE SET monto = excluded.monto", (clave, base))
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo guardar la base inicial.") from error

    def registrar_movimiento(self, dia, tipo, monto, motivo):
        clave = self._fecha(dia)
        if tipo not in ("Entrada", "Salida"):
            raise ValueError("Elige Entrada o Salida.")
        centavos = precio_en_centavos(monto) * (1 if tipo == "Entrada" else -1)
        fecha = datetime.now().isoformat(sep=" ", timespec="seconds")
        try:
            with closing(self.tienda._conectar()) as conexion, conexion:
                conexion.execute(
                    "INSERT INTO movimientos_caja (dia, fecha, monto, motivo) VALUES (?, ?, ?, ?)",
                    (clave, fecha, centavos, validar_motivo(motivo)),
                )
        except sqlite3.Error as error:
            raise ErrorDatos("No se pudo registrar el movimiento de caja.") from error

    def cerrar(self, dia, contado, resumen_mostrado, *, conteo=None, nota=""):
        clave = self._fecha(dia)
        efectivo = monto_no_negativo(contado)
        nota = _nota_cierre(nota)
        if conteo is not None and conteo.total != efectivo:
            raise ValueError("El detalle del conteo debe sumar el total que encontraste en caja.")
        try:
            with closing(self.tienda._conectar()) as conexion, conexion:
                conexion.execute("BEGIN IMMEDIATE")
                resumen = self._resumen(conexion, dia, self._movimientos(conexion, dia))
                if resumen != resumen_mostrado:
                    raise ErrorDatos("La caja cambió. Revisa el efectivo esperado antes de guardar el cierre.")
                datos = json.dumps(
                    {"resumen": asdict(resumen), "conteo": asdict(conteo) if conteo is not None else None, "nota": nota},
                    ensure_ascii=False, separators=(",", ":"),
                )
                ultimo = conexion.execute(
                    "SELECT fecha, efectivo_contado, resumen FROM cierres_caja WHERE dia = ? ORDER BY id DESC LIMIT 1", (clave,),
                ).fetchone()
                if ultimo:
                    previo = leer_cierre_caja(*ultimo)
                    if (efectivo, resumen, conteo, nota) == (previo.contado, previo.resumen, previo.conteo, previo.nota):
                        raise ErrorDatos("Ya hay un cierre guardado con esos valores.")
                fecha = datetime.now().isoformat(sep=" ", timespec="seconds")
                conexion.execute(
                    "INSERT INTO cierres_caja (dia, fecha, efectivo_contado, resumen) VALUES (?, ?, ?, ?)",
                    (clave, fecha, efectivo, datos),
                )
        except (sqlite3.Error, json.JSONDecodeError) as error:
            raise ErrorDatos("No se pudo guardar el cierre de caja.") from error
        return CierreCaja(fecha, efectivo, resumen, conteo, nota)
