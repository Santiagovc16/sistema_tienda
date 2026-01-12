import json
import os
from datetime import datetime

class GestorVentas:
    def __init__(self, archivo='datos/ventas.json'):
        self.archivo = archivo
        self.ventas = self._cargar_datos()

    def _cargar_datos(self):
        # Si el archivo no existe, creamos una lista vacía
        if not os.path.exists(self.archivo):
            return []
        try:
            with open(self.archivo, 'r') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _guardar_datos(self):
        # Nos aseguramos de que la carpeta exista
        os.makedirs(os.path.dirname(self.archivo), exist_ok=True)
        with open(self.archivo, 'w') as f:
            json.dump(self.ventas, f, indent=4)

    def registrar_venta(self, producto, precio, cantidad):
        venta = {
            "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "producto": producto,
            "precio": float(precio),
            "cantidad": int(cantidad),
            "total": float(precio) * int(cantidad)
        }
        self.ventas.append(venta)
        self._guardar_datos()
        print(f"✅ Venta registrada: {producto} - Total: ${venta['total']}")

    def mostrar_ventas_dia(self):
        if not self.ventas:
            print("📭 No hay ventas registradas aún.")
            return

        print("\n--- HISTORIAL DE VENTAS ---")
        total_dia = 0
        for v in self.ventas:
            print(f"[{v['fecha']}] {v['producto']} (x{v['cantidad']}) - ${v['total']}")
            total_dia += v['total']
        print(f"\n💰 TOTAL ACUMULADO: ${total_dia}")
        print("---------------------------")