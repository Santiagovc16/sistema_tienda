from gestor_ventas import GestorVentas

def menu():
    tienda = GestorVentas()
    
    while True:
        print("\n=== SISTEMA DE VENTAS PY ===")
        print("1. Registrar nueva venta")
        print("2. Ver ventas")
        print("3. Salir")
        
        opcion = input("Elige una opción: ")

        if opcion == '1':
            prod = input("Nombre del producto: ")
            prec = input("Precio unitario: ")
            cant = input("Cantidad: ")
            try:
                tienda.registrar_venta(prod, prec, cant)
            except ValueError:
                print("❌ Error: El precio y la cantidad deben ser números.")
        
        elif opcion == '2':
            tienda.mostrar_ventas_dia()
            
        elif opcion == '3':
            print("Saliendo del sistema...")
            break
        else:
            print("Opción no válida.")

if __name__ == "__main__":
    menu()