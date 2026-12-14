from tkinter import StringVar, messagebox

import customtkinter as ctk

from cierre_caja import BILLETES, MONEDAS, contar_efectivo, resultado_caja
from gestor_ventas import ErrorDatos, formatear_dinero, monto_no_negativo


class VistaConteo(ctk.CTkToplevel):
    def __init__(self, app, control, dia, resumen, al_guardar):
        super().__init__(app, fg_color="#eef3f8")
        self.app = app
        self.control = control
        self.dia = dia
        self.resumen = resumen
        self.al_guardar = al_guardar
        self.title("Contar y cerrar caja")
        self.transient(app)
        self.resizable(False, False)
        self.modo = StringVar(self, value="Billetes y monedas")
        self.cantidades = {valor: StringVar(self) for valor in BILLETES + MONEDAS}
        self.otros = StringVar(self)
        self.total_manual = StringVar(self)
        self.nota = StringVar(self)
        self._subtotales = {}
        self._crear_controles()
        for variable in (*self.cantidades.values(), self.otros, self.total_manual):
            variable.trace_add("write", lambda *_: self._actualizar_resultado())
        self._cambiar_modo()
        self.update_idletasks()
        x = max(0, app.winfo_rootx() + (app.winfo_width() - self.winfo_reqwidth()) // 2)
        y = max(0, app.winfo_rooty() + (app.winfo_height() - self.winfo_reqheight()) // 2)
        self.geometry(f"+{x}+{y}")
        self.bind("<Escape>", lambda _: self.destroy())
        if not self.winfo_viewable():
            self.wait_visibility()
        self.lift()
        self.grab_set()
        self.after_idle(self.primera_cantidad.focus_set)

    def _crear_controles(self):
        panel = self.app._tarjeta(self)
        panel.pack(padx=14, pady=14, fill="both", expand=True)
        panel.grid_columnconfigure(0, weight=1)
        self.app._texto(panel, "Contar y cerrar caja", 22, negrita=True).grid(row=0, column=0, sticky="w", padx=14, pady=(10, 0))
        self.app._texto(panel, f"{self.dia:%d/%m/%Y} · Cuenta el dinero del cajón. Si quedó vacío, escribe 0.", 13, "#4b6073").grid(
            row=1, column=0, sticky="w", padx=14, pady=(0, 7),
        )
        ctk.CTkSegmentedButton(
            panel, variable=self.modo, values=["Billetes y monedas", "Escribir total"], command=lambda _: self._cambiar_modo(),
            fg_color="#29465f", selected_color="#08776e", selected_hover_color="#065e57", unselected_color="#29465f",
            unselected_hover_color="#25445f", text_color="#ffffff",
        ).grid(row=2, column=0, sticky="w", padx=14)

        self.por_piezas = ctk.CTkFrame(panel, fg_color="transparent")
        self.por_piezas.grid(row=3, column=0, sticky="ew", padx=14, pady=4)
        self.por_piezas.grid_columnconfigure((0, 1), weight=1, uniform="piezas")
        billetes = self._grupo(self.por_piezas, "Billetes", BILLETES, 0)
        monedas = self._grupo(self.por_piezas, "Monedas", MONEDAS, 1)
        self.primera_cantidad = billetes[0]
        otro = ctk.CTkFrame(self.por_piezas, fg_color="transparent")
        otro.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self.app._texto(otro, "Otros importes en efectivo", 12, negrita=True).pack(side="left", padx=(0, 8))
        entrada_otros = self.app._entrada(otro, self.otros, "")
        entrada_otros.configure(width=120, height=28)
        entrada_otros.pack(side="left")

        self.por_total = ctk.CTkFrame(panel, fg_color="transparent")
        self.por_total.grid(row=3, column=0, sticky="ew", padx=14, pady=4)
        self.app._texto(self.por_total, "Total de efectivo que contaste", 13, negrita=True).pack(anchor="w")
        self.entrada_total = self.app._entrada(self.por_total, self.total_manual, "")
        self.entrada_total.configure(width=154, height=33)
        self.entrada_total.pack(anchor="w")

        comparacion = ctk.CTkFrame(panel, corner_radius=8, fg_color="#edf3f8")
        comparacion.grid(row=4, column=0, sticky="ew", padx=14, pady=(1, 4))
        comparacion.grid_columnconfigure((0, 1, 2), weight=1, uniform="conteo")
        self.cifras = []
        for columna, titulo in enumerate(("Según el sistema", "Dinero contado", "Resultado")):
            self.app._texto(comparacion, titulo, 12, "#4b6073", negrita=True).grid(row=0, column=columna, sticky="w", padx=8, pady=(3, 0))
            cifra = self.app._texto(comparacion, "—", 15, negrita=True)
            cifra.grid(row=1, column=columna, sticky="w", padx=8, pady=(0, 4))
            self.cifras.append(cifra)
        self.pendientes = self.app._texto(panel, "", 12, "#8b341d", wraplength=490, justify="left")
        self.pendientes.grid(row=5, column=0, sticky="w", padx=14)
        self.app._texto(panel, "Observación del cierre (opcional)", 12, negrita=True).grid(row=6, column=0, sticky="w", padx=14)
        nota = self.app._entrada(panel, self.nota, "")
        nota.configure(height=30)
        nota.grid(row=7, column=0, sticky="ew", padx=14)
        recorrido = [*billetes, *monedas, entrada_otros, nota]
        for actual, siguiente in zip(recorrido, recorrido[1:]):
            actual.bind("<Return>", lambda _, destino=siguiente: destino.focus_set())
        self.entrada_total.bind("<Return>", lambda _: nota.focus_set())
        self.aviso = self.app._texto(panel, "", 12, "#a12c2b", wraplength=490, height=17, justify="left")
        self.aviso.grid(row=8, column=0, sticky="w", padx=14)

        acciones = ctk.CTkFrame(panel, fg_color="transparent")
        acciones.grid(row=9, column=0, sticky="e", padx=14, pady=(1, 10))
        self.app._boton(acciones, "Cancelar", self.destroy, width=80).pack(side="left", padx=(0, 5))
        self.guardar = self.app._boton(acciones, "Guardar cierre", self._guardar, principal=True, width=120)
        self.guardar.pack(side="left")

    def _grupo(self, padre, titulo, denominaciones, columna):
        panel = ctk.CTkFrame(padre, fg_color="transparent")
        panel.grid(row=0, column=columna, sticky="nsew", padx=(0, 12) if columna == 0 else 0)
        panel.grid_columnconfigure(2, weight=1)
        for i, encabezado in enumerate((titulo, "Cantidad", "Subtotal")):
            self.app._texto(panel, encabezado, 12, negrita=True).grid(row=0, column=i, sticky="w" if i < 2 else "e", padx=(0, 5))
        entradas = []
        for fila, valor in enumerate(denominaciones, 1):
            self.app._texto(panel, formatear_dinero(valor * 100)[:-3], 12).grid(row=fila, column=0, sticky="w", padx=(0, 7))
            entrada = self.app._entrada(panel, self.cantidades[valor], "")
            entrada.configure(height=26, width=54, justify="right")
            entrada.grid(row=fila, column=1, pady=1)
            subtotal = self.app._texto(panel, "—", 12, "#4b6073", width=84, anchor="e")
            subtotal.grid(row=fila, column=2, sticky="e", padx=(4, 0))
            self._subtotales[valor] = subtotal
            entradas.append(entrada)
        return entradas

    def _cambiar_modo(self):
        manual = self.modo.get() == "Escribir total"
        mostrar, ocultar = (self.por_total, self.por_piezas) if manual else (self.por_piezas, self.por_total)
        ocultar.grid_remove()
        mostrar.grid()
        destino = self.entrada_total if manual else self.primera_cantidad
        self.after_idle(destino.focus_set)
        self._actualizar_resultado()

    def _valores(self):
        if self.modo.get() == "Escribir total":
            texto = self.total_manual.get().strip()
            return (monto_no_negativo(texto), None) if texto else (None, None)
        datos = {valor: variable.get() for valor, variable in self.cantidades.items()}
        otros = self.otros.get()
        if not any(texto.strip() for texto in (*datos.values(), otros)):
            return None, None
        conteo = contar_efectivo(datos, otros)
        return conteo.total, conteo

    def _actualizar_resultado(self):
        try:
            contado, conteo = self._valores()
        except ValueError as error:
            contado, conteo = None, None
            self.aviso.configure(text=str(error))
        else:
            self.aviso.configure(text="")
        piezas = dict(conteo.piezas) if conteo else {}
        for valor, subtotal in self._subtotales.items():
            cantidad = piezas.get(valor)
            subtotal.configure(text=formatear_dinero(cantidad * valor * 100) if cantidad else "—")
        esperado = self.resumen.esperado
        diferencia = contado - esperado if contado is not None else None
        texto = resultado_caja(diferencia) if diferencia is not None else "Por contar"
        self.cifras[0].configure(text=formatear_dinero(esperado))
        self.cifras[1].configure(text=formatear_dinero(contado) if contado is not None else "—")
        self.cifras[2].configure(text=texto, text_color="#4b6073" if diferencia is None else "#a12c2b" if diferencia else "#065e57")
        self.pendientes.configure(text="\n".join(self._pendientes()))
        self.guardar.configure(state="normal" if contado is not None else "disabled")

    def _pendientes(self):
        pendientes = []
        if self.resumen.fondo_registrado is False:
            pendientes.append("Fondo sin registrar. El sistema calcula con un fondo de $ 0,00.")
        if self.resumen.sin_registrar:
            pendientes.append(f"Ventas sin medio de pago por {formatear_dinero(self.resumen.sin_registrar)} pendientes de clasificar.")
        if self.resumen.esperado < 0:
            pendientes.append("El saldo esperado quedó negativo. Revisa los retiros o el fondo.")
        return pendientes

    def _guardar(self):
        try:
            contado, conteo = self._valores()
            if contado is None:
                return
            saldo = contado - self.resumen.esperado
            pendientes = self._pendientes()
            if saldo or pendientes:
                detalle = f"{resultado_caja(saldo)}\n"
                if pendientes:
                    detalle += "\n" + "\n".join(pendientes) + "\n"
                if not messagebox.askyesno("Confirmar cierre", detalle + "\n¿Guardar el cierre con estos datos?", default="no", parent=self):
                    return
            cierre = self.control.cerrar(
                self.dia, formatear_dinero(contado)[2:], self.resumen, conteo=conteo, nota=self.nota.get(),
            )
        except ErrorDatos as error:
            try:
                self.resumen, _, _ = self.control.consultar(self.dia)
                self._actualizar_resultado()
            except ErrorDatos:
                pass
            self.aviso.configure(text=str(error))
            return
        except ValueError as error:
            self.aviso.configure(text=str(error))
            return
        self.destroy()
        self.al_guardar(cierre)
