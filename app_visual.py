from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import json
import sys
from pathlib import Path
from tkinter import Canvas, Frame, Misc, StringVar, filedialog, messagebox, ttk

import customtkinter as ctk

from exportacion_excel import exportar_ventas_excel
from gestor_ventas import (
    METODOS_PAGO, PAGO_SIN_REGISTRAR, ErrorCampo, ErrorDatos, GestorVentas, avisos_venta, cantidad_entera,
    formatear_dinero, formatear_fecha, nombre_producto, precio_en_centavos, texto_busqueda, total_en_centavos,
    validar_motivo,
)
from importacion_excel import leer_ventas_excel
from panel_cobro import PanelCobro
from restauracion import leer_respaldo
from vista_cierre import VistaCierre
from vista_inventario import VistaInventario

FONDO = "#eef3f8"
BLANCO = "#ffffff"
BORDE = "#dce5ed"
TEXTO = "#132339"
SUAVE = "#4b6073"
AZUL_OSCURO = "#13263b"
VERDE = "#08776e"
VERDE_HOVER = "#065e57"
VERDE_CLARO = "#e0f5ee"
ESCALA = "#edf3f8"
ERROR = "#a12c2b"
PERIODOS = {"Hoy": 1, "Últimos 7 días": 7, "Últimos 30 días": 30, "Todo": None}
POR_PAGINA = 50
ESTADOS_HISTORIAL = ("Todas", "Vigentes", "Anuladas", "Papelera")


