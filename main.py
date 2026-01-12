import os
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.prompt import Prompt
from rich import print as rprint
from gestor_ventas import GestorVentas

# Inicializamos la consola de diseño
console = Console()
tienda = GestorVentas()

def limpiar_pantalla():
    os.system('cls' if os.name == 'nt' else 'clear')

def mostrar_encabezado():
    limpiar_pantalla()
    rprint(Panel.fit("[bold cyan]🏪 SISTEMA POS PYTHON v0.2[/bold cyan]", border_style="blue"))

def ver_ventas_elegante():
    if not tienda.ventas:
        console.print("[yellow]⚠ No hay ventas registradas hoy.[/yellow]")
        return

    # Creamos una tabla gráfica
    tabla = Table(title="Historial de Ventas")

    tabla.add_column("Fecha", style="cyan", no_wrap=True)
    tabla.add_column("Producto", style="magenta")
    tabla.add_column("Precio", justify="right", style="green")
    tabla.add_column("Cant.", justify="right", style="white")
    tabla.add_column("Total", justify="right", style="bold green")

    total_dia = 0
    for v in tienda.ventas:
        tabla.add_row(
            v['fecha'], 
            v['producto'], 
            f"${v['precio']}", 
            str(v['cantidad']), 
            f"${v['total']}"
        )
        total_dia += v['total']

    console.print(tabla)
    rprint(f"\n[bold green]💰 TOTAL ACUMULADO DEL DÍA: ${total_dia}[/bold green]\n")

def menu():
    while True:
        mostrar_encabezado()
        
        rprint("[1] 🛒 Registrar nueva venta")
        rprint("[2] 📄 Ver historial de ventas")
        rprint("[3] ❌ Salir")
        
        opcion = Prompt.ask("\n[bold orange1]Elige una opción[/bold orange1]", choices=["1", "2", "3"])

        if opcion == '1':
            limpiar_pantalla()
            rprint(Panel("[bold]🛒 NUEVA VENTA[/bold]", style="green"))
            prod = Prompt.ask("Nombre del producto")
            prec = Prompt.ask("Precio unitario")
            cant = Prompt.ask("Cantidad")
            try:
                tienda.registrar_venta(prod, prec, cant)
                rprint(f"[bold green]✅ Venta de {prod} registrada con éxito![/bold green]")
                Prompt.ask("\nPresiona Enter para continuar...")
            except ValueError:
                rprint("[bold red]❌ Error: Precio y Cantidad deben ser números.[/bold red]")
                Prompt.ask("Presiona Enter para intentar de nuevo...")
        
        elif opcion == '2':
            limpiar_pantalla()
            ver_ventas_elegante()
            Prompt.ask("Presiona Enter para volver al menú...")
            
        elif opcion == '3':
            rprint("[bold red]👋 Cerrando sistema... ¡Hasta luego![/bold red]")
            break

if __name__ == "__main__":
    menu()