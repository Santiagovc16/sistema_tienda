from tkinter import ttk

import customtkinter as ctk
from PIL import Image, ImageDraw

FUENTE = "Segoe UI"
FONDO = ("#F0F4F8", "#0D131D")
SUPERFICIE = ("#FFFFFF", "#151F2E")
CONTROL = ("#E8EFF5", "#202E41")
CONTROL_HOVER = ("#D9E5EE", "#2B3D54")
ENTRADA = ("#F8FAFC", "#101927")
BORDE = ("#D3DFEA", "#2D4056")
TEXTO = ("#122134", "#EEF5FC")
SUAVE = ("#445970", "#AFBFD4")
TEXTO_DESHABILITADO = ("#63788D", "#90A2B9")
PRINCIPAL = ("#08756A", "#62E4CE")
PRINCIPAL_HOVER = ("#065D54", "#8CF0DF")
SERIE_BARRAS = ("#47758E", "#488C90")
SOBRE_PRINCIPAL = ("#FFFFFF", "#082824")
ACENTO = ("#076B61", "#78E8D5")
ACENTO_FONDO = ("#DDF5EF", "#143832")
ERROR = ("#9E2639", "#FFADB6")
ERROR_FONDO = ("#FFF0F2", "#402737")
ERROR_HOVER = ("#F8DCE2", "#523042")
ACCION_DESTRUCTIVA = ("#A5263B", "#A5263B")
ACCION_DESTRUCTIVA_HOVER = ("#842034", "#842034")
AVISO = ("#814812", "#F8CD88")
AVISO_FONDO = ("#FFF4E3", "#382B25")
NOCHE_TEXTO = ("#254C83", "#BBDAFF")
NOCHE_FONDO = ("#E2ECFA", "#243851")
LATERAL = ("#FFFFFF", "#111A28")
ALTERNADO = ("#F4F8FB", "#192536")
SELECCION = ("#DAEFE9", "#214440")

OPCIONES_SELECTOR = {
    "fg_color": CONTROL, "button_color": CONTROL, "button_hover_color": CONTROL_HOVER,
    "text_color": TEXTO, "dropdown_fg_color": SUPERFICIE, "dropdown_text_color": TEXTO,
    "dropdown_hover_color": CONTROL_HOVER, "dropdown_font": (FUENTE, 13),
}
OPCIONES_SEGMENTOS = {
    "fg_color": CONTROL, "selected_color": SELECCION, "selected_hover_color": SELECCION,
    "unselected_color": CONTROL, "unselected_hover_color": CONTROL_HOVER, "text_color": TEXTO, "font": (FUENTE, 12),
}


def color_activo(color):
    return color[ctk.get_appearance_mode() == "Dark"]


def configurar_tablas(ventana):
    estilo = ttk.Style(ventana)
    estilo.theme_use("clam")
    fondo, texto = color_activo(SUPERFICIE), color_activo(TEXTO)
    control, borde = color_activo(CONTROL), color_activo(BORDE)
    estilo.configure("Tienda.Treeview", rowheight=34, background=fondo, fieldbackground=fondo,
                     foreground=texto, borderwidth=0, bordercolor=fondo, lightcolor=fondo, darkcolor=fondo, font=(FUENTE, 10))
    estilo.configure("Tienda.Treeview.Heading", relief="flat", borderwidth=0, padding=(5, 8),
                     background=control, foreground=color_activo(SUAVE), font=(FUENTE, 10, "bold"))
    estilo.map("Tienda.Treeview", background=[("selected", color_activo(SELECCION))], foreground=[("selected", texto)])
    estilo.map("Tienda.Treeview.Heading", background=[("active", color_activo(CONTROL_HOVER))])
    estilo.configure("Vertical.TScrollbar", background=control, troughcolor=fondo, bordercolor=fondo,
                     lightcolor=control, darkcolor=control, arrowcolor=color_activo(SUAVE), arrowsize=10, gripcount=0)
    estilo.map("Vertical.TScrollbar", background=[("active", borde), ("pressed", color_activo(CONTROL_HOVER))])
    pendientes = list(ventana.winfo_children())
    while pendientes:
        widget = pendientes.pop()
        if isinstance(widget, ttk.Treeview):
            colorear_filas(widget)
        pendientes.extend(widget.winfo_children())


def colorear_filas(tabla):
    tabla.tag_configure("alterno", background=color_activo(ALTERNADO))
    tabla.tag_configure("anulada", foreground=color_activo(ERROR), background=color_activo(ERROR_FONDO))
    tabla.tag_configure("revisar", foreground=color_activo(AVISO))
    tabla.tag_configure("critico", foreground=color_activo(ERROR))
    tabla.tag_configure("alerta", foreground=color_activo(AVISO))


class BotonTienda(ctk.CTkButton):
    def __init__(self, padre, *, fg_color, state="normal", **opciones):
        self._fondo_activo = fg_color
        fondo = CONTROL if state == "disabled" else fg_color
        super().__init__(padre, fg_color=fondo, state=state, text_color_disabled=TEXTO_DESHABILITADO, **opciones)

    def configure(self, require_redraw=False, **opciones):
        if "fg_color" in opciones:
            self._fondo_activo = opciones["fg_color"]
        if "fg_color" in opciones or "state" in opciones:
            estado = opciones.get("state", self.cget("state"))
            opciones["fg_color"] = CONTROL if estado == "disabled" else self._fondo_activo
        super().configure(require_redraw=require_redraw, **opciones)


TRAZOS = {
    "Tienda": (((2, 7), (4, 3), (16, 3), (18, 7), (18, 10), (16, 11), (13, 9), (10, 11), (7, 9), (4, 11), (2, 10), (2, 7)),
               ((4, 11), (4, 17), (16, 17), (16, 11)), ((8, 17), (8, 13), (12, 13), (12, 17))),
    "Caja": (((4, 8), (5, 4), (12, 4), (13, 8)), ((3, 9), (17, 9), (17, 16), (3, 16), (3, 9)),
              ((3, 12), (17, 12)), ((8, 14), (12, 14))),
    "Inventario": (((3, 6), (10, 3), (17, 6), (17, 14), (10, 17), (3, 14), (3, 6), (10, 9), (17, 6)), ((10, 9), (10, 17))),
    "Historial": (((5, 3), (15, 3), (15, 17), (12, 15), (10, 17), (8, 15), (5, 17), (5, 3)), ((8, 7), (12, 7)), ((8, 10), (12, 10))),
    "Resumen": (((3, 4), (3, 16), (17, 16)), ((7, 13), (7, 10)), ((11, 13), (11, 7)), ((15, 13), (15, 4))),
    "Cierre de caja": (((3, 5), (17, 5), (17, 15), (3, 15), (3, 5)), ((6, 15), (6, 17)), ((14, 15), (14, 17)),
                      ((7, 10), (9, 12), (13, 8))),
}


def icono(nombre, colores=ACENTO, tamaño=18):
    imagenes = []
    for tinta in colores:
        imagen = Image.new("RGBA", (80, 80))
        dibujo = ImageDraw.Draw(imagen)
        for trazo in TRAZOS[nombre]:
            puntos = [(x * 4, y * 4) for x, y in trazo]
            dibujo.line(puntos, fill=tinta, width=6, joint="curve")
            for x, y in (puntos[0], puntos[-1]):
                dibujo.ellipse((x - 2, y - 2, x + 2, y + 2), fill=tinta)
        imagenes.append(imagen)
    return ctk.CTkImage(light_image=imagenes[0], dark_image=imagenes[1], size=(tamaño, tamaño))
