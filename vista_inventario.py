from collections import Counter
from datetime import datetime
from pathlib import Path
from tkinter import BooleanVar, StringVar, filedialog, messagebox, ttk

import customtkinter as ctk

from gestor_ventas import ErrorCampo, ErrorDatos, avisos_venta, cantidad_entera, formatear_dinero, nombre_producto, texto_busqueda, total_en_centavos
from inventario import RUTA_INVENTARIO, TARIFA_CONFIRMADA, estado_tarifa, leer_inventario, precio_para_caja, sello_archivo
from panel_cobro import PanelCobro

EXISTENCIAS = ("Todas", "5 o menos", "Agotadas", "Sin dato")


class VistaInventario(ctk.CTkFrame):
    def __init__(self, padre, app):
        super().__init__(padre, fg_color="transparent")
        self.app = app
        self.tienda = app.tienda
        self.archivo = None
        self.catalogo = None
        self.productos = {}
        self.aprobadas = set()
        self.carrito = {}
        self.lectura_valida = False
        self.tarifa = ""
        self.buscar = StringVar(self)
        self.pendientes = BooleanVar(self)
        self.filtro_existencias = StringVar(self, value=EXISTENCIAS[0])
        self.cantidad = StringVar(self, value="1")
        self._crear_controles()
        self.buscar.trace_add("write", lambda *_: self._mostrar())

    def _crear_controles(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        barra.grid_columnconfigure(0, weight=1)
        self.tarifa_texto = self.app._texto(barra, "", 14, negrita=True)
        self.tarifa_texto.grid(row=0, column=0, sticky="w")
        self.app._boton(barra, "Cargar Excel", self.elegir_archivo, width=109).grid(row=0, column=1, padx=(5, 0))
        self.app._boton(barra, "Actualizar", lambda: self.actualizar(forzar=True, avisar=True), width=90).grid(
            row=0, column=2, padx=(5, 0)
        )
        self.archivo_texto = self.app._texto(barra, "Selecciona un Excel de inventario.", 12, "#4b6073", anchor="w")
        self.archivo_texto.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(3, 0))

        filtros = ctk.CTkFrame(self, fg_color="transparent")
        filtros.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        filtros.grid_columnconfigure(0, weight=1)
        self.app._texto(filtros, "Buscar producto", 12, negrita=True).grid(row=0, column=0, sticky="w")
        self.entrada_buscar = self.app._entrada(filtros, self.buscar, "")
        self.entrada_buscar.grid(row=1, column=0, sticky="ew", padx=(0, 10))
        self.app._texto(filtros, "Existencias", 12, negrita=True).grid(row=0, column=1, sticky="w")
        ctk.CTkOptionMenu(
            filtros, variable=self.filtro_existencias, values=list(EXISTENCIAS), width=101, height=37,
            command=lambda _: self._mostrar(), fg_color="#29465f", button_color="#25445f", button_hover_color="#173047",
        ).grid(row=1, column=1, sticky="e", padx=(0, 8))
        ctk.CTkCheckBox(filtros, text="Por revisar", variable=self.pendientes, command=self._mostrar).grid(row=1, column=2, sticky="e")

        panel = self.app._tarjeta(self)
        panel.grid(row=2, column=0, sticky="nsew")
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(0, weight=1)
        columnas = ("producto", "cantidad", "dia", "noche", "estado")
        self.tabla = ttk.Treeview(panel, columns=columnas, show="headings", style="Tienda.Treeview", selectmode="browse", height=5)
        self.tabla.grid(row=0, column=0, sticky="nsew", padx=(9, 0), pady=8)
        for clave, titulo, ancho in zip(columnas, ("Producto", "Existencias", "Día", "Noche", "Estado"), (200, 88, 89, 89, 133)):
            alinear = "w" if clave in ("producto", "estado") else "e"
            self.tabla.heading(clave, text=titulo, anchor=alinear)
            minimo = 135 if clave == "producto" else ancho // 2
            self.tabla.column(clave, width=ancho, minwidth=minimo, anchor=alinear, stretch=clave == "producto")
        barra_scroll = ttk.Scrollbar(panel, orient="vertical", command=self.tabla.yview)
        barra_scroll.grid(row=0, column=1, sticky="ns", padx=(0, 8), pady=8)
        self.tabla.configure(yscrollcommand=barra_scroll.set)
        self.tabla.tag_configure("revisar", foreground="#8b341d")
        self.tabla.tag_configure("alterno", background="#f3f7fb")
        self.tabla.bind("<<TreeviewSelect>>", lambda _: self._activar_botones())
        self.tabla.bind("<Double-1>", lambda evento: self.agregar() if self.tabla.identify_row(evento.y) else None)
        self.tabla.bind("<Return>", lambda _: self.agregar())

        pie = ctk.CTkFrame(self, fg_color="transparent")
        pie.grid(row=3, column=0, sticky="ew", pady=(6, 0))
        pie.grid_columnconfigure(0, weight=1)
        self.resultados = self.app._texto(pie, "", 12, "#4b6073", wraplength=630, justify="left")
        self.resultados.grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 3))
        self.app._texto(pie, "Cantidad", 12, negrita=True).grid(row=1, column=0, sticky="e", padx=(0, 5))
        entrada_cantidad = self.app._entrada(pie, self.cantidad, "1")
        entrada_cantidad.configure(width=64)
        entrada_cantidad.grid(row=1, column=1, sticky="e", padx=(0, 5))
        self.agregar_btn = self.app._boton(pie, "Agregar a venta", self.agregar, principal=True, width=120, state="disabled")
        self.agregar_btn.grid(row=1, column=2, padx=(0, 5))
        self.noche_btn = self.app._boton(pie, "Revisar noche", self.confirmar_noche, width=114, state="disabled")
        self.noche_btn.grid(row=1, column=3, padx=(0, 5))
        self.venta_btn = self.app._boton(pie, "Ver venta", self.mostrar_carrito, width=100, state="disabled")
        self.venta_btn.grid(row=1, column=4)

    def leer_preferencias(self, *, buscar_descargas=False):
        self.archivo = self.catalogo = None
        self.productos.clear()
        self.aprobadas = set()
        self.lectura_valida = False
        self.archivo_texto.configure(text="Selecciona un Excel de inventario.")
        try:
            self.aprobadas = self.tienda.leer_configuracion(TARIFA_CONFIRMADA)
            rutas = self.tienda.leer_configuracion(RUTA_INVENTARIO)
            if rutas:
                self.archivo = Path(sorted(rutas)[0])
                self.actualizar(forzar=True)
            elif buscar_descargas:
                predeterminado = Path.home() / "Downloads" / "INVENTARIO1.1.xlsx"
                if predeterminado.is_file():
                    self.cargar_archivo(predeterminado)
        except ErrorDatos as error:
            self.archivo_texto.configure(text=str(error))
        self._mostrar()

    def elegir_archivo(self):
        ruta = filedialog.askopenfilename(parent=self.app, title="Seleccionar inventario Excel", filetypes=[("Libro de Excel", "*.xlsx")])
        if not ruta:
            return
        try:
            self.cargar_archivo(ruta)
        except ErrorDatos as error:
            messagebox.showerror("Cargar inventario", str(error), parent=self.app)

    def cargar_archivo(self, ruta):
        catalogo = leer_inventario(ruta)
        if self.carrito and catalogo.archivo != self.archivo:
            if not messagebox.askyesno("Cambiar de Excel", "¿Vaciar la venta en curso y usar el nuevo inventario?", default="no", parent=self.app):
                return
        self.tienda.configurar_inventario(RUTA_INVENTARIO, str(catalogo.archivo), reemplazar=True)
        if catalogo.archivo != self.archivo:
            self.carrito.clear()
        self.archivo = catalogo.archivo
        self._usar_catalogo(catalogo)

    def _usar_catalogo(self, catalogo):
        self.catalogo = catalogo
        self.productos = {producto.fila: producto for producto in catalogo.productos}
        self.lectura_valida = True
        self.archivo_texto.configure(text=f"Excel · {catalogo.archivo.name}")
        self._mostrar()

    def actualizar(self, forzar=False, avisar=False):
        if self.archivo is None:
            if avisar:
                self.elegir_archivo()
            return
        try:
            if forzar or not self.lectura_valida or sello_archivo(self.archivo) != self.catalogo.sello:
                self.aprobadas = self.tienda.leer_configuracion(TARIFA_CONFIRMADA)
                self._usar_catalogo(leer_inventario(self.archivo))
        except (ErrorDatos, OSError) as error:
            self.lectura_valida = False
            self.archivo_texto.configure(text="Excel no disponible · Verifica la ubicación o pulsa Cargar Excel.")
            self._activar_botones()
            if avisar:
                messagebox.showerror("Actualizar inventario", str(error), parent=self.app)

    def sondear(self):
        self.actualizar()
        if self.tarifa != estado_tarifa(datetime.now()):
            self._mostrar()

    def _texto_estado(self, producto):
        if producto.dia is None:
            return "Sin precio diurno"
        if producto.noche_invalida:
            return "Revisar dato de noche"
        if producto.noche is None:
            return "Precio normal"
        return "Noche validada" if producto.aprobacion in self.aprobadas else "Noche pendiente"

    def _mostrar(self):
        self.tarifa = estado_tarifa(datetime.now())
        self.tarifa_texto.configure(text=self.tarifa)
        anterior = self.tabla.selection()
        self.tabla.delete(*self.tabla.get_children())
        repetidos = Counter(texto_busqueda(p.nombre) for p in self.productos.values())
        consulta = texto_busqueda(self.buscar.get().strip())
        filtro = self.filtro_existencias.get()
        pendientes = 0
        visibles = 0
        for p in self.productos.values():
            estado = self._texto_estado(p)
            revisar = estado not in ("Noche validada", "Precio normal")
            pendientes += revisar
            clave = texto_busqueda(p.nombre)
            if consulta not in clave or (self.pendientes.get() and not revisar):
                continue
            if filtro == "Sin dato" and p.cantidad is not None:
                continue
            if filtro == "Agotadas" and p.cantidad != 0:
                continue
            if filtro == "5 o menos" and (p.cantidad is None or p.cantidad > 5):
                continue
            nombre = f"{p.nombre} · fila {p.fila}" if repetidos[clave] > 1 else p.nombre
            dia = formatear_dinero(p.dia) if p.dia is not None else "—"
            noche = formatear_dinero(p.noche) if p.noche is not None else ("—" if p.noche_invalida else dia)
            etiquetas = ("revisar",) if revisar else (("alterno",) if visibles % 2 else ())
            self.tabla.insert("", "end", iid=str(p.fila), values=(nombre, "—" if p.cantidad is None else p.cantidad, dia, noche, estado), tags=etiquetas)
            visibles += 1
        if anterior and self.tabla.exists(anterior[0]):
            self.tabla.selection_set(anterior[0])
            self.tabla.see(anterior[0])
        self.resultados.configure(text=f"{visibles} de {len(self.productos)} productos · {pendientes} por revisar")
        self._activar_botones()

    def _seleccion(self):
        seleccion = self.tabla.selection()
        return self.productos.get(int(seleccion[0])) if seleccion else None

    def seleccionar_fila(self, fila):
        self.filtro_existencias.set(EXISTENCIAS[0])
        self.pendientes.set(False)
        self.buscar.set("")
        if self.tabla.exists(fila):
            self.tabla.selection_set(fila)
            self.tabla.see(fila)

    def _activar_botones(self):
        producto = self._seleccion()
        activo = producto is not None and self.lectura_valida
        self.agregar_btn.configure(state="normal" if activo else "disabled")
        confirmado = activo and producto.aprobacion in self.aprobadas
        self.noche_btn.configure(
            state="normal" if activo and producto.noche is not None and producto.dia is not None else "disabled",
            text="Quitar validación" if confirmado else "Revisar noche",
        )
        self.venta_btn.configure(state="normal" if self.carrito else "disabled", text=f"Ver venta ({len(self.carrito)})" if self.carrito else "Ver venta")

    def confirmar_noche(self):
        self.actualizar()
        p = self._seleccion()
        if not self.lectura_valida or p is None or p.noche is None or p.dia is None:
            return
        retirar = p.aprobacion in self.aprobadas
        texto = f"{p.nombre} · fila {p.fila}\nDía · {formatear_dinero(p.dia)}\nNoche · {formatear_dinero(p.noche)}\n\n"
        texto += "¿Volver a dejar la tarifa pendiente?" if retirar else "¿Verificaste que Noche es el precio que se debe cobrar por una sola unidad?"
        if not messagebox.askyesno("Validar precio nocturno", texto, default="no", parent=self.app):
            return
        try:
            self.tienda.configurar_inventario(TARIFA_CONFIRMADA, p.aprobacion, eliminar=retirar)
            self.aprobadas = self.tienda.leer_configuracion(TARIFA_CONFIRMADA)
        except ErrorDatos as error:
            messagebox.showerror("Validar precio nocturno", str(error), parent=self.app)
            return
        self._mostrar()

    def agregar(self):
        anterior = self._seleccion()
        self.actualizar()
        p = self._seleccion()
        if not self.lectura_valida or p is None:
            return
        try:
            if anterior is None or anterior.nombre != p.nombre:
                raise ErrorDatos("La fila cambió en Excel. Selecciona de nuevo el producto.")
            nombre_producto(p.nombre)
            precio = p.precio_vigente(datetime.now(), self.aprobadas)
            cantidad = cantidad_entera(self.cantidad.get())
            if p.fila in self.carrito:
                anterior, unidades = self.carrito[p.fila]
                if anterior.nombre != p.nombre:
                    raise ErrorDatos("La fila cambió en Excel. Retira el producto anterior de la venta para actualizarlo.")
                cantidad = cantidad_entera(cantidad + unidades)
            total_en_centavos(precio_para_caja(precio), cantidad)
        except (ErrorDatos, ErrorCampo) as error:
            messagebox.showwarning("Agregar a la venta", str(error), parent=self.app)
            return
        self.carrito[p.fila] = (p, cantidad)
        self.cantidad.set("1")
        self._activar_botones()
        self.app._estado(f"Agregado a la venta · {self.app._nombre_corto(p.nombre, 36)} × {cantidad}")

    def _cotizar(self):
        self.actualizar()
        if not self.lectura_valida:
            raise ErrorDatos("Actualiza el Excel para comprobar los precios antes de cobrar.")
        momento = datetime.now()
        lineas = []
        for fila, (anterior, cantidad) in self.carrito.items():
            p = self.productos.get(fila)
            if p is None or p.nombre != anterior.nombre:
                raise ErrorDatos(f"Cambió la fila de {anterior.nombre}. Retírala de la venta y vuelve a agregar el producto.")
            try:
                precio = p.precio_vigente(momento, self.aprobadas)
                total_en_centavos(precio_para_caja(precio), cantidad)
            except (ErrorDatos, ErrorCampo) as error:
                raise ErrorDatos(f"{p.nombre} · {error}") from error
            lineas.append((fila, p.nombre, cantidad, precio))
        return momento, tuple(lineas)

    def mostrar_carrito(self):
        if not self.carrito:
            self.app.abrir("Inventario")
            return
        ventana = ctk.CTkToplevel(self.app)
        ventana.title("Venta de inventario")
        ancho, alto = 580, 490
        x = self.app.winfo_x() + (self.app.winfo_width() - ancho) // 2
        y = self.app.winfo_y() + (self.app.winfo_height() - alto) // 2
        ventana.geometry(f"{ancho}x{alto}{x:+d}{y:+d}")
        ventana.minsize(480, 390)
        ventana.transient(self.app)
        ventana.grid_columnconfigure(0, weight=1)
        ventana.grid_rowconfigure(1, weight=1)
        self.app._texto(ventana, "Venta de inventario", 21, negrita=True).grid(row=0, column=0, sticky="w", padx=15, pady=(12, 6))
        columnas = ("producto", "cantidad", "precio", "total")
        marco = ctk.CTkFrame(ventana, fg_color="transparent")
        marco.grid(row=1, column=0, sticky="nsew", padx=15)
        marco.grid_columnconfigure(0, weight=1)
        marco.grid_rowconfigure(0, weight=1)
        tabla = ttk.Treeview(marco, columns=columnas, show="headings", style="Tienda.Treeview", selectmode="browse", height=5)
        tabla.grid(row=0, column=0, sticky="nsew")
        for clave, titulo, ancho in zip(columnas, ("Producto", "Cant.", "P. unitario", "Total"), (181, 56, 96, 100)):
            alineacion = "w" if clave == "producto" else "e"
            tabla.heading(clave, text=titulo, anchor=alineacion)
            tabla.column(clave, width=ancho, minwidth=ancho // 2, stretch=clave == "producto", anchor=alineacion)
        barra = ttk.Scrollbar(marco, orient="vertical", command=tabla.yview)
        barra.grid(row=0, column=1, sticky="ns")
        tabla.configure(yscrollcommand=barra.set)
        texto_total = self.app._texto(ventana, "", 15, negrita=True)
        texto_total.grid(row=2, column=0, sticky="w", padx=15, pady=(5, 0))
        aviso = self.app._texto(ventana, "", 12, "#a12c2b", wraplength=450, justify="left", height=18)
        aviso.grid(row=3, column=0, sticky="w", padx=15)
        cobro = PanelCobro(ventana, self.app)
        cobro.grid(row=4, column=0, sticky="w", padx=15, pady=(1, 2))
        acciones = ctk.CTkFrame(ventana, fg_color="transparent")
        acciones.grid(row=5, column=0, sticky="e", padx=15, pady=(4, 10))
        cotizacion = ()

        def mostrar(mensaje=""):
            nonlocal cotizacion
            try:
                momento, cotizacion = self._cotizar()
            except ErrorDatos as error:
                cotizacion = ()
                mensaje = str(error)
                momento = datetime.now()
            tabla.delete(*tabla.get_children())
            detalles = {fila: precio for fila, _, _, precio in cotizacion}
            total = 0
            for fila, (producto, cantidad) in self.carrito.items():
                precio = detalles.get(fila)
                importe = precio * cantidad if precio is not None else None
                total += importe or 0
                tabla.insert("", "end", iid=str(fila), values=(producto.nombre, cantidad,
                             formatear_dinero(precio) if precio is not None else "—",
                             formatear_dinero(importe) if importe is not None else "—"))
            texto_total.configure(text=f"{estado_tarifa(momento)} · {formatear_dinero(total) if cotizacion else '—'}")
            cobro.actualizar(total if cotizacion else None)
            if not mensaje:
                avisos = list(dict.fromkeys(aviso for _, _, cantidad, precio in cotizacion for _, aviso in avisos_venta(precio, cantidad)))
                faltantes = []
                for fila, nombre, cantidad, _ in cotizacion:
                    disponibles = self.productos[fila].cantidad
                    if disponibles is not None and cantidad > disponibles:
                        faltantes.append((nombre, disponibles))
                if len(faltantes) == 1:
                    nombre, disponibles = faltantes[0]
                    avisos.append(f"Excel muestra {disponibles} unidades de {self.app._nombre_corto(nombre, 25)}.")
                elif faltantes:
                    avisos.append(f"{len(faltantes)} productos superan las existencias del Excel.")
                mensaje = " ".join(avisos)
            aviso.configure(text=mensaje)
            guardar.configure(state="normal" if cotizacion else "disabled")

        def retirar():
            seleccion = tabla.selection()
            if seleccion:
                self.carrito.pop(int(seleccion[0]), None)
                self._activar_botones()
                mostrar()

        def registrar():
            try:
                momento, nuevas = self._cotizar()
                if nuevas != cotizacion:
                    mostrar("Cambió un precio o la tarifa. Revisa los nuevos importes antes de guardar.")
                    return
                lineas = [(nombre, precio_para_caja(precio), cantidad) for _, nombre, cantidad, precio in nuevas]
                metodo, recibido, cambio = cobro.valores()
                ventas = self.tienda.registrar_lote(lineas, fecha=momento, metodo_pago=metodo, recibido=recibido)
            except ErrorCampo as error:
                cobro.aviso.configure(text=str(error), text_color="#a12c2b")
                cobro.entrada.focus_set()
                return
            except (ErrorDatos, ValueError) as error:
                mostrar(str(error))
                return
            self.carrito.clear()
            self._activar_botones()
            ventana.destroy()
            total = sum(v.total_centavos for v in ventas)
            self.app.abrir("Caja")
            mensaje = f"Venta #{ventas[0].id} · {formatear_dinero(total)} · {metodo}"
            if cambio:
                mensaje += f" · Cambio {formatear_dinero(cambio)}"
            self.app._estado(mensaje, "#065e57")

        self.app._boton(acciones, "Quitar producto", retirar, width=110).pack(side="left", padx=(0, 5))
        self.app._boton(acciones, "Cerrar", ventana.destroy, width=70).pack(side="left", padx=(0, 5))
        guardar = self.app._boton(acciones, "Registrar venta", registrar, principal=True, width=115)
        guardar.pack(side="left")
        mostrar()
        ventana.bind("<Escape>", lambda _: ventana.destroy())
        ventana.wait_visibility()
        ventana.grab_set()
        ventana.focus_set()
