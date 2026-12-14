# Sistema Tienda

Aplicación local de caja para Windows. Registra ventas, consulta el historial por producto y fecha, revisa el resumen y crea respaldos de la base de datos.

## Abrir desde el código

Ejecuta estos comandos en PowerShell desde la raíz del repositorio.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app_visual.py
```

También puedes ejecutar `main.py` para usar la interfaz de consola. En la ventana de Windows, `F2` abre Caja, `F3` abre Historial y `F4` abre Resumen. En Caja, puedes usar Enter para avanzar por los campos y guardar desde Cantidad.

## Importar Excel

Usa **Importar Excel** y selecciona un archivo `.xlsx`. La aplicación lee la hoja `Ventas` si existe. En los demás casos usa la primera hoja. En la primera fila incluye los encabezados de la tabla.

| Fecha | Producto | Precio unitario | Cantidad |
| --- | --- | --- | --- |
| 13/12/2026 | Arroz | 12.500,00 | 2 |

Puedes usar fechas de Excel, texto `día/mes/año` o fechas ISO. El precio y la cantidad deben contener valores. Antes de guardar, la ventana muestra las fechas, el número de ventas y el total. El sistema omite una segunda importación del mismo conjunto de ventas.

## Guardar y respaldar los datos

La base de datos se guarda en `%LOCALAPPDATA%\SistemaTienda\ventas.sqlite3`. Si existe un historial antiguo en `datos/ventas.json` junto al código o junto al ejecutable, el programa lo incorpora una vez y conserva el archivo original. **Crear respaldo** guarda una copia en la ubicación que elijas.

## Crear un ejecutable portátil

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe -m PyInstaller --onefile --windowed --name SistemaTienda --collect-data customtkinter app_visual.py
```

El archivo se genera en `dist\SistemaTienda.exe`.