class TiendaApp(ctk.CTk):
    def __init__(self, tienda=None):
        self.tienda = tienda if tienda is not None else GestorVentas()
        ctk.set_appearance_mode("light")
        super().__init__(fg_color=FONDO)
        self.title("Sistema Tienda v1.6.0")
        icono = Path(__file__).resolve().parent / "recursos" / "SistemaTienda.ico"
        if sys.platform == "win32" and icono.is_file():
            self.iconbitmap(str(icono))
        self.geometry("1130x730")
        self.minsize(875, 610)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.pantalla = ""
        self.pagina = 0
        self._busqueda_pendiente = None
        self._historial = []
        self._ventas_en_pagina = {}
        self._movimientos = []
        self._precios_recientes = {}
        self._campos_con_error = set()
        self._guardando = False
        self.vistas = {}
        self.navegacion = {}

        self._crear_sidebar()
        cuerpo = ctk.CTkFrame(self, fg_color="transparent")
        cuerpo.grid(row=0, column=1, sticky="nsew", padx=28, pady=(18, 12))
        cuerpo.grid_columnconfigure(0, weight=1)
        cuerpo.grid_rowconfigure(1, weight=1)

        encabezado = ctk.CTkFrame(cuerpo, fg_color="transparent")
        encabezado.grid(row=0, column=0, sticky="ew", pady=(0, 17))
        encabezado.grid_columnconfigure(0, weight=1)
        self.titulo = self._texto(encabezado, "", 28, negrita=True)
        self.titulo.grid(row=0, column=0, sticky="w")
        self.descripcion = self._texto(encabezado, "", 13, SUAVE)
        self.descripcion.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self._texto(encabezado, date.today().strftime("%d/%m/%Y"), 13, SUAVE, negrita=True).grid(
            row=0, column=1, rowspan=2, sticky="e", padx=(14, 0)
        )

        contenedor = ctk.CTkFrame(cuerpo, fg_color="transparent")
        contenedor.grid(row=1, column=0, sticky="nsew")
        contenedor.grid_columnconfigure(0, weight=1)
        contenedor.grid_rowconfigure(0, weight=1)
        for nombre in ("Caja", "Historial", "Resumen"):
            vista = ctk.CTkFrame(contenedor, fg_color="transparent")
            vista.grid(row=0, column=0, sticky="nsew")
            self.vistas[nombre] = vista

        self._configurar_tabla()
        self.cierre_caja = VistaCierre(contenedor, self)
        self.cierre_caja.grid(row=0, column=0, sticky="nsew")
        self.vistas["Cierre de caja"] = self.cierre_caja
        self.inventario = VistaInventario(contenedor, self)
        self.inventario.grid(row=0, column=0, sticky="nsew")
        self.vistas["Inventario"] = self.inventario
        self._crear_caja(self.vistas["Caja"])
        self._crear_historial(self.vistas["Historial"])
        self._crear_resumen(self.vistas["Resumen"])

        self.estado = self._texto(cuerpo, "", 13, SUAVE, wraplength=620, justify="left")
        self.estado.grid(row=2, column=0, sticky="w", pady=(7, 0))
        for tecla, vista in (("F2", "Caja"), ("F3", "Historial"), ("F4", "Resumen"), ("F5", "Inventario"), ("F6", "Cierre de caja")):
            self.bind(f"<{tecla}>", lambda evento, nombre=vista: self.abrir(nombre))
        self.inventario.leer_preferencias(buscar_descargas=tienda is None)
        self.abrir("Caja")
        self._estado("Las ventas se guardan en este equipo.")
        self._sondeo_inventario = self.after(2000, self._sondear_inventario)

    def _sondear_inventario(self):
        self.inventario.sondear()
        self._sondeo_inventario = self.after(2000, self._sondear_inventario)

    def destroy(self):
        self.after_cancel(self._sondeo_inventario)
        super().destroy()

    @staticmethod
    def _texto(padre, texto, tamaño=14, color=TEXTO, negrita=False, **opciones):
        fuente = ("Segoe UI", tamaño, "bold" if negrita else "normal")
        return ctk.CTkLabel(padre, text=texto, text_color=color, font=fuente, **opciones)

    @staticmethod
    def _tarjeta(padre, **opciones):
        return ctk.CTkFrame(padre, fg_color=BLANCO, border_color=BORDE, border_width=1, corner_radius=14, **opciones)

    @staticmethod
    def _boton(padre, texto, comando, principal=False, **opciones):
        colores = (VERDE, VERDE_HOVER, BLANCO) if principal else (ESCALA, "#dae7f1", TEXTO)
        boton = ctk.CTkButton(
            padre, text=texto, command=comando, height=38, corner_radius=8,
            fg_color=colores[0], hover_color=colores[1], text_color=colores[2],
            font=("Segoe UI", 13, "bold"), **opciones,
        )
        def activar(evento):
            if boton.cget("state") != "disabled":
                boton.invoke()
            return "break"

        Frame.configure(boton, takefocus=True)
        Misc.bind(boton, "<KeyPress-space>", activar, add="+")
        Misc.bind(boton, "<Return>", activar, add="+")
        Misc.bind(boton, "<FocusIn>", lambda evento: boton.configure(border_width=2, border_color=VERDE), add="+")
        Misc.bind(boton, "<FocusOut>", lambda evento: boton.configure(border_width=0), add="+")
        return boton

    def _crear_sidebar(self):
        lateral = ctk.CTkFrame(self, width=180, fg_color=AZUL_OSCURO, corner_radius=0)
        lateral.grid(row=0, column=0, sticky="ns")
        lateral.grid_propagate(False)
        lateral.grid_columnconfigure(0, weight=1)
        lateral.grid_rowconfigure(7, weight=1)

        marca = ctk.CTkFrame(lateral, fg_color="transparent")
        marca.grid(row=0, column=0, sticky="ew", padx=16, pady=(22, 30))
        símbolo = self._texto(marca, "ST", 14, AZUL_OSCURO, negrita=True, width=36, height=36,
                             fg_color="#a5e8d6", corner_radius=8)
        símbolo.grid(row=0, column=0)
        self._texto(marca, "Sistema Tienda", 14, BLANCO, negrita=True).grid(row=0, column=1, padx=(8, 0))

        self._texto(lateral, "PUNTO DE VENTA", 11, "#b0c5d7", negrita=True).grid(
            row=1, column=0, sticky="w", padx=17, pady=(0, 7)
        )
        for fila, (nombre, tecla) in enumerate((
            ("Caja", "F2"), ("Inventario", "F5"), ("Historial", "F3"), ("Resumen", "F4"), ("Cierre de caja", "F6"),
        ), 2):
            boton = self._boton(lateral, f"{nombre}   ·   {tecla}", lambda vista=nombre: self.abrir(vista),
                                anchor="w")
            boton.configure(fg_color="transparent", hover_color="#25445f", text_color="#dbe8f6")
            boton.grid(row=fila, column=0, sticky="ew", padx=11, pady=3)
            self.navegacion[nombre] = boton

        acciones = (
            ("Importar Excel", self.importar_excel), ("Crear respaldo", self.crear_respaldo),
            ("Restaurar respaldo", self.restaurar_respaldo),
        )
        for fila, (texto, comando) in enumerate(acciones, 8):
            boton = self._boton(lateral, texto, comando, width=150)
            boton.configure(fg_color="#28445d", hover_color="#345771", text_color=BLANCO)
            boton.grid(row=fila, column=0, padx=12, pady=(0, 20 if fila == 7 + len(acciones) else 8), sticky="ew")

    def _entrada(self, padre, variable, ejemplo):
        return ctk.CTkEntry(
            padre, textvariable=variable, placeholder_text=ejemplo,
            height=39, fg_color=BLANCO, border_color=BORDE,
            text_color=TEXTO, font=("Segoe UI", 14), corner_radius=8,
        )

    def _crear_caja(self, vista):
        vista.grid_columnconfigure(0, weight=3, uniform="caja")
        vista.grid_columnconfigure(1, weight=2, uniform="caja")
        vista.grid_rowconfigure(0, weight=1)

        formulario = self._tarjeta(vista)
        formulario.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        formulario.grid_columnconfigure((0, 1), weight=1, uniform="campo")
        self._texto(formulario, "Datos de la venta", 19, negrita=True).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=18, pady=(17, 11)
        )

        self.producto = StringVar(self)
        self.precio = StringVar(self)
        self.cantidad = StringVar(self, value="1")
        self.entry_producto = self._entrada(formulario, self.producto, "Nombre del producto")
        self.entry_precio = self._entrada(formulario, self.precio, "12.500,00")
        self.entry_cantidad = self._entrada(formulario, self.cantidad, "1")
        self._texto(formulario, "Producto", 13, negrita=True).grid(row=1, column=0, sticky="w", padx=18)
        self.entry_producto.grid(row=2, column=0, columnspan=2, sticky="ew", padx=18, pady=(5, 0))
        error_producto = self._texto(formulario, "", 12, ERROR, wraplength=280, justify="left", height=18)
        error_producto.grid(row=3, column=0, columnspan=2, sticky="w", padx=18)
        self.sugerencia = self._boton(formulario, "", self._usar_sugerencia, anchor="w")
        self.sugerencia.grid(row=4, column=0, columnspan=2, sticky="ew", padx=18, pady=(0, 6))
        self.sugerencia.grid_remove()
        self._opcion_sugerida = None
        self._texto(formulario, "Precio unitario", 13, negrita=True).grid(row=5, column=0, sticky="w", padx=18)
        self._texto(formulario, "Cantidad", 13, negrita=True).grid(row=5, column=1, sticky="w", padx=8)
        self.entry_precio.grid(row=6, column=0, sticky="ew", padx=(18, 8), pady=(5, 0))
        self.entry_cantidad.grid(row=6, column=1, sticky="ew", padx=(8, 18), pady=(5, 0))
        error_precio = self._texto(formulario, "", 12, ERROR, wraplength=141, justify="left", height=20)
        error_precio.grid(row=7, column=0, sticky="nw", padx=(18, 8), pady=(2, 8))
        error_cantidad = self._texto(formulario, "", 12, ERROR, wraplength=141, justify="left", height=20)
        error_cantidad.grid(row=7, column=1, sticky="nw", padx=(8, 18), pady=(2, 8))

        self.campos_caja = {
            "producto": (self.entry_producto, self.producto, nombre_producto, error_producto),
            "precio": (self.entry_precio, self.precio, precio_en_centavos, error_precio),
            "cantidad": (self.entry_cantidad, self.cantidad, cantidad_entera, error_cantidad),
        }
        for campo, (entrada, variable, _, _) in self.campos_caja.items():
            entrada.bind("<FocusOut>", lambda evento, clave=campo: self._validar_al_salir(clave))
            variable.trace_add("write", lambda *_, clave=campo: self._campo_editado(clave))

        total = ctk.CTkFrame(formulario, fg_color=VERDE_CLARO, corner_radius=9)
        total.grid(row=8, column=0, columnspan=2, sticky="ew", padx=18, pady=(1, 5))
        total.grid_columnconfigure(0, weight=1)
        self._texto(total, "Total de la venta", 13, negrita=True).grid(row=0, column=0, sticky="w", padx=12, pady=10)
        self.total_caja = self._texto(total, "—", 20, VERDE_HOVER, negrita=True)
        self.total_caja.grid(row=0, column=1, sticky="e", padx=12, pady=10)

        self.cobro = PanelCobro(formulario, self)
        self.cobro.grid(row=9, column=0, columnspan=2, sticky="ew", padx=18, pady=(0, 5))
        self.cobro.entrada.bind("<Return>", lambda _: self.registrar())
        self.guardar = self._boton(formulario, "Registrar venta", self.registrar, principal=True)
        self.guardar.grid(row=10, column=0, columnspan=2, sticky="ew", padx=18, pady=(0, 5))
        self.error_caja = self._texto(formulario, "", 12, ERROR, wraplength=315, justify="left")
        self.error_caja.grid(row=11, column=0, columnspan=2, sticky="w", padx=18, pady=(0, 8))

        self.entry_producto.bind("<Return>", lambda evento: self._avanzar_campo("producto", "precio"))
        self.entry_precio.bind("<Return>", lambda evento: self._avanzar_campo("precio", "cantidad"))
        self.entry_cantidad.bind("<Return>", lambda evento: self.registrar())

        jornada = self._tarjeta(vista)
        jornada.grid(row=0, column=1, sticky="nsew")
        jornada.grid_columnconfigure(0, weight=1)
        self._texto(jornada, "Ventas de hoy", 18, negrita=True).grid(row=0, column=0, sticky="w", padx=17, pady=(17, 2))
        self.total_hoy = self._texto(jornada, formatear_dinero(0), 23, VERDE_HOVER, negrita=True)
        self.total_hoy.grid(row=1, column=0, sticky="w", padx=17)
        self.conteo_hoy = self._texto(jornada, "", 12, SUAVE)
        self.conteo_hoy.grid(row=2, column=0, sticky="w", padx=17)
        ctk.CTkFrame(jornada, height=1, fg_color=BORDE).grid(row=3, column=0, sticky="ew", padx=17, pady=13)
        self._texto(jornada, "Ventas recientes de hoy", 13, negrita=True).grid(row=4, column=0, sticky="w", padx=17)
        self.recientes = ctk.CTkFrame(jornada, fg_color="transparent")
        self.recientes.grid(row=5, column=0, sticky="nsew", padx=17, pady=(3, 9))
        self.recientes.grid_columnconfigure(0, weight=1)
        self._boton(jornada, "Ver historial", lambda: self.abrir("Historial")).grid(
            row=6, column=0, sticky="ew", padx=17, pady=(2, 5)
        )
        self._boton(jornada, "Venta de inventario", self.inventario.mostrar_carrito).grid(
            row=7, column=0, sticky="ew", padx=17, pady=(2, 14)
        )

    def _configurar_tabla(self):
        estilo = ttk.Style(self)
        estilo.theme_use("clam")
        estilo.configure("Tienda.Treeview", rowheight=34, background=BLANCO,
                         fieldbackground=BLANCO, foreground=TEXTO, borderwidth=0, font=("Segoe UI", 10))
        estilo.configure("Tienda.Treeview.Heading", relief="flat", borderwidth=0, padding=(8, 8),
                         background="#eaf0f6", foreground=TEXTO, font=("Segoe UI", 10, "bold"))
        estilo.map("Tienda.Treeview", background=[("selected", "#cfeee6")], foreground=[("selected", TEXTO)])
        estilo.map("Tienda.Treeview.Heading", background=[("active", "#eaf0f6")])

    def _crear_historial(self, vista):
        vista.grid_columnconfigure(0, weight=1)
        vista.grid_rowconfigure(2, weight=1)
        herramientas = ctk.CTkFrame(vista, fg_color="transparent")
        herramientas.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        herramientas.grid_columnconfigure(0, weight=1)

        self.buscar = StringVar(self)
        self.buscar.trace_add("write", self._programar_busqueda)
        self._texto(herramientas, "Producto o número de venta", 12, negrita=True).grid(row=0, column=0, sticky="w")
        entrada = self._entrada(herramientas, self.buscar, "Ejemplo Café o #42")
        entrada.grid(row=1, column=0, sticky="ew", padx=(0, 10), pady=(3, 0))
        self._texto(herramientas, "Período", 12, negrita=True).grid(row=0, column=1, sticky="w")
        self.periodo_historial = self._periodos(herramientas, "Todo", self._recargar_historial)
        self.periodo_historial.grid(row=1, column=1, sticky="e", pady=(3, 0))
        self._texto(herramientas, "Estado", 12, negrita=True).grid(row=0, column=2, sticky="w", padx=(8, 0))
        self.estado_historial = self._periodos(herramientas, "Todas", self._recargar_historial, ESTADOS_HISTORIAL, ancho=104)
        self.estado_historial.grid(row=1, column=2, sticky="e", padx=(8, 0), pady=(3, 0))
        self._texto(herramientas, "Pago", 12, negrita=True).grid(row=0, column=3, sticky="w", padx=(8, 0))
        self.pago_historial = self._periodos(
            herramientas, "Todos", self._recargar_historial, ("Todos", *METODOS_PAGO, PAGO_SIN_REGISTRAR), ancho=122,
        )
        self.pago_historial.grid(row=1, column=3, sticky="e", padx=(8, 0), pady=(3, 0))
        self._boton(herramientas, "Actualizar", self._recargar_historial, width=79).grid(
            row=1, column=4, sticky="e", padx=(7, 0), pady=(3, 0)
        )

        acciones = ctk.CTkFrame(vista, fg_color="transparent")
        acciones.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        acciones.grid_columnconfigure(0, weight=1)
        self.seleccion_historial = self._texto(acciones, "Selecciona una venta", 12, SUAVE)
        self.seleccion_historial.grid(row=0, column=0, sticky="w")
        self.detalle = self._boton(acciones, "Ver detalle", self._abrir_detalle, width=95, state="disabled")
        self.detalle.grid(row=0, column=1, padx=(4, 0))
        self.boton_corregir = self._boton(acciones, "Corregir venta", self._abrir_correccion, width=100, state="disabled")
        self.boton_corregir.grid(row=0, column=2, padx=(4, 0))
        self.boton_papelera = self._boton(acciones, "Eliminar venta", self._gestionar_papelera, width=112, state="disabled")
        self.boton_papelera.grid(row=0, column=3, padx=(4, 0))
        self.boton_excel = self._boton(acciones, "Exportar Excel", self.exportar_excel, width=108, state="disabled")
        self.boton_excel.grid(row=0, column=4, padx=(4, 0))

        tarjeta = self._tarjeta(vista)
        tarjeta.grid(row=2, column=0, sticky="nsew")
        tarjeta.grid_columnconfigure(0, weight=1)
        tarjeta.grid_rowconfigure(0, weight=1)
        columnas = ("fecha", "producto", "precio", "cantidad", "total", "estado", "pago")
        self.tabla = ttk.Treeview(tarjeta, columns=columnas, show="headings", style="Tienda.Treeview",
                                  selectmode="browse", height=5)
        self.tabla.grid(row=0, column=0, sticky="nsew", padx=(11, 0), pady=11)
        for nombre, titulo, ancho in zip(columnas, ("Fecha y hora", "Producto", "P. unitario", "Cant.", "Total", "Estado", "Pago"),
                                        (113, 115, 82, 44, 88, 82, 90)):
            alineacion = "e" if nombre in ("precio", "cantidad", "total") else "w"
            self.tabla.heading(nombre, text=titulo, anchor=alineacion)
            self.tabla.column(nombre, width=ancho, minwidth=ancho // 2, anchor=alineacion, stretch=nombre == "producto")
        self.tabla.tag_configure("alterno", background="#f3f7fb")
        self.tabla.tag_configure("anulada", foreground=ERROR, background="#fff0ef")
        self.tabla.bind("<<TreeviewSelect>>", lambda evento: self._actualizar_detalle())
        self.tabla.bind("<Double-1>", lambda evento: self._abrir_detalle() if self.tabla.identify_row(evento.y) else None)
        self.tabla.bind("<Return>", lambda evento: self._abrir_detalle())
        barra = ttk.Scrollbar(tarjeta, orient="vertical", command=self.tabla.yview)
        barra.grid(row=0, column=1, sticky="ns", padx=(0, 8), pady=11)
        self.tabla.configure(yscrollcommand=barra.set)

        pie = ctk.CTkFrame(vista, fg_color="transparent")
        pie.grid(row=3, column=0, sticky="ew", pady=(9, 0))
        pie.grid_columnconfigure(0, weight=1)
        self.resultados = self._texto(pie, "", 12, SUAVE, wraplength=390, justify="left")
        self.resultados.grid(row=0, column=0, sticky="w")
        self.anterior = self._boton(pie, "Anterior", lambda: self._mover_pagina(-1), width=78)
        self.anterior.grid(row=0, column=1, padx=(4, 0))
        self.siguiente = self._boton(pie, "Siguiente", lambda: self._mover_pagina(1), width=78)
        self.siguiente.grid(row=0, column=2, padx=(4, 0))

    @staticmethod
    def _periodos(padre, inicial, al_seleccionar, valores=PERIODOS, ancho=132):
        opciones = ctk.CTkOptionMenu(
            padre, values=list(valores), command=lambda _: al_seleccionar(), height=38, width=ancho,
            fg_color="#e5edf5", button_color="#d6e4ee", button_hover_color="#c5d8e7",
            text_color=TEXTO, dropdown_fg_color=BLANCO, dropdown_text_color=TEXTO,
            font=("Segoe UI", 13),
        )
        opciones.set(inicial)
        return opciones

    def _crear_resumen(self, vista):
        vista.grid_columnconfigure((0, 1, 2), weight=1, uniform="resumen")
        vista.grid_rowconfigure(2, weight=1)
        barra = ctk.CTkFrame(vista, fg_color="transparent")
        barra.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        barra.grid_columnconfigure(0, weight=1)
        self._texto(barra, "Período del resumen", 13, negrita=True).grid(row=0, column=0, sticky="w")
        self.periodo_resumen = self._periodos(barra, "Hoy", self._actualizar_resumen)
        self.periodo_resumen.grid(row=0, column=1, sticky="e")

        self.metricas = []
        for columna, titulo in enumerate(("Total vendido", "Ventas registradas", "Promedio por venta")):
            tarjeta = self._tarjeta(vista)
            tarjeta.grid(row=1, column=columna, sticky="nsew", padx=(0, 9) if columna < 2 else 0, pady=(0, 10))
            self._texto(tarjeta, titulo, 12, SUAVE, negrita=True).pack(anchor="w", padx=13, pady=(12, 0))
            cifra = self._texto(tarjeta, "", 21, TEXTO, negrita=True)
            cifra.pack(anchor="w", padx=13, pady=(3, 12))
            self.metricas.append(cifra)

        panel = self._tarjeta(vista)
        panel.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=(0, 9))
        panel.grid_rowconfigure(1, weight=1)
        panel.grid_columnconfigure(0, weight=1)
        self._texto(panel, "Ventas de los últimos 7 días", 15, negrita=True).grid(
            row=0, column=0, sticky="w", padx=13, pady=(11, 0)
        )
        self.grafico = Canvas(panel, bg=BLANCO, highlightthickness=0, width=240, height=140)
        self.grafico.grid(row=1, column=0, sticky="nsew", padx=10, pady=(2, 8))
        self.grafico.bind("<Configure>", lambda evento: self._dibujar_grafico())

        productos = self._tarjeta(vista)
        productos.grid(row=2, column=2, sticky="nsew")
        productos.grid_columnconfigure(0, weight=1)
        self._texto(productos, "Más vendidos", 15, negrita=True).grid(row=0, column=0, sticky="w", padx=13, pady=(11, 3))
        self.destacados = ctk.CTkFrame(productos, fg_color="transparent")
        self.destacados.grid(row=1, column=0, sticky="ew", padx=13, pady=(2, 10))
        self.destacados.grid_columnconfigure(0, weight=1)

    def _estado(self, mensaje, color=SUAVE):
        self.estado.configure(text=mensaje, text_color=color)

    def abrir(self, nombre):
        textos = {
            "Caja": ("Nueva venta", "Registra un producto y verifica el total antes de guardar."),
            "Inventario": ("Inventario y precios", "Consulta existencias y agrega productos a una venta."),
            "Historial": ("Historial de ventas", "Selecciona una venta para consultar, corregir o eliminar el registro."),
            "Resumen": ("Resumen de ventas", "Consulta ingresos, actividad y productos más vendidos."),
            "Cierre de caja": ("Cierre de caja", "Cuenta el efectivo y compara el resultado con los movimientos registrados."),
        }
        if nombre != self.pantalla:
            self._estado("")
        self.pantalla = nombre
        self.vistas[nombre].lift()
        self.titulo.configure(text=textos[nombre][0])
        self.descripcion.configure(text=textos[nombre][1])
        for vista, boton in self.navegacion.items():
            boton.configure(fg_color="#29465f" if vista == nombre else "transparent")

        if nombre == "Caja":
            self._cargar_precios()
            self._cargar_hoy()
            self.after_idle(self.entry_producto.focus_set)
        elif nombre == "Historial":
            self._recargar_historial()
        elif nombre == "Inventario":
            self.inventario.sondear()
            self.after_idle(self.inventario.entrada_buscar.focus_set)
        elif nombre == "Cierre de caja":
            self.cierre_caja.actualizar()
        else:
            self._actualizar_resumen()

    def _error_en_campo(self, campo, mensaje=""):
        entrada, _, _, etiqueta = self.campos_caja[campo]
        entrada.configure(border_color=ERROR if mensaje else BORDE)
        etiqueta.configure(text=mensaje)
        if mensaje:
            self._campos_con_error.add(campo)
        else:
            self._campos_con_error.discard(campo)

    def _validar_campo(self, campo):
        _, variable, validar, _ = self.campos_caja[campo]
        try:
            valor = validar(variable.get())
        except ErrorCampo as error:
            self._error_en_campo(campo, str(error))
            return None
        self._error_en_campo(campo)
        return valor

    def _validar_al_salir(self, campo):
        if self.campos_caja[campo][1].get().strip() or campo in self._campos_con_error:
            self._validar_campo(campo)

    def _avanzar_campo(self, campo, destino):
        if self._validar_campo(campo) is not None:
            self.campos_caja[destino][0].focus_set()
        return "break"

    def _campo_editado(self, campo):
        if campo in self._campos_con_error:
            self._validar_campo(campo)
        if not self._campos_con_error:
            self.error_caja.configure(text="")
        self._mostrar_sugerencia()
        try:
            monto = total_en_centavos(self.precio.get(), self.cantidad.get())
        except ValueError:
            self.cobro.actualizar(None)
            self.total_caja.configure(text="—")
        else:
            self.cobro.actualizar(monto)
            self.total_caja.configure(text=formatear_dinero(monto))

    def _cargar_precios(self):
        try:
            self._precios_recientes = self.tienda.precios_recientes()
        except ErrorDatos as error:
            self._estado(str(error), ERROR)
        self._mostrar_sugerencia()

    def _mostrar_sugerencia(self):
        clave = texto_busqueda(self.producto.get().strip())
        opcion = self._precios_recientes.get(clave)
        if opcion is None and len(clave) >= 2:
            opcion = next((datos for nombre, datos in self._precios_recientes.items() if nombre.startswith(clave)), None)
        if opcion:
            nombre, precio = opcion
            try:
                precio_ya_usado = precio_en_centavos(self.precio.get()) == precio
            except ErrorCampo:
                precio_ya_usado = False
            if clave != texto_busqueda(nombre) or not precio_ya_usado:
                self._opcion_sugerida = opcion
                etiqueta = f"Usar {self._nombre_corto(nombre, 21)} · {formatear_dinero(precio)}"
                self.sugerencia.configure(text=etiqueta)
                self.sugerencia.grid()
                return
        self._opcion_sugerida = None
        self.sugerencia.grid_remove()

    def _usar_sugerencia(self):
        if self._opcion_sugerida:
            nombre, precio = self._opcion_sugerida
            self.producto.set(nombre)
            self.precio.set(formatear_dinero(precio).removeprefix("$ "))
            self.entry_cantidad.focus_set()

    def registrar(self):
        if self._guardando:
            return False
        valores = {campo: self._validar_campo(campo) for campo in self.campos_caja}
        if self._campos_con_error:
            primero = next(campo for campo in self.campos_caja if campo in self._campos_con_error)
            self.campos_caja[primero][0].focus_set()
            self.error_caja.configure(text="Corrige los campos marcados para guardar.")
            return False

        self._guardando = True
        try:
            total = total_en_centavos(self.precio.get(), self.cantidad.get())
            self.cobro.actualizar(total)
            metodo, recibido, cambio = self.cobro.valores()
            articulo = self._precios_recientes.get(texto_busqueda(valores["producto"]))
            avisos = avisos_venta(valores["precio"], valores["cantidad"], articulo[1] if articulo else None)
            if avisos:
                detalles = "\n".join(mensaje for _, mensaje in avisos)
                pregunta = f"{valores['producto']} · {formatear_dinero(total)}\n\n{detalles}\n\n¿Guardar la venta?"
                if not messagebox.askyesno("Revisar venta", pregunta, default="no", parent=self):
                    self.campos_caja[avisos[0][0]][0].focus_set()
                    return False
            venta = self.tienda.registrar_venta(
                self.producto.get(), self.precio.get(), self.cantidad.get(), metodo_pago=metodo, recibido=recibido,
            )
        except ErrorCampo as error:
            if error.campo == "pago":
                self.cobro.aviso.configure(text=str(error), text_color=ERROR)
                self.cobro.entrada.focus_set()
                return False
            self._error_en_campo(error.campo, str(error))
            self.campos_caja[error.campo][0].focus_set()
            return False
        except ErrorDatos as error:
            self.error_caja.configure(text=str(error))
            return False
        finally:
            self._guardando = False

        self.producto.set("")
        self.precio.set("")
        self.cantidad.set("1")
        self.cobro.limpiar()
        producto = self._nombre_corto(venta.producto, 32)
        mensaje = f"Venta #{venta.id} · {producto} · {formatear_dinero(venta.total_centavos)} · {metodo}"
        if cambio:
            mensaje += f" · Cambio {formatear_dinero(cambio)}"
        self._estado(mensaje, VERDE_HOVER)
        self._cargar_hoy()
        self._cargar_precios()
        self.entry_producto.focus_set()
        return True

    @staticmethod
    def _nombre_corto(nombre, maximo=26):
        return nombre if len(nombre) <= maximo else nombre[:maximo - 1] + "…"

    def _cargar_hoy(self):
        hoy = date.today()
        try:
            ventas = self.tienda.consultar(hoy, hoy, solo_vigentes=True)
        except ErrorDatos as error:
            self._estado(str(error), ERROR)
            return
        self.total_hoy.configure(text=formatear_dinero(sum(venta.total_centavos for venta in ventas)))
        operaciones = len({venta.lote_id or venta.id for venta in ventas})
        self.conteo_hoy.configure(text="1 venta registrada" if operaciones == 1 else f"{operaciones} ventas registradas")
        for widget in self.recientes.winfo_children():
            widget.destroy()
        if not ventas:
            self._texto(self.recientes, "Todavía no hay ventas hoy.", 12, SUAVE).grid(row=0, column=0, sticky="w")
        for fila, venta in enumerate(ventas[:3]):
            self._texto(self.recientes, self._nombre_corto(venta.producto, 22), 12).grid(row=fila * 2, column=0, sticky="w")
            self._texto(self.recientes, formatear_dinero(venta.total_centavos), 12, SUAVE).grid(
                row=fila * 2 + 1, column=0, sticky="w", pady=(0, 3)
            )

    def _ventas_periodo(self, selector, *, solo_vigentes=False, en_papelera=False):
        cantidad_dias = PERIODOS[selector.get()]
        if cantidad_dias is None:
            return self.tienda.consultar(solo_vigentes=solo_vigentes, en_papelera=en_papelera)
        hoy = date.today()
        return self.tienda.consultar(
            hoy - timedelta(days=cantidad_dias - 1), hoy, solo_vigentes=solo_vigentes, en_papelera=en_papelera,
        )

    def _programar_busqueda(self, *_):
        if self._busqueda_pendiente is not None:
            self.after_cancel(self._busqueda_pendiente)
        self._busqueda_pendiente = self.after(180, self._recargar_historial)

    def _recargar_historial(self, mantener_pagina=False):
        if self._busqueda_pendiente is not None:
            self.after_cancel(self._busqueda_pendiente)
        self._busqueda_pendiente = None
        seleccion = self.estado_historial.get()
        try:
            ventas = self._ventas_periodo(
                self.periodo_historial, solo_vigentes=seleccion == "Vigentes", en_papelera=seleccion == "Papelera",
            )
        except ErrorDatos as error:
            self._estado(str(error), ERROR)
            return False
        consulta = texto_busqueda(self.buscar.get().strip())
        if consulta.startswith("#"):
            numero = consulta[1:].strip()
            ventas = [venta for venta in ventas if numero in (str(venta.id), str(venta.lote_id))] if numero.isdecimal() else []
        else:
            ventas = [venta for venta in ventas if consulta in texto_busqueda(venta.producto)]
        pago = self.pago_historial.get()
        if pago != "Todos":
            ventas = [venta for venta in ventas if (venta.metodo_pago or PAGO_SIN_REGISTRAR) == pago]
        self._historial = [venta for venta in ventas if seleccion != "Anuladas" or venta.anulada_en]
        ultima_pagina = max(0, (len(self._historial) - 1) // POR_PAGINA)
        self.pagina = min(self.pagina, ultima_pagina) if mantener_pagina else 0
        self._mostrar_historial()
        return True

    def _mostrar_historial(self):
        self.tabla.delete(*self.tabla.get_children())
        papelera = self.estado_historial.get() == "Papelera"
        self.tabla.heading("fecha", text="Eliminada el" if papelera else "Fecha y hora")
        inicio = self.pagina * POR_PAGINA
        fin = inicio + POR_PAGINA
        pagina = self._historial[inicio:fin]
        self._ventas_en_pagina = {str(venta.id): venta for venta in pagina}
        for fila, venta in enumerate(pagina):
            fecha = venta.eliminada_en or venta.fecha
            etiquetas = ("anulada",) if venta.anulada_en or venta.eliminada_en else (("alterno",) if fila % 2 else ())
            self.tabla.insert("", "end", iid=str(venta.id), values=(
                formatear_fecha(fecha), venta.producto, formatear_dinero(venta.precio_centavos),
                venta.cantidad, formatear_dinero(venta.total_centavos), venta.estado, venta.metodo_pago or PAGO_SIN_REGISTRAR,
            ), tags=etiquetas)
        cantidad = len(self._historial)
        texto = f"{inicio + 1}–{inicio + len(pagina)} de {cantidad} ventas" if cantidad else "No se encontraron ventas."
        if cantidad and not papelera:
            total = sum(v.total_centavos for v in self._historial if v.estado == "Vigente")
            texto += f"\nTotal vigente del filtro · {formatear_dinero(total)}"
        self.resultados.configure(text=texto)
        self.anterior.configure(state="normal" if inicio else "disabled")
        self.siguiente.configure(state="normal" if fin < cantidad else "disabled")
        self.boton_excel.configure(state="normal" if cantidad else "disabled")
        self.tabla.yview_moveto(0)
        self._actualizar_detalle()

    def _actualizar_detalle(self):
        seleccion = self.tabla.selection()
        venta = self._ventas_en_pagina.get(seleccion[0]) if seleccion else None
        estado = "normal" if venta else "disabled"
        papelera = self.estado_historial.get() == "Papelera"
        self.seleccion_historial.configure(text=f"Venta #{venta.id} seleccionada" if venta else "Selecciona una venta")
        self.detalle.configure(state=estado)
        self.boton_corregir.configure(state="normal" if venta and venta.estado == "Vigente" else "disabled")
        self.boton_papelera.configure(
            state=estado, text="Restaurar venta" if papelera else "Eliminar venta",
            fg_color=VERDE_CLARO if papelera else "#fff0ef",
            hover_color="#cfeee6" if papelera else "#fbdedb",
            text_color=VERDE_HOVER if papelera else ERROR,
        )

    def _venta_seleccionada(self):
        seleccion = self.tabla.selection()
        if not seleccion:
            return None
        try:
            return self.tienda.obtener_venta(int(seleccion[0]))
        except ErrorDatos as error:
            self._estado(str(error), ERROR)
            return None

    def _gestionar_papelera(self, venta=None, detalle=None):
        venta = venta if detalle else self._venta_seleccionada()
        if venta is None:
            return
        restaurar = bool(venta.eliminada_en) if detalle else self.estado_historial.get() == "Papelera"
        if restaurar != bool(venta.eliminada_en):
            self._recargar_historial(mantener_pagina=True)
            self._estado("El estado de la venta cambió. Selecciónala de nuevo.")
            return

        accion = "Restaurar venta" if restaurar else "Eliminar venta"
        resumen = f"Venta #{venta.id} · {self._nombre_corto(venta.producto, 55)} · {formatear_dinero(venta.total_centavos)}"
        efecto = (
            "Volverá al historial con su estado anterior."
            if restaurar else "Saldrá del historial y de los totales. Puedes recuperarla desde Estado → Papelera."
        )
        if not messagebox.askyesno(accion, f"{resumen}\n\n{efecto}\n\n¿Continuar?", default="no", parent=detalle or self):
            return
        try:
            if restaurar:
                self.tienda.restaurar_venta(venta.id)
            else:
                self.tienda.eliminar_venta(venta.id, esperada=venta)
        except ErrorDatos as error:
            self._recargar_historial(mantener_pagina=True)
            self._estado(str(error), ERROR)
            if detalle:
                messagebox.showerror(accion, str(error), parent=detalle)
            return
        if detalle:
            detalle.destroy()
        self._recargar_historial(mantener_pagina=True)
        mensaje = "restaurada en el historial" if restaurar else "enviada a la papelera"
        self._estado(f"Venta #{venta.id} {mensaje}.", VERDE_HOVER)

    def _abrir_correccion(self):
        venta = self._venta_seleccionada()
        if venta is None:
            return
        if venta.estado != "Vigente":
            self._recargar_historial(mantener_pagina=True)
            self._estado("Selecciona una venta vigente para corregirla.", ERROR)
            return

        ventana = ctk.CTkToplevel(self, fg_color=FONDO)
        ventana.title(f"Corregir venta #{venta.id}")
        ventana.transient(self)
        ventana.resizable(False, False)
        ventana.grid_columnconfigure(0, weight=1)
        tarjeta = self._tarjeta(ventana)
        tarjeta.grid(row=0, column=0, sticky="nsew", padx=15, pady=15)
        tarjeta.grid_columnconfigure((0, 1), weight=1, uniform="correccion")
        self._texto(tarjeta, f"Corregir venta #{venta.id}", 21, negrita=True).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(12, 0)
        )
        self._texto(tarjeta, f"{formatear_fecha(venta.fecha)} · Total registrado {formatear_dinero(venta.total_centavos)}", 13, SUAVE).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 10)
        )

        campos = {}
        for clave, nombre, inicial, validar, fila, columna, ancho in (
            ("producto", "Producto", venta.producto, nombre_producto, 2, 0, 2),
            ("precio", "Precio unitario", formatear_dinero(venta.precio_centavos).replace("$ ", "", 1), precio_en_centavos, 4, 0, 1),
            ("cantidad", "Cantidad", str(venta.cantidad), cantidad_entera, 4, 1, 1),
            ("motivo", "Motivo de la corrección", "", validar_motivo, 6, 0, 2),
        ):
            variable = StringVar(ventana, value=inicial)
            self._texto(tarjeta, nombre, 13, negrita=True).grid(row=fila, column=columna, sticky="w", padx=14)
            entrada = self._entrada(tarjeta, variable, "")
            entrada.grid(row=fila + 1, column=columna, columnspan=ancho, sticky="ew", padx=14, pady=(1, 7))
            campos[clave] = (variable, entrada, validar)

        total_actualizado = self._texto(tarjeta, "", 16, VERDE_HOVER, negrita=True)
        total_actualizado.grid(row=8, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 2))
        aviso = self._texto(tarjeta, "", 12, ERROR, wraplength=370, justify="left", height=18)
        aviso.grid(row=9, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 4))

        def actualizar_total(*_):
            try:
                total = total_en_centavos(campos["precio"][0].get(), campos["cantidad"][0].get())
            except ErrorCampo:
                texto = "Nuevo total · —"
            else:
                texto = f"Nuevo total · {formatear_dinero(total)}"
            total_actualizado.configure(text=texto)

        def marcar_error(clave, error):
            entrada = campos[clave][1]
            entrada.configure(border_color=ERROR)
            entrada.focus_set()
            aviso.configure(text=str(error))

        def guardar():
            for _, entrada, _ in campos.values():
                entrada.configure(border_color=BORDE)
            aviso.configure(text="")
            valores = {clave: variable.get() for clave, (variable, _, _) in campos.items()}
            try:
                datos = {clave: validar(valores[clave]) for clave, (_, _, validar) in campos.items()}
                total = total_en_centavos(valores["precio"], valores["cantidad"])
                if (datos["precio"], datos["cantidad"]) != (venta.precio_centavos, venta.cantidad):
                    alertas = avisos_venta(datos["precio"], datos["cantidad"], venta.precio_centavos)
                    if alertas:
                        texto = "\n".join(mensaje for _, mensaje in alertas)
                        if not messagebox.askyesno("Revisar corrección", texto + "\n\n¿Guardar?", default="no", parent=ventana):
                            campos[alertas[0][0]][1].focus_set()
                            return
                self.tienda.corregir_venta(venta, **valores)
            except ErrorCampo as error:
                marcar_error(error.campo, error)
                return
            except (ValueError, ErrorDatos) as error:
                aviso.configure(text=str(error))
                return
            ventana.destroy()
            self._recargar_historial(mantener_pagina=True)
            self._estado(f"Venta #{venta.id} corregida · nuevo total {formatear_dinero(total)}.", VERDE_HOVER)

        for campo in ("precio", "cantidad"):
            campos[campo][0].trace_add("write", actualizar_total)
        actualizar_total()

        botones = ctk.CTkFrame(tarjeta, fg_color="transparent")
        botones.grid(row=10, column=0, columnspan=2, sticky="e", padx=14, pady=(2, 14))
        self._boton(botones, "Cancelar", ventana.destroy, width=87).pack(side="left", padx=(0, 7))
        self._boton(botones, "Guardar corrección", guardar, principal=True, width=151).pack(side="left")
        ventana.bind("<Escape>", lambda evento: ventana.destroy())
        ventana.wait_visibility()
        ventana.grab_set()
        campos["producto"][1].focus_set()

    def _abrir_detalle(self):
        venta = self._venta_seleccionada()
        if venta is None:
            return

        detalle = ctk.CTkToplevel(self, fg_color=FONDO)
        detalle.title(f"Venta #{venta.id}")
        detalle.transient(self)
        detalle.resizable(False, False)
        detalle.grid_columnconfigure(0, weight=1)
        tarjeta = self._tarjeta(detalle, width=445)
        tarjeta.grid(row=0, column=0, padx=18, pady=18, sticky="nsew")
        tarjeta.grid_columnconfigure(0, weight=1)
        self._texto(tarjeta, f"Venta #{venta.id}", 22, negrita=True).grid(row=0, column=0, sticky="w", padx=15, pady=(13, 0))
        color_estado = ERROR if venta.anulada_en or venta.eliminada_en else VERDE_HOVER
        subtitulo = f"{venta.estado} · {formatear_fecha(venta.fecha)}"
        if venta.lote_id is not None:
            subtitulo += f" · Operación #{venta.lote_id}"
        self._texto(tarjeta, subtitulo, 13, color_estado).grid(
            row=1, column=0, sticky="w", padx=15, pady=(1, 8)
        )
        self._texto(tarjeta, venta.producto, 15, negrita=True, wraplength=410, justify="left").grid(
            row=2, column=0, sticky="w", padx=15
        )
        importe_pago = f"{venta.cantidad} × {formatear_dinero(venta.precio_centavos)} · {venta.metodo_pago or PAGO_SIN_REGISTRAR}"
        fila_pago = ctk.CTkFrame(tarjeta, fg_color="transparent")
        fila_pago.grid(row=3, column=0, sticky="ew", padx=15)
        self._texto(fila_pago, importe_pago, 13, SUAVE, wraplength=280, justify="left").pack(side="left", padx=(0, 8))
        self._boton(fila_pago, "Ver pago", lambda: self._abrir_pago(venta, detalle), width=82).pack(side="right")
        self._texto(tarjeta, formatear_dinero(venta.total_centavos), 22, negrita=True).grid(
            row=4, column=0, sticky="w", padx=15, pady=(1, 9)
        )
        notas = []
        if venta.anulada_en:
            notas.append(f"Motivo de anulación · {venta.motivo_anulacion}")
        if venta.eliminada_en:
            notas.append(f"Eliminada el {formatear_fecha(venta.eliminada_en)}")
        if notas:
            self._texto(tarjeta, "\n".join(notas), 13, ERROR, wraplength=410, justify="left").grid(
                row=5, column=0, sticky="w", padx=15
            )
        acciones = ctk.CTkFrame(tarjeta, fg_color="transparent")
        acciones.grid(row=6, column=0, sticky="ew", padx=15, pady=(8, 6))
        aviso = self._texto(tarjeta, "", 12, SUAVE, wraplength=410, justify="left", height=18)
        aviso.grid(row=7, column=0, sticky="w", padx=15, pady=(0, 13))

        def copiar():
            try:
                comprobante = self.tienda.comprobante_operacion(self.tienda.obtener_venta(venta.id))
            except ErrorDatos as error:
                aviso.configure(text=str(error), text_color=ERROR)
                return
            self.clipboard_clear()
            self.clipboard_append(comprobante)
            aviso.configure(text="Comprobante copiado.", text_color=VERDE_HOVER)

        self._boton(acciones, "Copiar comprobante", copiar, principal=True, width=155).pack(side="left")
        if not venta.anulada_en and not venta.eliminada_en:
            self._controles_anulacion(detalle, venta, tarjeta, acciones)
        self._boton(
            acciones, "Restaurar" if venta.eliminada_en else "Eliminar", lambda: self._gestionar_papelera(venta, detalle), width=80,
        ).pack(side="left", padx=(4, 0))
        self._boton(acciones, "Cerrar", detalle.destroy, width=64).pack(side="left", padx=(4, 0))
        self._mostrar_correcciones(venta.id, tarjeta, aviso)
        detalle.bind("<Escape>", lambda evento: detalle.destroy())
        detalle.wait_visibility()
        detalle.grab_set()
        detalle.focus_set()

    def _abrir_pago(self, venta, detalle):
        numero = venta.lote_id or venta.id
        try:
            lineas, pago, correcciones = self.tienda.consultar_pago(numero)
        except ErrorDatos as error:
            messagebox.showerror("Pago de la operación", str(error), parent=detalle)
            return
        total = sum(linea.total_centavos for linea in lineas if linea.estado == "Vigente")
        ventana = ctk.CTkToplevel(detalle, fg_color=FONDO)
        ventana.title(f"Pago de la operación #{numero}")
        ventana.transient(detalle)
        ventana.resizable(False, False)
        panel = self._tarjeta(ventana, width=400)
        panel.pack(padx=14, pady=14, fill="both", expand=True)
        self._texto(panel, f"Pago de la operación #{numero}", 19, negrita=True).pack(anchor="w", padx=14, pady=(10, 2))
        self._texto(panel, f"Total vigente · {formatear_dinero(total)}", 13, SUAVE).pack(anchor="w", padx=14)
        if not pago:
            self._texto(panel, "Medio de pago sin registrar", 13, SUAVE).pack(anchor="w", padx=14)
        if correcciones:
            self._texto(panel, "Correcciones de pago", 12, negrita=True).pack(anchor="w", padx=14, pady=(4, 0))
            cambios = ctk.CTkTextbox(panel, width=360, height=74, wrap="word", font=("Segoe UI", 12))
            cambios.pack(fill="x", padx=14)

            def describir(datos):
                valores = json.loads(datos)
                if not valores:
                    return PAGO_SIN_REGISTRAR
                metodo, recibido, cambio = valores
                return f"{metodo} · {formatear_dinero(recibido - cambio)}" if metodo != "Efectivo" else (
                    f"{metodo} · Recibido {formatear_dinero(recibido)} · Cambio {formatear_dinero(cambio)}"
                )

            for fecha, motivo, anterior, nuevo in correcciones:
                cambios.insert("end", f"{formatear_fecha(fecha)} · {motivo}\n{describir(anterior)} → {describir(nuevo)}\n\n")
            cambios.configure(state="disabled")

        def cerrar():
            ventana.destroy()
            detalle.grab_set()

        acciones = ctk.CTkFrame(panel, fg_color="transparent")
        if total > 0:
            cobro = PanelCobro(panel, self)
            cobro.pack(fill="x", padx=14, pady=(4, 2))
            cobro.actualizar(total)
            if pago:
                cobro.metodo.set(pago[0])
                if pago[0] == "Efectivo":
                    cobro.recibido.set(formatear_dinero(pago[1])[2:])
            motivo = StringVar(ventana)
            self._texto(panel, "Motivo de la corrección", 12, negrita=True).pack(anchor="w", padx=14, pady=(3, 0))
            self._entrada(panel, motivo, "").pack(fill="x", padx=14)
            aviso = self._texto(panel, "", 12, ERROR, wraplength=345, justify="left")
            aviso.pack(anchor="w", padx=14)

            def guardar():
                try:
                    metodo, recibido, _ = cobro.valores()
                    self.tienda.corregir_pago(numero, metodo, recibido, motivo.get(), esperado=(total, pago))
                except (ErrorDatos, ValueError) as error:
                    aviso.configure(text=str(error))
                    return
                ventana.destroy()
                detalle.destroy()
                self._recargar_historial(mantener_pagina=True)
                self._estado(f"Pago de la operación #{numero} actualizado.", VERDE_HOVER)

            self._boton(acciones, "Guardar corrección", guardar, principal=True, width=140).pack(side="left", padx=(0, 5))
        elif pago:
            self._texto(panel, f"{pago[0]} · {formatear_dinero(pago[1] - pago[2])}", 13, SUAVE).pack(anchor="w", padx=14)
        acciones.pack(anchor="e", padx=14, pady=(3, 11))
        self._boton(acciones, "Cerrar", cerrar, width=65).pack(side="left")
        ventana.protocol("WM_DELETE_WINDOW", cerrar)
        ventana.bind("<Escape>", lambda _: cerrar())
        ventana.wait_visibility()
        ventana.grab_set()
        ventana.focus_set()

    def _mostrar_correcciones(self, id_venta, tarjeta, aviso):
        try:
            correcciones = self.tienda.consultar_correcciones(id_venta)
        except ErrorDatos as error:
            aviso.configure(text=str(error), text_color=ERROR)
            return
        if not correcciones:
            return

        self._texto(tarjeta, "Correcciones registradas", 13, negrita=True).grid(row=9, column=0, sticky="w", padx=15)
        registro = ctk.CTkTextbox(tarjeta, height=135, wrap="word", fg_color=ESCALA, text_color=TEXTO, font=("Segoe UI", 12))
        registro.grid(row=10, column=0, sticky="ew", padx=15, pady=(1, 12))
        bloques = []
        for correccion in correcciones:
            anterior, nueva = correccion.anterior, correccion.nueva
            bloques.append(
                f"{formatear_fecha(correccion.fecha)} · {correccion.motivo}\n"
                f"Antes · {anterior.producto} · {anterior.cantidad} × {formatear_dinero(anterior.precio_centavos)}"
                f" = {formatear_dinero(anterior.total_centavos)}\n"
                f"Ahora · {nueva.producto} · {nueva.cantidad} × {formatear_dinero(nueva.precio_centavos)}"
                f" = {formatear_dinero(nueva.total_centavos)}"
            )
        registro.insert("1.0", "\n\n".join(bloques))
        registro.configure(state="disabled")

    def _controles_anulacion(self, detalle, venta, tarjeta, acciones):
        formulario = ctk.CTkFrame(tarjeta, fg_color="#fff0ef", corner_radius=9)
        formulario.grid(row=8, column=0, sticky="ew", padx=15, pady=(0, 13))
        formulario.grid_columnconfigure(0, weight=1)
        self._texto(formulario, "Motivo de la anulación", 13, negrita=True).grid(
            row=0, column=0, sticky="w", padx=10, pady=(7, 0)
        )
        motivo = StringVar(detalle)
        entrada = self._entrada(formulario, motivo, "Ejemplo Venta duplicada")
        entrada.grid(row=1, column=0, sticky="ew", padx=10, pady=4)
        subtitulo = "La venta se conservará en el historial y se excluirá de los totales."
        estado = self._texto(formulario, subtitulo, 12, SUAVE, wraplength=385, justify="left")
        estado.grid(row=2, column=0, sticky="w", padx=10)

        def confirmar():
            try:
                self.tienda.anular_venta(venta.id, motivo.get())
            except (ErrorCampo, ErrorDatos) as error:
                entrada.configure(border_color=ERROR)
                entrada.focus_set()
                estado.configure(text=str(error), text_color=ERROR)
                return
            detalle.destroy()
            self._recargar_historial()
            self._estado(f"Venta #{venta.id} anulada · motivo guardado en el historial.", VERDE_HOVER)

        def mostrar():
            boton_anular.configure(state="disabled")
            formulario.grid()
            entrada.focus_set()

        def volver():
            formulario.grid_remove()
            boton_anular.configure(state="normal")
            boton_anular.focus_set()

        def limpiar_aviso(*_):
            entrada.configure(border_color=BORDE)
            estado.configure(text=subtitulo, text_color=SUAVE)

        motivo.trace_add("write", limpiar_aviso)
        entrada.bind("<Return>", lambda evento: confirmar())
        botones = ctk.CTkFrame(formulario, fg_color="transparent")
        botones.grid(row=3, column=0, sticky="w", padx=10, pady=(3, 8))
        confirmado = self._boton(botones, "Confirmar anulación", confirmar, width=148)
        confirmado.configure(fg_color=ERROR, hover_color="#821f1e", text_color=BLANCO)
        confirmado.pack(side="left")
        self._boton(botones, "Volver", volver, width=70).pack(side="left", padx=6)
        boton_anular = self._boton(acciones, "Anular venta", mostrar, width=105)
        boton_anular.pack(side="left", padx=6)
        formulario.grid_remove()

    def _mover_pagina(self, paso):
        self.pagina += paso
        self._mostrar_historial()

    def _actualizar_resumen(self):
        hoy = date.today()
        primer_dia = hoy - timedelta(days=6)
        try:
            ventas = self._ventas_periodo(self.periodo_resumen, solo_vigentes=True)
            semanales = self.tienda.consultar(primer_dia, hoy, solo_vigentes=True)
        except ErrorDatos as error:
            self._estado(str(error), ERROR)
            return
        total = sum(venta.total_centavos for venta in ventas)
        operaciones = len({venta.lote_id or venta.id for venta in ventas})
        promedio = int((Decimal(total) / operaciones).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if operaciones else 0
        for etiqueta, valor in zip(self.metricas, (formatear_dinero(total), str(operaciones), formatear_dinero(promedio))):
            etiqueta.configure(text=valor)

        operaciones_por_dia = {(venta.fecha[:10], venta.lote_id or venta.id) for venta in semanales}
        conteo = Counter(fecha for fecha, _ in operaciones_por_dia)
        self._movimientos = [(dia, conteo[dia.isoformat()]) for dia in (primer_dia + timedelta(days=n) for n in range(7))]
        self._dibujar_grafico()

        cantidades = Counter()
        nombres = {}
        for venta in ventas:
            clave = texto_busqueda(venta.producto)
            nombres.setdefault(clave, venta.producto)
            cantidades[clave] += venta.cantidad

        for widget in self.destacados.winfo_children():
            widget.destroy()
        if not ventas:
            self._texto(self.destacados, "Sin ventas en este período.", 12, SUAVE, wraplength=150, justify="left").grid(
                row=0, column=0, sticky="w"
            )
        for fila, (producto, cantidad) in enumerate(cantidades.most_common(4)):
            self._texto(self.destacados, self._nombre_corto(nombres[producto], 19), 12, negrita=True).grid(
                row=fila * 2, column=0, sticky="w"
            )
            self._texto(self.destacados, f"{cantidad} {'unidad' if cantidad == 1 else 'unidades'}", 12, SUAVE).grid(
                row=fila * 2 + 1, column=0, sticky="w", pady=(0, 4)
            )

    def _dibujar_grafico(self):
        self.grafico.delete("all")
        ancho, alto = self.grafico.winfo_width(), self.grafico.winfo_height()
        if not self._movimientos or ancho <= 10 or alto <= 55:
            return
        pico = max(max(n for _, n in self._movimientos), 1)
        piso = alto - 28
        base = 6
        paso = (ancho - 2 * base) / 7
        self.grafico.create_line(base, piso, ancho - base, piso, fill=BORDE)
        for indice, (dia, cantidad) in enumerate(self._movimientos):
            x = base + paso * (indice + 0.5)
            barra = min(15, paso * 0.29)
            altura = max(2, int((piso - 24) * cantidad / pico))
            color = VERDE if cantidad else BORDE
            self.grafico.create_rectangle(x - barra, piso - altura, x + barra, piso, fill=color, width=0)
            self.grafico.create_text(x, piso - altura - 11, text=str(cantidad), fill=SUAVE, font=("Segoe UI", 9))
            self.grafico.create_text(x, piso + 13, text=dia.strftime("%d/%m"), fill=TEXTO, font=("Segoe UI", 9))

    def exportar_excel(self):
        if self._busqueda_pendiente is not None and not self._recargar_historial(mantener_pagina=True):
            return
        if not self._historial:
            return
        ventas = self._historial
        periodo = self.periodo_historial.get()
        estado = self.estado_historial.get()
        busqueda = self.buscar.get().strip()
        marca = date.today().isoformat()
        destino = filedialog.asksaveasfilename(
            parent=self, title="Exportar historial a Excel", initialfile=f"ventas-{marca}.xlsx",
            defaultextension=".xlsx", filetypes=[("Libro de Excel", "*.xlsx")],
        )
        if not destino:
            return
        try:
            exportar_ventas_excel(destino, ventas, periodo=periodo, estado=estado, busqueda=busqueda, pago=self.pago_historial.get())
        except ValueError as error:
            messagebox.showerror("Exportar Excel", str(error), parent=self)
        except OSError:
            messagebox.showerror(
                "Exportar Excel", "No se pudo guardar el archivo. Revisa si está abierto o elige otra ubicación.", parent=self,
            )
        else:
            self._estado(f"Excel guardado · {len(ventas)} {'venta exportada' if len(ventas) == 1 else 'ventas exportadas'}.", VERDE_HOVER)

    def crear_respaldo(self):
        marca = datetime.now().strftime("%Y-%m-%d-%H%M%S")
        destino = filedialog.asksaveasfilename(
            parent=self, title="Guardar respaldo completo de ventas", initialfile=f"ventas-{marca}.sqlite3",
            defaultextension=".sqlite3", filetypes=[("Base de datos SQLite", "*.sqlite3")],
        )
        if not destino:
            return
        try:
            self.tienda.respaldar(destino)
        except ErrorDatos as error:
            self._estado(str(error), ERROR)
            return
        self._estado("Respaldo SQLite guardado.", VERDE_HOVER)

    def restaurar_respaldo(self):
        archivo = filedialog.askopenfilename(
            parent=self, title="Seleccionar respaldo de Sistema Tienda", filetypes=[("Base de datos SQLite", "*.sqlite3")],
        )
        if not archivo:
            return
        try:
            copia = leer_respaldo(archivo, self.tienda.archivo)
            aviso_venta = "\nLa venta de inventario en curso se cerrará." if self.inventario.carrito else ""
            if not messagebox.askyesno(
                "Restaurar respaldo",
                f"{copia.archivo.name} contiene {copia.cantidad} registros de venta.\n\n"
                "Se guardará una copia de los datos actuales antes de sustituirlos."
                f"{aviso_venta}\n\n¿Restaurar esta copia?",
                default="no", parent=self,
            ):
                return
            respaldo_anterior = self.tienda.restaurar_respaldo(copia)
        except ErrorDatos as error:
            messagebox.showerror("Restaurar respaldo", str(error), parent=self)
            return
        self.inventario.carrito.clear()
        self.inventario.leer_preferencias()
        self.estado_historial.set("Todas")
        self.pago_historial.set("Todos")
        self.periodo_historial.set("Todo")
        self.buscar.set("")
        self.abrir("Historial")
        self._estado(f"Respaldo restaurado · {copia.cantidad} registros de venta", VERDE_HOVER)
        messagebox.showinfo(
            "Respaldo restaurado", f"La copia anterior de tus datos se guardó aquí.\n\n{respaldo_anterior}", parent=self,
        )

    def importar_excel(self):
        archivo = filedialog.askopenfilename(
            parent=self, title="Seleccionar Excel de ventas", filetypes=[("Libro de Excel", "*.xlsx")],
        )
        if not archivo:
            return
        try:
            ventas = leer_ventas_excel(archivo)
            total = formatear_dinero(sum(venta.total_centavos for venta in ventas))
            primera = datetime.fromisoformat(min(venta.fecha for venta in ventas)).strftime("%d/%m/%Y")
            ultima = datetime.fromisoformat(max(venta.fecha for venta in ventas)).strftime("%d/%m/%Y")
            confirmar = messagebox.askyesno(
                "Confirmar importación",
                f"Ventas a importar: {len(ventas)}\nFechas: {primera} – {ultima}\nTotal: {total}\n\n¿Agregar estas ventas al historial?",
                parent=self,
            )
            if not confirmar:
                return
            if not self.tienda.importar_ventas(ventas):
                self._estado("Ese conjunto de ventas ya se importó.", SUAVE)
                return
        except ErrorDatos as error:
            messagebox.showerror("Importar Excel", str(error), parent=self)
            return

        self.abrir(self.pantalla)
        self._estado(f"Ventas importadas · {len(ventas)} · {total}", VERDE_HOVER)


if __name__ == "__main__":
    try:
        app = TiendaApp()
    except ErrorDatos as error:
        messagebox.showerror("Sistema Tienda", str(error))
    else:
        app.mainloop()
