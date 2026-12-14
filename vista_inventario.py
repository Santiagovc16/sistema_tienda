from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from time import monotonic
from tkinter import BooleanVar, StringVar, filedialog, messagebox, ttk

import customtkinter as ctk

from estilo_tienda import ACENTO, ERROR, FONDO, FUENTE, OPCIONES_SELECTOR, SUAVE, colorear_filas

from gestor_ventas import ErrorCampo, ErrorDatos, avisos_venta, cantidad_entera, formatear_dinero, nombre_producto, total_en_centavos
from inventario import IndiceInventario, RUTA_INVENTARIO, TARIFA_CONFIRMADA, estado_tarifa, leer_inventario, precio_para_caja, sello_archivo
from panel_cobro import PanelCobro

EXISTENCIAS = ("Todas", "5 o menos", "Agotadas", "Sin dato")
POR_PAGINA = 60


class VistaInventario(ctk.CTkFrame):
    def __init__(self, padre, app):
        super().__init__(padre, fg_color="transparent")
        self.app = app
        self.tienda = app.tienda
        self.archivo = None
        self.catalogo = None
        self.productos = {}
        self._indice = IndiceInventario(())
        self._estados = {}
        self._por_revisar = set()
        self._resultados = []
        self._criterio = None
        self._pagina = 0
        self._busqueda_pendiente = None
        self._ejecutor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inventario")
        self._recarga = None
        self._revision_recarga = None
        self._fallo_recarga = None
        self.aprobadas = set()
        self.carrito = {}
        self.lectura_valida = False
        self.tarifa = ""
        self.buscar = StringVar(self)
        self.pendientes = BooleanVar(self)
        self.filtro_existencias = StringVar(self, value=EXISTENCIAS[0])
        self.cantidad = StringVar(self, value="1")
        self._crear_controles()
        self.buscar.trace_add("write", self._programar_busqueda)

    def _crear_controles(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        barra.grid_columnconfigure(0, weight=1)
        self.app._boton(barra, "Cargar Excel", self.elegir_archivo, width=109).grid(row=0, column=1, padx=(5, 0))
        self.app._boton(barra, "Actualizar", lambda: self.actualizar(forzar=True, avisar=True), width=90).grid(
            row=0, column=2, padx=(5, 0)
        )
        self.archivo_texto = self.app._texto(barra, "Selecciona un Excel de inventario.", 13, SUAVE, negrita=True,
                                           anchor="w", wraplength=360, justify="left")
        self.archivo_texto.grid(row=0, column=0, sticky="ew")

        filtros = ctk.CTkFrame(self, fg_color="transparent")
        filtros.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        filtros.grid_columnconfigure(0, weight=1)
        self.app._texto(filtros, "Buscar producto · Ctrl+F", 12, negrita=True).grid(row=0, column=0, sticky="w")
        self.entrada_buscar = self.app._entrada(filtros, self.buscar, "")
        self.entrada_buscar.grid(row=1, column=0, sticky="ew", padx=(0, 5))
        self.entrada_buscar.bind("<Return>", self._buscar_con_enter)
        self.entrada_buscar.bind("<Escape>", self._limpiar_busqueda)
        self.limpiar_busqueda = self.app._boton(filtros, "Limpiar", self._limpiar_busqueda, width=68, state="disabled")
        self.limpiar_busqueda.grid(row=1, column=1, padx=(0, 9))
        self.app._texto(filtros, "Existencias", 12, negrita=True).grid(row=0, column=2, sticky="w")
        ctk.CTkOptionMenu(
            filtros, variable=self.filtro_existencias, values=list(EXISTENCIAS), width=101, height=37,
            command=lambda _: self._mostrar(), font=(FUENTE, 13), **OPCIONES_SELECTOR,
        ).grid(row=1, column=2, sticky="e", padx=(0, 8))
        self.filtro_revision = ctk.CTkCheckBox(filtros, text="Por revisar", variable=self.pendientes, command=self._mostrar)
        self.filtro_revision.grid(row=1, column=3, sticky="e")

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
        colorear_filas(self.tabla)
        self.tabla.bind("<<TreeviewSelect>>", lambda _: self._activar_botones())
        self.tabla.bind("<Double-1>", lambda evento: self.agregar() if self.tabla.identify_row(evento.y) else None)
        self.tabla.bind("<Return>", lambda _: self.agregar())

        pie = ctk.CTkFrame(self, fg_color="transparent")
        pie.grid(row=3, column=0, sticky="ew", pady=(6, 0))
        pie.grid_columnconfigure(0, weight=1)
        self.resultados = self.app._texto(pie, "", 12, SUAVE, wraplength=360, justify="left")
        self.resultados.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 3))
        paginacion = ctk.CTkFrame(pie, fg_color="transparent")
        paginacion.grid(row=0, column=2, columnspan=3, sticky="e", pady=(0, 4))
        self.anterior = self.app._boton(paginacion, "Anterior", lambda: self._mover_pagina(-1), width=65)
        self.anterior.configure(height=27)
        self.anterior.pack(side="left")
        self.numero_pagina = self.app._texto(paginacion, "", 12, SUAVE, width=76)
        self.numero_pagina.pack(side="left")
        self.siguiente = self.app._boton(paginacion, "Siguiente", lambda: self._mover_pagina(1), width=70)
        self.siguiente.configure(height=27)
        self.siguiente.pack(side="left")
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
        self._descartar_recarga()
        self.archivo = self.catalogo = None
        self.productos.clear()
        self._indice = IndiceInventario(())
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
        self._actualizar_estados()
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
            self._pagina = 0
        self._descartar_recarga()
        self.archivo = catalogo.archivo
        self._usar_catalogo(catalogo)

    def _usar_catalogo(self, catalogo):
        self.catalogo = catalogo
        self.productos = {producto.fila: producto for producto in catalogo.productos}
        self._indice = IndiceInventario(catalogo.productos)
        self._actualizar_estados()
        self.lectura_valida = True
        self.archivo_texto.configure(text=f"Excel · {catalogo.archivo.name}")
        self._mostrar()

    def actualizar(self, forzar=False, avisar=False):
        if self.archivo is None:
            if avisar:
                self.elegir_archivo()
            return
        if forzar:
            self._descartar_recarga()
        elif self._recarga is not None:
            self._resolver_recarga()
            return
        try:
            if forzar or not self.lectura_valida or sello_archivo(self.archivo) != self.catalogo.sello:
                self.aprobadas = self.tienda.leer_configuracion(TARIFA_CONFIRMADA)
                self._usar_catalogo(leer_inventario(self.archivo))
        except (ErrorDatos, OSError) as error:
            self._estado_lectura("Excel no disponible · Verifica la ubicación o pulsa Cargar Excel.")
            if avisar:
                messagebox.showerror("Actualizar inventario", str(error), parent=self.app)

    def sondear(self):
        self.tarifa = estado_tarifa(datetime.now())
        if self.archivo is None:
            return
        if self._recarga is not None:
            self._resolver_recarga()
            return
        try:
            sello = sello_archivo(self.archivo)
        except OSError:
            self._estado_lectura("Excel no disponible · Verifica la ubicación o pulsa Cargar Excel.")
            return
        if self.lectura_valida and sello == self.catalogo.sello:
            return
        if self._fallo_recarga and self._fallo_recarga[0] == sello and monotonic() < self._fallo_recarga[1]:
            return
        self._estado_lectura(f"Actualizando {self.archivo.name}…")
        self._recarga = (self.archivo, sello, self._ejecutor.submit(leer_inventario, self.archivo))
        if self._revision_recarga is None:
            self._revision_recarga = self.after(80, self._revisar_recarga)

    def _revisar_recarga(self):
        self._revision_recarga = None
        if self._recarga is None:
            return
        self._resolver_recarga()
        if self._recarga is not None:
            self._revision_recarga = self.after(80, self._revisar_recarga)
        elif self.app.pantalla == "Resumen":
            self.app.resumen.sondear()

    def _estado_lectura(self, texto):
        self.lectura_valida = False
        if self.archivo_texto.cget("text") != texto:
            self.archivo_texto.configure(text=texto)
            self._activar_botones()

    def _resolver_recarga(self):
        archivo, sello, futuro = self._recarga
        if not futuro.done():
            return
        self._recarga = None
        try:
            catalogo = futuro.result()
            if catalogo.sello != sello_archivo(archivo):
                return
            self.aprobadas = self.tienda.leer_configuracion(TARIFA_CONFIRMADA)
            self._usar_catalogo(catalogo)
        except (ErrorDatos, OSError):
            self._fallo_recarga = (sello, monotonic() + 6)
            self._estado_lectura("Excel no disponible · El programa volverá a intentar leerlo.")

    def _descartar_recarga(self):
        if self._revision_recarga is not None:
            self.after_cancel(self._revision_recarga)
            self._revision_recarga = None
        if self._recarga is not None:
            self._recarga[2].cancel()
            self._recarga = None
        self._fallo_recarga = None

    def detener(self):
        if self._busqueda_pendiente is not None:
            self.after_cancel(self._busqueda_pendiente)
        self._descartar_recarga()
        self._ejecutor.shutdown(wait=False, cancel_futures=True)

    def _texto_estado(self, producto):
        if producto.dia is None:
            return "Sin precio diurno"
        if producto.noche_invalida:
            return "Revisar dato de noche"
        if producto.noche is None:
            return "Precio normal"
        return "Noche validada" if producto.aprobacion in self.aprobadas else "Noche pendiente"

    def _actualizar_estados(self):
        self._estados = {fila: self._texto_estado(producto) for fila, producto in self.productos.items()}
        self._por_revisar = {fila for fila, estado in self._estados.items() if estado not in ("Noche validada", "Precio normal")}
        self.filtro_revision.configure(text=f"Por revisar ({len(self._por_revisar)})")

    def _programar_busqueda(self, *_):
        if self._busqueda_pendiente is not None:
            self.after_cancel(self._busqueda_pendiente)
        self._busqueda_pendiente = self.after(75, self._aplicar_busqueda)
        self.limpiar_busqueda.configure(state="normal" if self.buscar.get() else "disabled")
        self._activar_botones()

    def _aplicar_busqueda(self):
        if self._busqueda_pendiente is not None:
            self.after_cancel(self._busqueda_pendiente)
            self._busqueda_pendiente = None
        self._mostrar()

    def enfocar_busqueda(self):
        self.entrada_buscar.focus_set()
        self.entrada_buscar.select_range(0, "end")

    def _limpiar_busqueda(self, _=None):
        if self.buscar.get():
            self.buscar.set("")
            self._aplicar_busqueda()
        self.entrada_buscar.focus_set()
        return "break"

    def _buscar_con_enter(self, _):
        self._aplicar_busqueda()
        if self._resultados:
            fila = self.tabla.get_children()[0]
            self.tabla.selection_set(fila)
            self.tabla.focus(fila)
            self.tabla.focus_set()
        return "break"

    def _mostrar(self):
        self.tarifa = estado_tarifa(datetime.now())
        criterio = (self.buscar.get(), self.filtro_existencias.get(), self.pendientes.get())
        if criterio != self._criterio:
            self._pagina = 0
            self._criterio = criterio
        consulta, existencias, pendientes = criterio
        self._resultados = self._indice.filtrar(consulta, existencias, self._por_revisar if pendientes else None)
        self._pintar_pagina()

    def _mover_pagina(self, cambio):
        self._pagina += cambio
        self._pintar_pagina()

    def _pintar_pagina(self):
        ultima = max(0, (len(self._resultados) - 1) // POR_PAGINA)
        self._pagina = max(0, min(self._pagina, ultima))
        inicio = self._pagina * POR_PAGINA
        pagina = self._resultados[inicio:inicio + POR_PAGINA]
        anterior = self.tabla.selection()
        self.tabla.delete(*self.tabla.get_children())
        for posicion, fila in enumerate(pagina, inicio):
            p = self.productos[fila]
            estado = self._estados[fila]
            nombre = self._indice.nombres[fila]
            dia = formatear_dinero(p.dia) if p.dia is not None else "—"
            noche = formatear_dinero(p.noche) if p.noche is not None else ("—" if p.noche_invalida else dia)
            etiquetas = ("revisar",) if fila in self._por_revisar else (("alterno",) if posicion % 2 else ())
            self.tabla.insert("", "end", iid=str(p.fila), values=(nombre, "—" if p.cantidad is None else p.cantidad, dia, noche, estado), tags=etiquetas)
        if anterior and anterior[0] != "vacio" and self.tabla.exists(anterior[0]):
            self.tabla.selection_set(anterior[0])
            self.tabla.see(anterior[0])
        else:
            self.tabla.yview_moveto(0)
        if pagina:
            texto = f"{inicio + 1}–{inicio + len(pagina)} de {len(self._resultados)} resultados"
            if len(self._resultados) != len(self.productos):
                texto += f" · {len(self.productos)} en total"
        else:
            texto = "No se encontraron productos con estos filtros." if self.productos else "Carga un Excel para consultar el catálogo."
            self.tabla.insert("", "end", iid="vacio", values=(texto, "", "", "", ""))
        self.resultados.configure(text=texto)
        self.numero_pagina.configure(text=f"{self._pagina + 1} / {ultima + 1}" if pagina else "—")
        self.anterior.configure(state="normal" if self._pagina else "disabled")
        self.siguiente.configure(state="normal" if self._pagina < ultima else "disabled")
        self._activar_botones()

    def _seleccion(self):
        seleccion = self.tabla.selection()
        if self._busqueda_pendiente is not None:
            return None
        return self.productos.get(int(seleccion[0])) if seleccion and seleccion[0].isdecimal() else None

    def seleccionar_fila(self, fila):
        self.filtro_existencias.set(EXISTENCIAS[0])
        self.pendientes.set(False)
        self.buscar.set("")
        self._aplicar_busqueda()
        numero = int(fila)
        if numero in self._resultados:
            self._pagina = self._resultados.index(numero) // POR_PAGINA
            self._pintar_pagina()
        if self.tabla.exists(fila):
            self.tabla.selection_set(fila)
            self.tabla.focus(fila)
            self.tabla.see(fila)
            self._activar_botones()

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
        self._actualizar_estados()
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
        ventana = ctk.CTkToplevel(self.app, fg_color=FONDO)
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
        aviso = self.app._texto(ventana, "", 12, ERROR, wraplength=450, justify="left", height=18)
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
                cobro.aviso.configure(text=str(error), text_color=ERROR)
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
            self.app._estado(mensaje, ACENTO)

        self.app._boton(acciones, "Quitar producto", retirar, width=110).pack(side="left", padx=(0, 5))
        self.app._boton(acciones, "Cerrar", ventana.destroy, width=70).pack(side="left", padx=(0, 5))
        guardar = self.app._boton(acciones, "Registrar venta", registrar, principal=True, width=115)
        guardar.pack(side="left")
        mostrar()
        ventana.bind("<Escape>", lambda _: ventana.destroy())
        ventana.wait_visibility()
        ventana.grab_set()
        ventana.focus_set()
