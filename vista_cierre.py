from datetime import date, datetime
from tkinter import StringVar, messagebox, ttk

import customtkinter as ctk

from cierre_caja import ControlCaja
from gestor_ventas import ErrorDatos, formatear_dinero, formatear_fecha, monto_no_negativo


class VistaCierre(ctk.CTkFrame):
    def __init__(self, padre, app):
        super().__init__(padre, fg_color="transparent")
        self.app = app
        self.control = ControlCaja(app.tienda)
        self.dia = date.today()
        self.fecha = StringVar(self, value=self.dia.strftime("%d/%m/%Y"))
        self.modo = StringVar(self, value="Movimientos")
        self.resumen = None
        self.movimientos = []
        self.cierres = []
        self._crear_controles()

    def _crear_controles(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", pady=(0, 9))
        self.app._texto(barra, "Fecha", 13, negrita=True).pack(side="left", padx=(0, 7))
        campo_fecha = self.app._entrada(barra, self.fecha, "DD/MM/AAAA")
        campo_fecha.configure(width=122)
        campo_fecha.pack(side="left", padx=(0, 6))
        campo_fecha.bind("<Return>", lambda _: self.actualizar())
        self.app._boton(barra, "Consultar", self.actualizar, width=88).pack(side="left", padx=(0, 5))
        self.app._boton(barra, "Hoy", self._hoy, width=62).pack(side="left")

        indicadores = ctk.CTkFrame(self, fg_color="transparent")
        indicadores.grid(row=1, column=0, sticky="ew", pady=(0, 9))
        indicadores.grid_columnconfigure((0, 1, 2), weight=1, uniform="indicador")
        self.indicadores = []
        for columna, titulo in enumerate(("Ventas vigentes", "Efectivo esperado", "Última diferencia")):
            tarjeta = self.app._tarjeta(indicadores)
            tarjeta.grid(row=0, column=columna, sticky="nsew", padx=(0, 7) if columna < 2 else 0)
            self.app._texto(tarjeta, titulo, 12, "#4b6073", negrita=True).pack(anchor="w", padx=10, pady=(7, 0))
            valor = self.app._texto(tarjeta, "—", 20, "#132339", negrita=True)
            valor.pack(anchor="w", padx=10, pady=(0, 7))
            self.indicadores.append(valor)

        cuerpo = ctk.CTkFrame(self, fg_color="transparent")
        cuerpo.grid(row=2, column=0, sticky="nsew")
        cuerpo.grid_columnconfigure(1, weight=1)
        cuerpo.grid_rowconfigure(0, weight=1)
        detalle = self.app._tarjeta(cuerpo)
        detalle.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        detalle.grid_columnconfigure(1, weight=1)
        self.app._texto(detalle, "Desglose del día", 15, negrita=True).grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(8, 3))
        self.importes = []
        for fila, etiqueta in enumerate(("Base inicial", "Ventas en efectivo", "Transferencias", "Tarjetas", "Pago sin registrar", "Entradas de efectivo", "Salidas de efectivo"), 1):
            self.app._texto(detalle, etiqueta, 12).grid(row=fila, column=0, sticky="w", padx=(10, 4))
            importe = self.app._texto(detalle, "—", 12, "#132339", negrita=True, width=95, anchor="e")
            importe.grid(row=fila, column=1, sticky="e", padx=(3, 10))
            self.importes.append(importe)

        actividad = self.app._tarjeta(cuerpo)
        actividad.grid(row=0, column=1, sticky="nsew")
        actividad.grid_columnconfigure(0, weight=1)
        actividad.grid_rowconfigure(1, weight=1)
        ctk.CTkSegmentedButton(
            actividad, variable=self.modo, values=["Movimientos", "Cierres"], command=lambda _: self._mostrar_tabla(),
            fg_color="#29465f", unselected_color="#29465f", unselected_hover_color="#25445f",
            selected_color="#08776e", selected_hover_color="#065e57", text_color="#ffffff",
        ).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=7,
        )
        columnas = ("fecha", "detalle", "valor")
        self.tabla = ttk.Treeview(actividad, columns=columnas, show="headings", style="Tienda.Treeview", selectmode="browse", height=4)
        self.tabla.grid(row=1, column=0, sticky="nsew", padx=(8, 0), pady=(0, 7))
        for clave, titulo, ancho in zip(columnas, ("Registro", "Detalle", "Monto"), (112, 70, 88)):
            ancla = "e" if clave == "valor" else "w"
            self.tabla.heading(clave, text=titulo, anchor=ancla)
            self.tabla.column(clave, width=ancho, minwidth=ancho // 2, stretch=clave == "detalle", anchor=ancla)
        barra_scroll = ttk.Scrollbar(actividad, orient="vertical", command=self.tabla.yview)
        barra_scroll.grid(row=1, column=1, sticky="ns", padx=(0, 7), pady=(0, 7))
        self.tabla.configure(yscrollcommand=barra_scroll.set)
        self.tabla.bind("<Double-1>", lambda evento: self._ver_detalle() if self.tabla.identify_row(evento.y) else None)
        self.tabla.bind("<Return>", lambda _: self._ver_detalle())
        acciones = ctk.CTkFrame(self, fg_color="transparent")
        acciones.grid(row=3, column=0, sticky="ew", pady=(7, 0))
        self.info = self.app._texto(acciones, "", 12, "#4b6073", wraplength=570, justify="left")
        self.info.grid(row=0, column=0, columnspan=3, sticky="w")
        self.app._boton(acciones, "Base inicial", self._base, width=92).grid(row=1, column=0, padx=(0, 5))
        self.app._boton(acciones, "Registrar movimiento", self._movimiento, width=146).grid(row=1, column=1, padx=(0, 5))
        self.app._boton(acciones, "Cierre de caja", self._cierre, principal=True, width=116).grid(row=1, column=2)

    def _hoy(self):
        self.fecha.set(date.today().strftime("%d/%m/%Y"))
        self.actualizar()

    def actualizar(self):
        try:
            dia = datetime.strptime(self.fecha.get().strip(), "%d/%m/%Y").date()
        except ValueError:
            self.info.configure(text="Escribe una fecha válida con el formato DD/MM/AAAA.", text_color="#a12c2b")
            return False
        try:
            self.resumen, self.movimientos, self.cierres = self.control.consultar(dia)
        except (ErrorDatos, ValueError) as error:
            self.info.configure(text=str(error), text_color="#a12c2b")
            return False
        self.dia = dia
        r = self.resumen
        ultimo = self.cierres[0] if self.cierres else None
        diferencia = formatear_dinero(ultimo.diferencia) if ultimo else "—"
        for widget, texto in zip(self.indicadores, (formatear_dinero(r.ventas), formatear_dinero(r.esperado), diferencia)):
            widget.configure(text=texto)
        self.indicadores[2].configure(text_color="#a12c2b" if ultimo and ultimo.diferencia else "#132339")
        for widget, valor in zip(self.importes, (r.base, r.efectivo, r.transferencia, r.tarjeta, r.sin_registrar, r.entradas, r.salidas)):
            widget.configure(text=formatear_dinero(valor))
        detalle = f"{r.operaciones} operaciones vigentes · {dia:%d/%m/%Y}"
        if not ultimo:
            detalle += " · Pendiente de cierre"
        elif ultimo.resumen != r:
            detalle += " · Cambios después del último cierre"
        else:
            detalle += f" · Último cierre {formatear_fecha(ultimo.fecha)}"
        self.info.configure(text=detalle, text_color="#4b6073")
        self._mostrar_tabla()
        return True

    def _mostrar_tabla(self):
        self.tabla.delete(*self.tabla.get_children())
        if self.modo.get() == "Cierres":
            self.tabla.heading("valor", text="Diferencia")
            filas = [(c.fecha, f"Contado {formatear_dinero(c.contado)}", formatear_dinero(c.diferencia)) for c in self.cierres]
            vacio = "Sin cierres guardados"
        else:
            self.tabla.heading("valor", text="Monto")
            filas = [(m.fecha, m.motivo, formatear_dinero(m.monto)) for m in self.movimientos]
            vacio = "Sin movimientos de efectivo"
        for indice, (fecha, detalle, importe) in enumerate(filas):
            self.tabla.insert("", "end", iid=str(indice), values=(formatear_fecha(fecha), detalle, importe))
        if not filas:
            self.tabla.insert("", "end", iid="vacio", values=("", vacio, ""))

    def _ver_detalle(self):
        seleccion = self.tabla.selection()
        if not seleccion or seleccion[0] == "vacio":
            return
        indice = int(seleccion[0])
        if self.modo.get() == "Movimientos":
            m = self.movimientos[indice]
            messagebox.showinfo("Movimiento de efectivo", f"{m.motivo}\n{formatear_dinero(m.monto)}\n{formatear_fecha(m.fecha)}", parent=self.app)
            return
        c = self.cierres[indice]
        r = c.resumen
        datos = (("Base inicial", r.base), ("Ventas en efectivo", r.efectivo), ("Transferencias", r.transferencia),
                 ("Tarjetas", r.tarjeta), ("Sin registrar", r.sin_registrar), ("Entradas", r.entradas), ("Salidas", r.salidas),
                 ("Efectivo esperado", r.esperado), ("Efectivo contado", c.contado), ("Diferencia", c.diferencia))
        texto = f"Caja del {self.dia:%d/%m/%Y}\nGuardado el {formatear_fecha(c.fecha)}\n\n"
        texto += "\n".join(f"{etiqueta} · {formatear_dinero(monto)}" for etiqueta, monto in datos)
        if messagebox.askyesno("Detalle del cierre", texto + "\n\n¿Copiar el cierre?", default="no", parent=self.app):
            self.app.clipboard_clear()
            self.app.clipboard_append(texto)
            self.app._estado("Cierre copiado.")

    def _formulario(self, titulo, campos, guardar, descripcion=""):
        dia = self.dia
        ventana = ctk.CTkToplevel(self.app, fg_color="#eef3f8")
        ventana.title(titulo)
        ventana.transient(self.app)
        ventana.resizable(False, False)
        panel = self.app._tarjeta(ventana)
        panel.pack(padx=14, pady=14, fill="both", expand=True)
        self.app._texto(panel, titulo, 19, negrita=True).pack(anchor="w", padx=14, pady=(10, 0))
        self.app._texto(panel, f"Caja del {dia:%d/%m/%Y}", 13, "#4b6073").pack(anchor="w", padx=14)
        if descripcion:
            self.app._texto(panel, descripcion, 13, "#065e57", negrita=True).pack(anchor="w", padx=14, pady=(2, 0))
        variables = []
        entradas = []
        for etiqueta, valor in campos:
            variable = StringVar(ventana, value=valor[0] if isinstance(valor, tuple) else valor)
            self.app._texto(panel, etiqueta, 12, negrita=True).pack(anchor="w", padx=14, pady=(4, 0))
            if isinstance(valor, tuple):
                ctk.CTkSegmentedButton(panel, values=list(valor), variable=variable).pack(fill="x", padx=14)
            else:
                entrada = self.app._entrada(panel, variable, "")
                entrada.configure(width=315)
                entrada.pack(fill="x", padx=14)
                entradas.append(entrada)
            variables.append(variable)
        aviso = self.app._texto(panel, "", 12, "#a12c2b", wraplength=310, justify="left", height=20)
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
            actual = formatear_dinero(self.resumen.base)[2:]
            self._formulario("Base inicial", [("Efectivo al iniciar", actual)], lambda _, dia, monto: self.control.guardar_base(dia, monto))

    def _movimiento(self):
        if self.actualizar():
            self.modo.set("Movimientos")
            self._formulario(
                "Movimiento de efectivo", [("Tipo", ("Entrada", "Salida")), ("Monto", ""), ("Motivo", "")],
                lambda _, dia, tipo, monto, motivo: self.control.registrar_movimiento(dia, tipo, monto, motivo),
            )

    def _cierre(self):
        if not self.actualizar():
            return
        resumen = self.resumen

        def guardar(ventana, dia, monto):
            contado = monto_no_negativo(monto)
            diferencia = contado - resumen.esperado
            if not messagebox.askyesno(
                "Guardar cierre de caja",
                f"Efectivo contado · {formatear_dinero(contado)}\nDiferencia · {formatear_dinero(diferencia)}\n\n¿Guardar el cierre?",
                default="no", parent=ventana,
            ):
                return False
            self.control.cerrar(dia, monto, resumen)
            self.modo.set("Cierres")
            return True

        self._formulario("Cierre de caja", [("Efectivo contado", "")], guardar, f"Efectivo esperado · {formatear_dinero(resumen.esperado)}")
