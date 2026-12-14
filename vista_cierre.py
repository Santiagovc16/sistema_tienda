from datetime import date, datetime
from tkinter import StringVar, messagebox, ttk

import customtkinter as ctk

from estilo_tienda import ACENTO, ACENTO_FONDO, AVISO, ENTRADA, ERROR, FONDO, FUENTE, OPCIONES_SEGMENTOS, SUAVE, TEXTO, colorear_filas

from cierre_caja import ControlCaja, resultado_caja
from gestor_ventas import ErrorDatos, formatear_dinero, formatear_fecha
from vista_conteo import VistaConteo


class VistaCierre(ctk.CTkFrame):
    def __init__(self, padre, app):
        super().__init__(padre, fg_color="transparent")
        self.app = app
        self.control = ControlCaja(app.tienda)
        self.dia = date.today()
        self.fecha = StringVar(self, value=self.dia.strftime("%d/%m/%Y"))
        self.modo = StringVar(self, value="Entradas y retiros")
        self.resumen = None
        self.movimientos = []
        self.cierres = []
        self._crear_controles()

    def _crear_controles(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", pady=(0, 9))
        self.app._texto(barra, "Día de caja", 13, negrita=True).pack(side="left", padx=(0, 7))
        campo_fecha = self.app._entrada(barra, self.fecha, "DD/MM/AAAA")
        campo_fecha.configure(width=122)
        campo_fecha.pack(side="left", padx=(0, 6))
        campo_fecha.bind("<Return>", lambda _: self.actualizar())
        self.app._boton(barra, "Ver día", self.actualizar, width=78).pack(side="left", padx=(0, 5))
        self.app._boton(barra, "Hoy", self._hoy, width=62).pack(side="left")

        indicadores = ctk.CTkFrame(self, fg_color="transparent")
        indicadores.grid(row=1, column=0, sticky="ew", pady=(0, 9))
        indicadores.grid_columnconfigure((0, 1, 2), weight=1, uniform="indicador")
        self.indicadores = []
        for columna, titulo in enumerate(("Efectivo esperado", "Último efectivo contado", "Resultado del último cierre")):
            tarjeta = self.app._tarjeta(indicadores)
            tarjeta.grid(row=0, column=columna, sticky="nsew", padx=(0, 7) if columna < 2 else 0)
            if columna == 0:
                tarjeta.configure(fg_color=ACENTO_FONDO)
            self.app._texto(tarjeta, titulo, 12, SUAVE, negrita=True).pack(anchor="w", padx=10, pady=(7, 0))
            valor = self.app._texto(tarjeta, "—", 18, TEXTO, negrita=True, wraplength=185, justify="left")
            valor.pack(anchor="w", padx=10, pady=(0, 7))
            self.indicadores.append(valor)

        cuerpo = ctk.CTkFrame(self, fg_color="transparent")
        cuerpo.grid(row=2, column=0, sticky="nsew")
        cuerpo.grid_columnconfigure(1, weight=1)
        cuerpo.grid_rowconfigure(0, weight=1)
        detalle = self.app._tarjeta(cuerpo)
        detalle.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        detalle.grid_columnconfigure(1, weight=1)
        self.importes = []
        fila = 0
        for titulo, etiquetas in (
            ("Dinero del cajón", ("Fondo de cambio", "+ Ventas en efectivo", "+ Entradas adicionales", "− Retiros y gastos")),
            ("Ventas y otros pagos", ("Total vendido", "Transferencias", "Tarjetas", "Sin medio registrado")),
        ):
            self.app._texto(detalle, titulo, 14, negrita=True).grid(row=fila, column=0, columnspan=2, sticky="w", padx=10, pady=(6, 1))
            fila += 1
            for etiqueta in etiquetas:
                self.app._texto(detalle, etiqueta, 12, height=19).grid(row=fila, column=0, sticky="w", padx=(10, 4))
                importe = self.app._texto(detalle, "—", 12, TEXTO, negrita=True, width=90, height=19, anchor="e")
                importe.grid(row=fila, column=1, sticky="e", padx=(3, 10))
                self.importes.append(importe)
                fila += 1
        self.nota_caja = self.app._texto(detalle, "", 12, AVISO, height=18, wraplength=215, justify="left")
        self.nota_caja.grid(row=fila, column=0, columnspan=2, sticky="w", padx=10, pady=(3, 5))

        actividad = self.app._tarjeta(cuerpo)
        actividad.grid(row=0, column=1, sticky="nsew")
        actividad.grid_columnconfigure(0, weight=1)
        actividad.grid_rowconfigure(1, weight=1)
        ctk.CTkSegmentedButton(
            actividad, variable=self.modo, values=["Entradas y retiros", "Cierres guardados"], command=lambda _: self._mostrar_tabla(),
            **OPCIONES_SEGMENTOS,
        ).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=7,
        )
        columnas = ("fecha", "detalle", "valor")
        self.tabla = ttk.Treeview(actividad, columns=columnas, show="headings", style="Tienda.Treeview", selectmode="browse", height=4)
        self.tabla.grid(row=1, column=0, sticky="nsew", padx=(8, 0), pady=(0, 7))
        for clave, titulo, ancho in zip(columnas, ("Hora", "Detalle", "Monto"), (81, 90, 108)):
            ancla = "e" if clave == "valor" else "w"
            self.tabla.heading(clave, text=titulo, anchor=ancla)
            self.tabla.column(clave, width=ancho, minwidth=ancho // 2, stretch=clave == "detalle", anchor=ancla)
        barra_scroll = ttk.Scrollbar(actividad, orient="vertical", command=self.tabla.yview)
        barra_scroll.grid(row=1, column=1, sticky="ns", padx=(0, 7), pady=(0, 7))
        self.tabla.configure(yscrollcommand=barra_scroll.set)
        colorear_filas(self.tabla)
        self.tabla.bind("<Double-1>", lambda evento: self._ver_detalle() if self.tabla.identify_row(evento.y) else None)
        self.tabla.bind("<Return>", lambda _: self._ver_detalle())
        self.tabla.bind("<<TreeviewSelect>>", lambda _: self._activar_detalle())
        self.boton_detalle = self.app._boton(actividad, "Ver detalle", self._ver_detalle, width=92, state="disabled")
        self.boton_detalle.grid(row=2, column=0, sticky="e", padx=7, pady=(0, 5))
        acciones = ctk.CTkFrame(self, fg_color="transparent")
        acciones.grid(row=3, column=0, sticky="ew", pady=(7, 0))
        self.info = self.app._texto(acciones, "", 12, SUAVE, wraplength=570, justify="left")
        self.info.grid(row=0, column=0, columnspan=3, sticky="w")
        self.app._boton(acciones, "Fondo de cambio", self._base, width=117).grid(row=1, column=0, padx=(0, 5))
        self.app._boton(acciones, "Registrar entrada o retiro", self._movimiento, width=169).grid(row=1, column=1, padx=(0, 5))
        self.app._boton(acciones, "Contar y cerrar caja", self._cierre, principal=True, width=154).grid(row=1, column=2)

    def _hoy(self):
        self.fecha.set(date.today().strftime("%d/%m/%Y"))
        self.actualizar()

    def actualizar(self):
        try:
            dia = datetime.strptime(self.fecha.get().strip(), "%d/%m/%Y").date()
        except ValueError:
            self.info.configure(text="Escribe una fecha válida con el formato DD/MM/AAAA.", text_color=ERROR)
            return False
        try:
            self.resumen, self.movimientos, self.cierres = self.control.consultar(dia)
        except (ErrorDatos, ValueError) as error:
            self.info.configure(text=str(error), text_color=ERROR)
            return False
        self.dia = dia
        r = self.resumen
        ultimo = self.cierres[0] if self.cierres else None
        contado = formatear_dinero(ultimo.contado) if ultimo else "—"
        resultado = resultado_caja(ultimo.diferencia) if ultimo else "Por contar"
        for widget, texto in zip(self.indicadores, (formatear_dinero(r.esperado), contado, resultado)):
            widget.configure(text=texto)
        color = TEXTO if ultimo is None else ERROR if ultimo.diferencia else ACENTO
        self.indicadores[2].configure(text_color=color)
        for widget, valor in zip(self.importes, (r.base, r.efectivo, r.entradas, r.salidas, r.ventas, r.transferencia, r.tarjeta, r.sin_registrar)):
            widget.configure(text=formatear_dinero(valor))
        if not r.fondo_registrado:
            self.importes[0].configure(text="Sin registrar")
        nota = "Los cobros sin medio de pago quedan fuera del efectivo esperado." if r.sin_registrar else ""
        self.nota_caja.configure(text=nota)
        detalle = f"{r.operaciones} ventas · {dia:%d/%m/%Y}"
        if not ultimo:
            detalle += " · Pendiente de contar y cerrar"
        elif ultimo.resumen != r:
            detalle += " · Hubo cambios después del último cierre. Revisa y vuelve a contar."
        else:
            detalle += f" · Último cierre {formatear_fecha(ultimo.fecha)}"
        self.info.configure(text=detalle, text_color=SUAVE)
        self._mostrar_tabla()
        return True

    def _mostrar_tabla(self):
        self.tabla.delete(*self.tabla.get_children())
        if self.modo.get() == "Cierres guardados":
            self.tabla.heading("valor", text="Contado")
            filas = [(c.fecha, resultado_caja(c.diferencia), formatear_dinero(c.contado)) for c in self.cierres]
            vacio = "Sin cierres guardados"
        else:
            self.tabla.heading("valor", text="Monto")
            filas = [(m.fecha, m.motivo, formatear_dinero(m.monto)) for m in self.movimientos]
            vacio = "Sin entradas ni retiros"
        for indice, (fecha, detalle, importe) in enumerate(filas):
            registro = datetime.fromisoformat(fecha)
            hora = registro.strftime("%H:%M") if registro.date() == self.dia else registro.strftime("%d/%m %H:%M")
            self.tabla.insert("", "end", iid=str(indice), values=(hora, detalle, importe))
        if not filas:
            self.tabla.insert("", "end", iid="vacio", values=("", vacio, ""))
        self._activar_detalle()

    def _activar_detalle(self):
        seleccion = self.tabla.selection()
        self.boton_detalle.configure(state="normal" if seleccion and seleccion[0] != "vacio" else "disabled")

    def _ver_detalle(self):
        seleccion = self.tabla.selection()
        if not seleccion or seleccion[0] == "vacio":
            return
        indice = int(seleccion[0])
        if self.modo.get() == "Entradas y retiros":
            m = self.movimientos[indice]
            tipo = "Entrada de efectivo" if m.monto > 0 else "Retiro de efectivo"
            messagebox.showinfo(tipo, f"{m.motivo}\n{formatear_dinero(abs(m.monto))}\nRegistrado el {formatear_fecha(m.fecha)}", parent=self.app)
            return
        c = self.cierres[indice]
        r = c.resumen
        datos = (("Fondo de cambio", r.base), ("Ventas en efectivo", r.efectivo), ("Entradas adicionales", r.entradas),
                 ("Retiros y gastos", r.salidas), ("Efectivo esperado", r.esperado), ("Dinero contado", c.contado),
                 ("Total vendido", r.ventas), ("Transferencias", r.transferencia), ("Tarjetas", r.tarjeta),
                 ("Ventas sin medio de pago", r.sin_registrar))
        texto = f"Sistema Tienda · Caja del {self.dia:%d/%m/%Y}\nGuardado el {formatear_fecha(c.fecha)}\n{resultado_caja(c.diferencia)}\n\n"
        texto += "\n".join(f"{etiqueta} · {formatear_dinero(monto)}" for etiqueta, monto in datos)
        if c.nota:
            texto += f"\n\nObservación · {c.nota}"
        if c.conteo is not None:
            texto += "\n\nConteo de billetes y monedas"
            for valor, cantidad in c.conteo.piezas:
                texto += f"\n{cantidad} × {formatear_dinero(valor * 100)[:-3]} · {formatear_dinero(valor * cantidad * 100)}"
            if c.conteo.otros:
                texto += f"\nOtros importes · {formatear_dinero(c.conteo.otros)}"
        ventana = ctk.CTkToplevel(self.app, fg_color=FONDO)
        ventana.title("Detalle del cierre")
        ventana.transient(self.app)
        papel = ctk.CTkTextbox(ventana, width=430, height=340, font=(FUENTE, 13), wrap="word", fg_color=ENTRADA, text_color=TEXTO)
        papel.pack(fill="both", expand=True, padx=14, pady=(14, 5))
        papel.insert("1.0", texto)
        papel.configure(state="disabled")

        def copiar():
            self.app.clipboard_clear()
            self.app.clipboard_append(texto)
            self.app._estado("Cierre copiado.")
            ventana.destroy()

        acciones = ctk.CTkFrame(ventana, fg_color="transparent")
        acciones.pack(anchor="e", padx=14, pady=(0, 14))
        self.app._boton(acciones, "Cerrar", ventana.destroy, width=67).pack(side="left", padx=(0, 5))
        self.app._boton(acciones, "Copiar cierre", copiar, principal=True, width=101).pack(side="left")
        ventana.bind("<Escape>", lambda _: ventana.destroy())
        ventana.wait_visibility()
        ventana.grab_set()

    def _formulario(self, titulo, campos, guardar, descripcion=""):
        dia = self.dia
        ventana = ctk.CTkToplevel(self.app, fg_color=FONDO)
        ventana.title(titulo)
        ventana.transient(self.app)
        ventana.resizable(False, False)
        panel = self.app._tarjeta(ventana)
        panel.pack(padx=14, pady=14, fill="both", expand=True)
        self.app._texto(panel, titulo, 19, negrita=True).pack(anchor="w", padx=14, pady=(10, 0))
        self.app._texto(panel, f"Caja del {dia:%d/%m/%Y}", 13, SUAVE).pack(anchor="w", padx=14)
        if descripcion:
            self.app._texto(panel, descripcion, 13, SUAVE, wraplength=315, justify="left").pack(anchor="w", padx=14, pady=(2, 0))
        variables = []
        entradas = []
        for etiqueta, valor in campos:
            variable = StringVar(ventana, value=valor[0] if isinstance(valor, tuple) else valor)
            self.app._texto(panel, etiqueta, 12, negrita=True).pack(anchor="w", padx=14, pady=(4, 0))
            if isinstance(valor, tuple):
                ctk.CTkSegmentedButton(panel, values=list(valor), variable=variable, **OPCIONES_SEGMENTOS).pack(fill="x", padx=14)
            else:
                entrada = self.app._entrada(panel, variable, "")
                entrada.configure(width=315)
                entrada.pack(fill="x", padx=14)
                entradas.append(entrada)
            variables.append(variable)
        aviso = self.app._texto(panel, "", 12, ERROR, wraplength=310, justify="left", height=20)
        aviso.pack(anchor="w", padx=14)

        def aceptar():
            try:
                if guardar(ventana, dia, *(variable.get() for variable in variables)) is False:
                    return
            except (ErrorDatos, ValueError) as error:
                aviso.configure(text=str(error))
                return
            ventana.destroy()
            self.actualizar()

        acciones = ctk.CTkFrame(panel, fg_color="transparent")
        acciones.pack(anchor="e", padx=14, pady=(3, 12))
        self.app._boton(acciones, "Cancelar", ventana.destroy, width=80).pack(side="left", padx=(0, 5))
        self.app._boton(acciones, "Guardar", aceptar, principal=True, width=80).pack(side="left")
        ventana.bind("<Escape>", lambda _: ventana.destroy())
        ventana.wait_visibility()
        ventana.grab_set()
        entradas[0].focus_set()

    def _base(self):
        if self.actualizar():
            actual = formatear_dinero(self.resumen.base)[2:] if self.resumen.fondo_registrado else ""
            self._formulario(
                "Fondo de cambio", [("Efectivo al abrir la tienda", actual)], lambda _, dia, monto: self.control.guardar_base(dia, monto),
                "Anota el dinero que dejaste en el cajón para dar cambio.",
            )

    def _movimiento(self):
        if self.actualizar():
            self.modo.set("Entradas y retiros")
            self._formulario(
                "Registrar entrada o retiro", [("¿Qué pasó?", ("Entró efectivo", "Se retiró efectivo")), ("Monto en efectivo", ""), ("Motivo", "")],
                lambda _, dia, tipo, monto, motivo: self.control.registrar_movimiento(
                    dia, "Entrada" if tipo == "Entró efectivo" else "Salida", monto, motivo,
                ),
                "Usa esta opción para cambio adicional, pagos a proveedores o retiros del cajón.",
            )

    def _cierre(self):
        if self.actualizar():
            VistaConteo(self.app, self.control, self.dia, self.resumen, self._cierre_guardado)

    def _cierre_guardado(self, cierre):
        self.modo.set("Cierres guardados")
        self.actualizar()
        self.app._estado(f"Cierre guardado · {resultado_caja(cierre.diferencia)}", ACENTO)
