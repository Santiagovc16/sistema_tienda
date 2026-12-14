from tkinter import StringVar

import customtkinter as ctk

from estilo_tienda import ACENTO, ERROR, FUENTE, OPCIONES_SELECTOR, SUAVE

from gestor_ventas import ErrorCampo, METODOS_PAGO, formatear_dinero, validar_pago


class PanelCobro(ctk.CTkFrame):
    def __init__(self, padre, app):
        super().__init__(padre, fg_color="transparent")
        self.total = None
        self.metodo = StringVar(self, value="Efectivo")
        self.recibido = StringVar(self)
        self.grid_columnconfigure((0, 1), weight=1, uniform="cobro")
        app._texto(self, "Medio de pago", 12, negrita=True).grid(row=0, column=0, sticky="w")
        app._texto(self, "Recibido en efectivo", 12, negrita=True).grid(row=0, column=1, sticky="w", padx=(7, 0))
        ctk.CTkOptionMenu(
            self, variable=self.metodo, values=list(METODOS_PAGO), height=31, width=112,
            font=(FUENTE, 13), **OPCIONES_SELECTOR,
        ).grid(row=1, column=0, sticky="ew")
        self.entrada = app._entrada(self, self.recibido, "")
        self.entrada.configure(height=31, width=112)
        self.entrada.grid(row=1, column=1, sticky="ew", padx=(7, 0))
        self.aviso = app._texto(self, "", 12, SUAVE, height=19, wraplength=280, justify="left")
        self.aviso.grid(row=2, column=0, columnspan=2, sticky="w")
        self.metodo.trace_add("write", self._editar)
        self.recibido.trace_add("write", self._editar)
        self._editar()

    def _editar(self, *_):
        efectivo = self.metodo.get() == "Efectivo"
        self.entrada.configure(state="normal" if efectivo else "disabled")
        mensaje = ""
        color = SUAVE
        if efectivo:
            mensaje = "Déjalo vacío para pago exacto."
            if self.recibido.get().strip() and self.total is not None:
                try:
                    _, cambio = validar_pago(self.total, self.metodo.get(), self.recibido.get())
                except ErrorCampo as error:
                    mensaje, color = str(error), ERROR
                else:
                    mensaje, color = f"Cambio · {formatear_dinero(cambio)}", ACENTO
        self.aviso.configure(text=mensaje, text_color=color)

    def actualizar(self, total):
        self.total = total
        self._editar()

    def valores(self):
        metodo = self.metodo.get()
        recibido = self.recibido.get() if metodo == "Efectivo" else ""
        _, cambio = validar_pago(self.total, metodo, recibido)
        return metodo, recibido, cambio

    def limpiar(self):
        self.recibido.set("")
        self.metodo.set("Efectivo")
