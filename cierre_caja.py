import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, timedelta

from gestor_ventas import (
    CONSULTA_VENTAS, ErrorDatos, PAGO_SIN_REGISTRAR, Venta, monto_no_negativo, precio_en_centavos, validar_motivo,
)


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
class CierreCaja:
    fecha: str
    contado: int
    resumen: ResumenCaja

    @property
    def diferencia(self):
        return self.contado - self.resumen.esperado


def leer_resumen_caja(texto):
    valores = json.loads(texto)
    columnas = {campo.name for campo in fields(ResumenCaja)}
    if (
        not isinstance(valores, dict) or valores.keys() != columnas
        or any(type(valor) is not int for valor in valores.values())
        or any(valores[nombre] < 0 for nombre in ("base", "entradas", "salidas", "operaciones"))
    ):
        raise ValueError("Resumen de cierre inválido.")
    return ResumenCaja(**valores)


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
                cierres = [CierreCaja(fecha, contado, leer_resumen_caja(datos)) for fecha, contado, datos in filas]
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

    def cerrar(self, dia, contado, resumen_mostrado):
        clave = self._fecha(dia)
        efectivo = monto_no_negativo(contado)
        try:
            with closing(self.tienda._conectar()) as conexion, conexion:
                conexion.execute("BEGIN IMMEDIATE")
                resumen = self._resumen(conexion, dia, self._movimientos(conexion, dia))
                if resumen != resumen_mostrado:
                    raise ErrorDatos("La caja cambió. Revisa el efectivo esperado antes de guardar el cierre.")
                datos = json.dumps(asdict(resumen), separators=(",", ":"))
                ultimo = conexion.execute(
                    "SELECT efectivo_contado, resumen FROM cierres_caja WHERE dia = ? ORDER BY id DESC LIMIT 1", (clave,),
                ).fetchone()
                if ultimo and efectivo == ultimo[0] and resumen == leer_resumen_caja(ultimo[1]):
                    raise ErrorDatos("Ya hay un cierre guardado con esos valores.")
                fecha = datetime.now().isoformat(sep=" ", timespec="seconds")
                conexion.execute(
                    "INSERT INTO cierres_caja (dia, fecha, efectivo_contado, resumen) VALUES (?, ?, ?, ?)",
                    (clave, fecha, efectivo, datos),
                )
        except (sqlite3.Error, json.JSONDecodeError) as error:
            raise ErrorDatos("No se pudo guardar el cierre de caja.") from error
        return CierreCaja(fecha, efectivo, resumen)
