from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction

from gestor_ventas import texto_busqueda

DIAS_HISTORIAL = 30
DIAS_MINIMOS_HISTORIAL = 7
DIAS_MINIMOS_VENTA = 3
STOCK_BAJO = 5
HORIZONTE_ALERTA = 7
HORIZONTE_URGENTE = 3
ALERTAS = ("Agotado", "Hasta 3 días", "Hasta 7 días", "Stock bajo")
REVISION = ("Sin dato de stock", "Nombre duplicado", "Historial insuficiente", "Sin ventas recientes")


@dataclass(frozen=True)
class ProductoVendido:
    nombre: str
    unidades: int
    importe: int


@dataclass(frozen=True)
class Reposicion:
    fila: int
    nombre: str
    existencias: int | None
    unidades_por_dia: Fraction | None
    dias_restantes: Fraction | None
    estado: str


def mas_vendidos(ventas):
    nombres = {}
    unidades = Counter()
    importes = Counter()
    for venta in ventas:
        if venta.estado != "Vigente":
            continue
        clave = texto_busqueda(venta.producto)
        nombres.setdefault(clave, venta.producto)
        unidades[clave] += venta.cantidad
        importes[clave] += venta.total_centavos
    orden = sorted(nombres, key=lambda clave: (-unidades[clave], -importes[clave], clave))
    return [ProductoVendido(nombres[clave], unidades[clave], importes[clave]) for clave in orden]


def estimar_reposicion(productos, ventas, hoy):
    productos = tuple(productos)
    inicio = hoy - timedelta(days=DIAS_HISTORIAL)
    fechas_producto = defaultdict(set)
    unidades = Counter()
    primera_fecha = hoy
    for venta in ventas:
        if venta.estado != "Vigente" or venta.cantidad <= 0:
            continue
        dia = date.fromisoformat(venta.fecha[:10])
        if not inicio <= dia < hoy:
            continue
        primera_fecha = min(primera_fecha, dia)
        clave = texto_busqueda(venta.producto)
        fechas_producto[clave].add(dia)
        unidades[clave] += venta.cantidad

    dias_observados = (hoy - primera_fecha).days
    repetidos = Counter(texto_busqueda(producto.nombre) for producto in productos)
    proyecciones = []
    for producto in productos:
        clave = texto_busqueda(producto.nombre)
        cantidad = producto.cantidad
        tasa = restantes = None
        if cantidad == 0:
            estado = ALERTAS[0]
        elif cantidad is None:
            estado = REVISION[0]
        elif repetidos[clave] > 1:
            estado = REVISION[1]
        elif dias_observados >= DIAS_MINIMOS_HISTORIAL and len(fechas_producto[clave]) >= DIAS_MINIMOS_VENTA:
            tasa = Fraction(unidades[clave], dias_observados)
            restantes = cantidad / tasa
            if restantes <= HORIZONTE_URGENTE:
                estado = ALERTAS[1]
            elif restantes <= HORIZONTE_ALERTA:
                estado = ALERTAS[2]
            else:
                estado = ALERTAS[3] if cantidad <= STOCK_BAJO else "Con existencias"
        elif cantidad <= STOCK_BAJO:
            estado = ALERTAS[3]
        else:
            estado = REVISION[2] if unidades[clave] else REVISION[3]
        nombre = f"{producto.nombre} · fila {producto.fila}" if repetidos[clave] > 1 else producto.nombre
        proyecciones.append(Reposicion(producto.fila, nombre, cantidad, tasa, restantes, estado))

    prioridades = {estado: orden for orden, estado in enumerate((*ALERTAS, *REVISION))}
    proyecciones.sort(key=lambda p: (prioridades.get(p.estado, len(prioridades)), p.dias_restantes is None,
                                    p.dias_restantes or 0, texto_busqueda(p.nombre), p.fila))
    return proyecciones, dias_observados
