from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.text import Text

from gestor_ventas import (
    ErrorCampo, ErrorDatos, GestorVentas, avisos_venta, cantidad_entera, formatear_dinero,
    nombre_producto, precio_en_centavos, texto_busqueda, total_en_centavos,
)

consola = Console()


def mostrar_historial(tienda):
    ventas = tienda.consultar()
    if not ventas:
        consola.print("Todavía no hay ventas.", style="yellow")
        return

    tabla = Table(title="Historial de ventas", box=box.ROUNDED)
    tabla.add_column("Venta", justify="right")
    tabla.add_column("Fecha", style="cyan", no_wrap=True)
    tabla.add_column("Producto")
    tabla.add_column("Precio", justify="right")
    tabla.add_column("Cantidad", justify="right")
    tabla.add_column("Total", justify="right", style="bold green")
    tabla.add_column("Estado")
    for venta in ventas:
        tabla.add_row(
            str(venta.id), venta.fecha, Text(venta.producto), formatear_dinero(venta.precio_centavos),
            str(venta.cantidad), formatear_dinero(venta.total_centavos), "Anulada" if venta.anulada_en else "Vigente",
        )
    consola.print(tabla)
    total = sum(venta.total_centavos for venta in ventas if not venta.anulada_en)
    consola.print(f"Total de ventas vigentes · {formatear_dinero(total)}")


def pedir_campo(etiqueta, validar, **opciones):
    while True:
        texto = Prompt.ask(etiqueta, console=consola, **opciones)
        try:
            validar(texto)
            return texto
        except ErrorCampo as error:
            consola.print(Text(str(error), style="red"))


def registrar(tienda):
    producto = pedir_campo("Producto", nombre_producto)
    precio = pedir_campo("Precio unitario", precio_en_centavos)
    cantidad = pedir_campo("Cantidad", cantidad_entera, default="1")
    ultimo = tienda.precios_recientes().get(texto_busqueda(nombre_producto(producto)))
    while True:
        try:
            total = total_en_centavos(precio, cantidad)
        except ErrorCampo as error:
            consola.print(Text(str(error), style="red"))
            cantidad = pedir_campo("Cantidad", cantidad_entera)
            continue

        avisos = avisos_venta(precio_en_centavos(precio), cantidad_entera(cantidad), ultimo[1] if ultimo else None)
        if avisos:
            consola.print(Text(f"Revisa el total de {formatear_dinero(total)}", style="yellow"))
            for _, mensaje in avisos:
                consola.print(Text(mensaje, style="yellow"))
            if not Confirm.ask("¿Guardar la venta?", default=False, console=consola):
                if avisos[0][0] == "cantidad":
                    cantidad = pedir_campo("Cantidad", cantidad_entera)
                else:
                    precio = pedir_campo("Precio unitario", precio_en_centavos)
                continue

        venta = tienda.registrar_venta(producto, precio, cantidad)
        consola.print(Text(f"Venta #{venta.id} registrada · {venta.producto} · {formatear_dinero(venta.total_centavos)}", style="green"))
        return


def menu(tienda):
    while True:
        consola.print(Panel.fit("Sistema Tienda", border_style="cyan"))
        consola.print("1 · Registrar venta\n2 · Ver historial\n3 · Salir")
        opcion = Prompt.ask("Opción", choices=["1", "2", "3"], console=consola)
        if opcion == "3":
            return

        try:
            if opcion == "1":
                registrar(tienda)
            else:
                mostrar_historial(tienda)
        except (ValueError, ErrorDatos) as error:
            consola.print(Text(str(error), style="red"))
        Prompt.ask("Presiona Enter para continuar", console=consola)


if __name__ == "__main__":
    try:
        menu(GestorVentas())
    except ErrorDatos as error:
        consola.print(Text(str(error), style="red"))
        raise SystemExit(1) from error
    except (KeyboardInterrupt, EOFError):
        consola.print("\nSistema Tienda cerrado.")
