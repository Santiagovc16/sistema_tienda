# Sistema Tienda

Aplicación local de caja para Windows. Registra ventas, consulta el historial por producto y fecha, revisa el resumen y crea respaldos de la base de datos.

## Instalar en Windows

Descarga el [instalador de Sistema Tienda](https://github.com/Santiagovc16/sistema_tienda/releases/latest/download/SistemaTienda-Instalador-x64.exe), ábrelo y sigue el asistente en español. El programa queda disponible en Inicio y puedes agregar un acceso directo al escritorio. La instalación funciona en Windows 10 y 11 de 64 bits y se realiza por usuario.

Para actualizar, ejecuta el instalador de la nueva versión. Para quitar el programa, busca **Sistema Tienda** en las aplicaciones instaladas de Windows. El historial se conserva en el perfil del usuario.

## Abrir desde el código

Ejecuta estos comandos en PowerShell desde la raíz del repositorio.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app_visual.py
```

También puedes ejecutar `main.py` para usar la interfaz de consola. En la ventana de Windows, `F2` abre Caja, `F3` abre Historial y `F4` abre Resumen. En Caja, puedes usar Enter para avanzar por los campos y guardar desde Cantidad.

## Registrar y corregir ventas

- Escribe un producto con al menos una letra, un precio positivo con hasta dos decimales y una cantidad entera mayor que cero. Los avisos se muestran junto al campo que debes corregir.
- La caja ofrece el último precio vigente de los productos que ya vendiste. Si el precio se duplica o cae a la mitad, la cantidad llega a 100 unidades o el total llega a $ 5.000.000,00, el programa pide revisar la venta antes de guardarla.
- Busca una venta por producto o por número, por ejemplo `#42`. Desde **Ver detalle** puedes copiar su comprobante interno o anularla indicando el motivo. Las ventas anuladas se conservan en el historial y se excluyen de los totales y las sugerencias.
- Desde **Caja → Ver historial**, selecciona una venta y pulsa **Eliminar venta**. La venta pasa a la papelera y sale de los totales. Para recuperarla, elige **Estado → Papelera**, selecciónala y pulsa **Restaurar venta**. Si estaba anulada antes de eliminarla, vuelve al historial como anulada.
- Para arreglar un producto, precio o cantidad, selecciona una venta vigente y pulsa **Corregir venta**. El programa conserva el número y la fecha de la venta. En **Ver detalle** puedes consultar el motivo y los valores anteriores. El pie del historial muestra el total de las ventas vigentes que coinciden con la búsqueda y el período seleccionados.

## Importar Excel

Usa **Importar Excel** y selecciona un archivo `.xlsx`. La aplicación lee la hoja `Ventas` si existe. En los demás casos usa la primera hoja. En la primera fila incluye los encabezados de la tabla.

| Fecha | Producto | Precio unitario | Cantidad |
| --- | --- | --- | --- |
| 13/12/2026 | Arroz | 12.500,00 | 2 |

Puedes usar fechas de Excel, texto `día/mes/año` o fechas ISO. El precio y la cantidad deben contener valores. Antes de guardar, la ventana muestra las fechas, el número de ventas y el total. El sistema omite una segunda importación del mismo conjunto de ventas.

## Guardar y respaldar los datos

La base de datos se guarda en `%LOCALAPPDATA%\SistemaTienda\ventas.sqlite3`. Si existe un historial antiguo en `datos/ventas.json` junto al código o junto al ejecutable, el programa lo incorpora una vez y conserva el archivo original.

- **Crear respaldo** guarda una copia SQLite completa con las ventas, las anulaciones, la papelera y las correcciones.
- **Historial → Exportar Excel** genera un `.xlsx` de consulta con todas las ventas que coinciden con los filtros, aunque ocupen varias páginas. El archivo incluye fecha, producto, precio, cantidad, total y estado. Para exportar el historial normal completo, selecciona **Todo** y **Todas** y deja vacía la búsqueda.

## Compilar el instalador

Instala [Inno Setup 6 o 7](https://jrsoftware.org/inno-setup/downloads) y prepara el entorno de Python como se indica arriba.

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\instalador\compilar.ps1 -Python .\.venv\Scripts\python.exe -Version 1.4.0
```

El instalador y su suma SHA-256 se generan en `dist\`. Al subir una etiqueta con el formato `v1.0.0`, GitHub Actions compila, prueba la instalación y publica ambos archivos en Releases. También puedes ejecutar el flujo **Instalador de Windows** manualmente con una etiqueta existente.

## Pruebas de calidad

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

GitHub ejecuta estas pruebas en cada cambio de `main`, en las solicitudes de cambio y antes de compilar una versión de Windows.
