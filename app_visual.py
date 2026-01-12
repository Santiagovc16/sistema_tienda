import customtkinter as ctk
from gestor_ventas import GestorVentas
from tkinter import messagebox

# Configuración inicial de diseño (Modo oscuro y color azul)
ctk.set_appearance_mode("Dark")  
ctk.set_default_color_theme("blue")

class TiendaApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Configuración de la ventana principal
        self.title("Sistema POS - Tienda V1.0")
        self.geometry("800x600")
        self.tienda = GestorVentas()  # Conectamos con tu "cerebro" de ventas

        # --- CREACIÓN DE PESTAÑAS ---
        self.tabview = ctk.CTkTabview(self, width=750, height=550)
        self.tabview.pack(padx=20, pady=20)

        self.tab_ventas = self.tabview.add("🛒 Nueva Venta")
        self.tab_historial = self.tabview.add("📄 Historial")
        self.tab_stats = self.tabview.add("📊 Estadísticas")

        # ==========================================
        # PESTAÑA 1: REGISTRAR VENTA
        # ==========================================
        self.label_titulo = ctk.CTkLabel(self.tab_ventas, text="Registrar Producto", font=("Arial", 20, "bold"))
        self.label_titulo.pack(pady=10)

        # Entradas de texto
        self.entry_producto = ctk.CTkEntry(self.tab_ventas, placeholder_text="Nombre del Producto", width=300)
        self.entry_producto.pack(pady=10)

        self.entry_precio = ctk.CTkEntry(self.tab_ventas, placeholder_text="Precio Unitario ($)", width=300)
        self.entry_precio.pack(pady=10)

        self.entry_cantidad = ctk.CTkEntry(self.tab_ventas, placeholder_text="Cantidad", width=300)
        self.entry_cantidad.pack(pady=10)

        # Botón grande de registrar
        self.btn_guardar = ctk.CTkButton(self.tab_ventas, text="✅ Registrar Venta", command=self.registrar_venta_visual, width=200, height=40, fg_color="green")
        self.btn_guardar.pack(pady=20)

        self.label_estado = ctk.CTkLabel(self.tab_ventas, text="", text_color="yellow")
        self.label_estado.pack(pady=5)

        # ==========================================
        # PESTAÑA 2: HISTORIAL
        # ==========================================
        self.btn_actualizar = ctk.CTkButton(self.tab_historial, text="🔄 Actualizar Lista", command=self.cargar_historial)
        self.btn_actualizar.pack(pady=10)

        self.textbox_historial = ctk.CTkTextbox(self.tab_historial, width=700, height=400)
        self.textbox_historial.pack(pady=10)

        # ==========================================
        # PESTAÑA 3: ESTADÍSTICAS Y PROMEDIOS
        # ==========================================
        self.btn_calc_stats = ctk.CTkButton(self.tab_stats, text="🔄 Calcular Estadísticas", command=self.calcular_estadisticas)
        self.btn_calc_stats.pack(pady=20)

        self.lbl_total_ventas = ctk.CTkLabel(self.tab_stats, text="Total Vendido: $0", font=("Arial", 24))
        self.lbl_total_ventas.pack(pady=10)

        self.lbl_promedio = ctk.CTkLabel(self.tab_stats, text="Promedio por venta: $0", font=("Arial", 24))
        self.lbl_promedio.pack(pady=10)
        
        self.lbl_conteo = ctk.CTkLabel(self.tab_stats, text="Ventas totales realizadas: 0", font=("Arial", 18))
        self.lbl_conteo.pack(pady=10)

    # --- FUNCIONES LÓGICAS ---
    def registrar_venta_visual(self):
        prod = self.entry_producto.get()
        prec = self.entry_precio.get()
        cant = self.entry_cantidad.get()

        if not prod or not prec or not cant:
            self.label_estado.configure(text="❌ Faltan datos", text_color="red")
            return

        try:
            # Usamos tu lógica original
            self.tienda.registrar_venta(prod, prec, cant)
            
            # Limpiamos los campos
            self.entry_producto.delete(0, 'end')
            self.entry_precio.delete(0, 'end')
            self.entry_cantidad.delete(0, 'end')
            
            self.label_estado.configure(text=f"✅ ¡{prod} vendido correctamente!", text_color="green")
            
            # Actualizamos las otras pestañas automáticamente
            self.cargar_historial()
            self.calcular_estadisticas()

        except ValueError:
            self.label_estado.configure(text="❌ El precio y cantidad deben ser números", text_color="red")

    def cargar_historial(self):
        self.textbox_historial.delete("0.0", "end") # Limpiar caja
        texto_completo = ""
        
        if not self.tienda.ventas:
            texto_completo = "No hay ventas registradas todavía."
        else:
            for v in reversed(self.tienda.ventas): # Reversed para ver la más reciente arriba
                texto_completo += f"📅 {v['fecha']} | 📦 {v['producto']} (x{v['cantidad']}) | 💰 ${v['total']}\n"
                texto_completo += "-"*60 + "\n"
        
        self.textbox_historial.insert("0.0", texto_completo)

    def calcular_estadisticas(self):
        ventas = self.tienda.ventas
        if not ventas:
            return

        total_dinero = sum(v['total'] for v in ventas)
        cantidad_ventas = len(ventas)
        promedio = total_dinero / cantidad_ventas if cantidad_ventas > 0 else 0

        self.lbl_total_ventas.configure(text=f"💰 Total Ingresos: ${total_dinero:,.2f}")
        self.lbl_promedio.configure(text=f"📈 Promedio por venta: ${promedio:,.2f}")
        self.lbl_conteo.configure(text=f"🛒 Cantidad de transacciones: {cantidad_ventas}")

if __name__ == "__main__":
    app = TiendaApp()
    app.mainloop()