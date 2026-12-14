from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from tkinter import Canvas, StringVar, ttk

import customtkinter as ctk

from estilo_tienda import (
    ACENTO, ACENTO_FONDO, AVISO, AVISO_FONDO, BORDE, CONTROL, CONTROL_HOVER, ERROR, FONDO, FUENTE,
    PRINCIPAL, SELECCION, SERIE_BARRAS, SUAVE, SUPERFICIE, TEXTO, color_activo, colorear_filas,
)

from analisis_ventas import (
    ALERTAS, DIAS_HISTORIAL, DIAS_MINIMOS_HISTORIAL, DIAS_MINIMOS_VENTA, REVISION, estimar_reposicion, mas_vendidos,
)
from gestor_ventas import ErrorDatos, formatear_dinero, texto_busqueda

FILTROS_REPOSICION = ("Alertas", "Pronóstico", "Por revisar", "Todos")


class VistaResumen(ctk.CTkFrame):
    def __init__(self, padre, app):
        super().__init__(padre, fg_color="transparent")
        self.app = app
        self._hoy = None
        self._catalogo = None
        self._ventas_recientes = []
        self._movimientos = []
        self._proyecciones = []
        self.buscar = StringVar(self)
        self._crear_controles()
        self.buscar.trace_add("write", lambda *_: self._mostrar_reposicion())

    def _crear_controles(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        barra.grid_columnconfigure(0, weight=1)
        self.app._texto(barra, "Período de ventas", 13, negrita=True).grid(row=0, column=0, sticky="w")
        self.periodo = self.app._periodos(barra, "Hoy", self.actualizar)
        self.periodo.grid(row=0, column=1, sticky="e", padx=(0, 6))
        self.app._boton(barra, "Actualizar", self.actualizar, width=86).grid(row=0, column=2)

        indicadores = ctk.CTkFrame(self, fg_color="transparent")
        indicadores.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        indicadores.grid_columnconfigure((0, 1, 2), weight=1, uniform="ventas")
        self.metricas = []
        for columna, titulo in enumerate(("Total vendido", "Ventas registradas", "Promedio por venta")):
            tarjeta = self.app._tarjeta(indicadores)
            tarjeta.grid(row=0, column=columna, sticky="nsew", padx=(0, 8) if columna < 2 else 0)
            if columna == 0:
                tarjeta.configure(fg_color=ACENTO_FONDO)
            self.app._texto(tarjeta, titulo, 12, SUAVE, negrita=True).pack(anchor="w", padx=12, pady=(7, 0))
            cifra = self.app._texto(tarjeta, "—", 21, negrita=True)
            cifra.pack(anchor="w", padx=12, pady=(0, 7))
            self.metricas.append(cifra)

        aviso = self.panel_alerta = self.app._tarjeta(self)
        aviso.grid(row=2, column=0, sticky="ew", pady=(0, 3))
        aviso.grid_columnconfigure(0, weight=1)
        self.alerta = self.app._texto(aviso, "", 13, SUAVE, negrita=True, wraplength=440, justify="left")
        self.alerta.grid(row=0, column=0, sticky="w", padx=11, pady=5)
        self.app._boton(aviso, "Ver reposición", self._abrir_reposicion, width=109).grid(row=0, column=1, padx=7, pady=5)

        self.paneles = ctk.CTkTabview(
            self, fg_color=FONDO, border_width=0,
            segmented_button_fg_color=CONTROL, segmented_button_selected_color=SELECCION,
            segmented_button_selected_hover_color=SELECCION, segmented_button_unselected_color=CONTROL,
            segmented_button_unselected_hover_color=CONTROL_HOVER, text_color=TEXTO,
        )
        self.paneles.grid(row=3, column=0, sticky="nsew")
        self._crear_ventas(self.paneles.add("Ventas"))
        self._crear_reposicion(self.paneles.add("Reposición"))

    def _crear_ventas(self, panel):
        panel.grid_columnconfigure(0, weight=2, uniform="ventas")
        panel.grid_columnconfigure(1, weight=3, uniform="ventas")
        panel.grid_rowconfigure(0, weight=1)
        grafico = self.app._tarjeta(panel)
        grafico.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        grafico.grid_columnconfigure(0, weight=1)
        grafico.grid_rowconfigure(1, weight=1)
        self.app._texto(grafico, "Ventas de los últimos 7 días", 14, negrita=True).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 0))
        self.grafico = Canvas(grafico, bg=color_activo(SUPERFICIE), highlightthickness=0, width=215, height=90)
        self.grafico.grid(row=1, column=0, sticky="nsew", padx=8, pady=(3, 8))
        self.grafico.bind("<Configure>", lambda _: self._dibujar_grafico())

        ranking = self.app._tarjeta(panel)
        ranking.grid(row=0, column=1, sticky="nsew")
        ranking.grid_columnconfigure(0, weight=1)
        ranking.grid_rowconfigure(1, weight=1)
        self.titulo_ranking = self.app._texto(ranking, "Más vendidos por unidades", 14, negrita=True)
        self.titulo_ranking.grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(5, 2))
        self.ranking = self._tabla(ranking, 1, (
            ("nombre", "Producto", 130, "w"), ("unidades", "Unid.", 56, "e"), ("importe", "Importe", 94, "e"),
        ))

    def _crear_reposicion(self, panel):
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(1, weight=1)
        herramientas = ctk.CTkFrame(panel, fg_color="transparent")
        herramientas.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        herramientas.grid_columnconfigure(1, weight=1)
        self.app._texto(herramientas, "Buscar producto", 12, negrita=True).grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.app._entrada(herramientas, self.buscar, "").grid(row=0, column=1, sticky="ew", padx=(0, 6))
        self.filtro = self.app._periodos(herramientas, "Alertas", self._mostrar_reposicion, FILTROS_REPOSICION, ancho=112)
        self.filtro.grid(row=0, column=2, padx=(0, 6))
        self.ver_inventario = self.app._boton(herramientas, "Ver en inventario", self._ver_inventario, width=127, state="disabled")
        self.ver_inventario.grid(row=0, column=3)

        tarjeta = self.app._tarjeta(panel)
        tarjeta.grid(row=1, column=0, sticky="nsew")
        tarjeta.grid_columnconfigure(0, weight=1)
        tarjeta.grid_rowconfigure(0, weight=1)
        self.reposicion = self._tabla(tarjeta, 0, (
            ("nombre", "Producto", 143, "w"), ("stock", "Existencias", 88, "e"), ("ritmo", "Unid./día", 76, "e"),
            ("dias", "Días estimados", 99, "e"), ("estado", "Estado", 124, "w"),
        ))
        self.reposicion.bind("<<TreeviewSelect>>", lambda _: self._seleccion_reposicion())
        self.reposicion.bind("<Double-1>", lambda evento: self._ver_inventario() if self.reposicion.identify_row(evento.y) else None)
        self.reposicion.bind("<Return>", lambda _: self._ver_inventario())
        self.base_prevision = self.app._texto(panel, "", 12, SUAVE, wraplength=584, justify="left")
        self.base_prevision.grid(row=2, column=0, sticky="w", pady=(4, 0))

    @staticmethod
    def _tabla(padre, fila, columnas):
        tabla = ttk.Treeview(padre, columns=[clave for clave, *_ in columnas], show="headings",
                             style="Tienda.Treeview", selectmode="browse", height=3)
        tabla.grid(row=fila, column=0, sticky="nsew", padx=(8, 0), pady=(5, 7))
        for clave, titulo, ancho, alineacion in columnas:
            tabla.heading(clave, text=titulo, anchor=alineacion)
            tabla.column(clave, width=ancho, minwidth=ancho // 2, stretch=clave == "nombre", anchor=alineacion)
        barra = ttk.Scrollbar(padre, orient="vertical", command=tabla.yview)
        barra.grid(row=fila, column=1, sticky="ns", padx=(0, 7), pady=(5, 7))
        tabla.configure(yscrollcommand=barra.set)
        colorear_filas(tabla)
        return tabla

    def actualizar(self):
        hoy = date.today()
        try:
            ventas = self.app._ventas_periodo(self.periodo, solo_vigentes=True)
            self._ventas_recientes = self.app.tienda.consultar(hoy - timedelta(days=DIAS_HISTORIAL), hoy, solo_vigentes=True)
        except ErrorDatos as error:
            self.app._estado(str(error), ERROR)
            return
        self._hoy = hoy
        total = sum(venta.total_centavos for venta in ventas)
        operaciones = len({venta.lote_id or venta.id for venta in ventas})
        promedio = int((Decimal(total) / operaciones).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if operaciones else 0
        for widget, valor in zip(self.metricas, (formatear_dinero(total), str(operaciones), formatear_dinero(promedio))):
            widget.configure(text=valor)
        conteo = Counter(fecha for fecha, _ in {(v.fecha[:10], v.lote_id or v.id) for v in self._ventas_recientes})
        self._movimientos = [(dia, conteo[dia.isoformat()]) for dia in (hoy - timedelta(days=n) for n in range(6, -1, -1))]
        self._dibujar_grafico()
        self.ranking.delete(*self.ranking.get_children())
        ordenados = mas_vendidos(ventas)
        for indice, producto in enumerate(ordenados):
            self.ranking.insert("", "end", values=(producto.nombre, producto.unidades, formatear_dinero(producto.importe)),
                                tags=("alterno",) if indice % 2 else ())
        self.titulo_ranking.configure(text=f"Más vendidos por unidades · {len(ordenados)}" if ordenados else "Sin ventas en este período")
        self.app.inventario.sondear()
        self._actualizar_reposicion()

    def sondear(self):
        if self._hoy != date.today():
            self.actualizar()
        else:
            inventario = self.app.inventario
            catalogo = inventario.catalogo if inventario.lectura_valida else None
            if catalogo != self._catalogo:
                self._actualizar_reposicion()

    def _actualizar_reposicion(self):
        inventario = self.app.inventario
        catalogo = inventario.catalogo if inventario.lectura_valida else None
        if catalogo != self._catalogo:
            self.reposicion.selection_remove(*self.reposicion.selection())
        self._catalogo = catalogo
        self._proyecciones = []
        dias = 0
        if self._catalogo and self._hoy is not None:
            self._proyecciones, dias = estimar_reposicion(self._catalogo.productos, self._ventas_recientes, self._hoy)
        conteo = Counter(p.estado for p in self._proyecciones)
        detalles = []
        if conteo[ALERTAS[0]]:
            detalles.append(f"Agotados {conteo[ALERTAS[0]]}")
        previstos = conteo[ALERTAS[1]] + conteo[ALERTAS[2]]
        if previstos:
            detalles.append(f"En 7 días o menos {previstos}")
        if conteo[ALERTAS[3]]:
            detalles.append(f"Stock bajo {conteo[ALERTAS[3]]}")
        if detalles:
            texto = "Reposición · " + " · ".join(detalles)
        elif not self._catalogo:
            texto = "Carga o actualiza el Excel para consultar la reposición."
        elif any(conteo[estado] for estado in REVISION):
            texto = f"Reposición · {sum(conteo[estado] for estado in REVISION)} productos por revisar"
        else:
            texto = "Reposición · Sin alertas detectadas"
        self.panel_alerta.configure(fg_color=AVISO_FONDO if detalles else SUPERFICIE)
        self.alerta.configure(text=texto, text_color=AVISO if detalles else SUAVE)
        if self._catalogo:
            guardado = datetime.fromtimestamp(self._catalogo.sello[0] / 1_000_000_000).strftime("%d/%m/%Y %H:%M")
            fuente = f"Excel guardado el {guardado} · {dias} días completos de historial."
            criterios = f"La estimación requiere {DIAS_MINIMOS_HISTORIAL} días de historial y ventas en {DIAS_MINIMOS_VENTA} días distintos por producto."
            self.base_prevision.configure(text=f"{fuente}\n{criterios}")
        else:
            self.base_prevision.configure(text="Selecciona un archivo en Inventario para usar sus existencias.")
        self._mostrar_reposicion()

    def _abrir_reposicion(self):
        self.paneles.set("Reposición")

    @staticmethod
    def _decimales(valor):
        return f"{float(valor):.1f}".replace(".", ",")

    def _mostrar_reposicion(self):
        anterior = self.reposicion.selection()
        self.reposicion.delete(*self.reposicion.get_children())
        filtro = self.filtro.get()
        estados_visibles = {"Alertas": ALERTAS, "Pronóstico": ALERTAS[1:3], "Por revisar": REVISION}.get(filtro)
        consulta = texto_busqueda(self.buscar.get().strip())
        visibles = 0
        for fila in self._proyecciones:
            if consulta not in texto_busqueda(fila.nombre):
                continue
            if estados_visibles is not None and fila.estado not in estados_visibles:
                continue
            ritmo = "—" if fila.unidades_por_dia is None else self._decimales(fila.unidades_por_dia)
            duracion = "—"
            if fila.dias_restantes is not None:
                duracion = "< 1 día" if fila.dias_restantes < 1 else f"{self._decimales(fila.dias_restantes)} d"
            etiqueta = "alterno" if visibles % 2 else ""
            if fila.estado in ALERTAS:
                etiqueta = "critico" if fila.estado in ALERTAS[:2] else "alerta"
            self.reposicion.insert("", "end", iid=str(fila.fila), values=(
                fila.nombre, "—" if fila.existencias is None else fila.existencias, ritmo, duracion, fila.estado,
            ), tags=(etiqueta,) if etiqueta else ())
            visibles += 1
        if anterior and self.reposicion.exists(anterior[0]):
            self.reposicion.selection_set(anterior[0])
            self.reposicion.see(anterior[0])
        if visibles == 0:
            texto = "No hay productos con este filtro" if self._catalogo else "Excel de inventario no disponible"
            self.reposicion.insert("", "end", iid="vacio", values=(texto, "", "", "", ""))
        self._seleccion_reposicion()

    def _seleccion_reposicion(self):
        seleccion = self.reposicion.selection()
        fila = seleccion[0] if seleccion and seleccion[0] != "vacio" else None
        self.ver_inventario.configure(state="normal" if fila or self._catalogo is None else "disabled")
        return fila

    def _ver_inventario(self):
        fila = self._seleccion_reposicion()
        catalogo = self._catalogo
        if fila is None and catalogo is not None:
            return
        self.app.abrir("Inventario")
        inventario = self.app.inventario
        if fila is not None and inventario.lectura_valida and inventario.catalogo == catalogo:
            inventario.seleccionar_fila(fila)

    def _dibujar_grafico(self):
        self.grafico.delete("all")
        ancho, alto = self.grafico.winfo_width(), self.grafico.winfo_height()
        if not self._movimientos or ancho <= 10 or alto <= 55:
            return
        pico = max(max(n for _, n in self._movimientos), 1)
        piso = alto - 28
        paso = (ancho - 10) / 7
        tinta_linea = color_activo(BORDE)
        for fraccion in (0.25, 0.5, 0.75, 1):
            nivel = piso - (piso - 24) * fraccion
            self.grafico.create_line(5, nivel, ancho - 5, nivel, fill=tinta_linea, dash=(2, 4))
        self.grafico.create_line(5, piso, ancho - 5, piso, fill=tinta_linea)
        for indice, (dia, cantidad) in enumerate(self._movimientos):
            x = 5 + paso * (indice + 0.5)
            barra = min(16, paso * 0.27)
            altura = max(2, int((piso - 24) * cantidad / pico))
            hoy = dia == self._hoy
            color = PRINCIPAL if hoy else SERIE_BARRAS
            self.grafico.create_rectangle(x - barra, piso - altura, x + barra, piso, fill=color_activo(color) if cantidad else tinta_linea, width=0)
            self.grafico.create_text(x, piso - altura - 11, text=str(cantidad), fill=color_activo(TEXTO if hoy else SUAVE), font=(FUENTE, 9))
            self.grafico.create_text(x, piso + 13, text=dia.strftime("%d/%m"), fill=color_activo(ACENTO if hoy else SUAVE), font=(FUENTE, 8))

    def actualizar_apariencia(self):
        self.grafico.configure(bg=color_activo(SUPERFICIE))
        self._dibujar_grafico()
