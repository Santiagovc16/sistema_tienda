from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table
from rich.text import Text

from gestor_ventas import ErrorDatos, GestorVentas, formatear_dinero

consola = Console()


def mostrar_historial(tienda):
    ventas = tienda.consultar()
    if not ventas:
        consola.print("Todavía no hay ventas.", style="yellow")
        return

    tabla = Table(title="Historial de ventas", box=box.ROUNDED)
    tabla.add_column("Fecha", style="cyan", no_wrap=True)
    tabla.add_column("Producto")
    tabla.add_column("Precio", justify="right")
    tabla.add_column("Cantidad", justify="right")
    tabla.add_column("Total", justify="right", style="bold green")
    for venta in ventas:
        tabla.add_row(
            venta.fecha, Text(venta.producto), formatear_dinero(venta.precio_centavos),
            str(venta.cantidad), formatear_dinero(venta.total_centavos),
        )
    consola.print(tabla)
    consola.print(f"Total del historial · {formatear_dinero(sum(venta.total_centavos for venta in ventas))}")


def menu(tienda):
    while True:
        consola.print(Panel.fit("Sistema Tienda", border_style="cyan"))
        consola.print("1 · Registrar venta\n2 · Ver historial\n3 · Salir")
        opcion = Prompt.ask("Opción", choices=["1", "2", "3"], console=consola)
        if opcion == "3":
            return

        try:
            if opcion == "1":
                producto = Prompt.ask("Producto", console=consola)
                precio = Prompt.ask("Precio unitario", console=consola)
                cantidad = Prompt.ask("Cantidad", default="1", console=consola)
                venta = tienda.registrar_venta(producto, precio, cantidad)
                consola.print(Text(f"Venta registrada · {venta.producto} · {formatear_dinero(venta.total_centavos)}", style="green"))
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
