# Sistema Tienda

Aplicación local de caja para Windows. Consulta el inventario y sus precios, registra ventas, revisa el historial y restaura respaldos de la base de datos.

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

También puedes ejecutar `main.py` para usar la interfaz de consola. En la ventana de Windows, `F2` abre Caja, `F3` abre Historial, `F4` abre Resumen, `F5` abre Inventario y `F6` abre Cierre de caja. En Caja, puedes usar Enter para avanzar por los campos y guardar desde Cantidad.

En **Apariencia**, al pie del menú lateral, puedes elegir **Claro** u **Oscuro**. La aplicación recuerda tu elección al volver a abrirla. El encabezado muestra la hora del equipo y la tarifa vigente del inventario.

## Consultar inventario y vender

- Abre **Inventario** con `F5`. Usa **Cargar Excel** para seleccionar `INVENTARIO1.1.xlsx` u otro `.xlsx` con los encabezados **Producto**, **Cantidad**, **Precio venta** y **Noche**. El programa busca el archivo inicial en Descargas y recuerda la ubicación elegida.
- Busca por una o varias palabras del nombre, en cualquier orden. Usa `Ctrl+F` para enfocar la búsqueda, `Enter` para seleccionar el primer resultado y `Esc` para limpiar. **Anterior** y **Siguiente** recorren los resultados de 60 en 60.
- El guion indica un dato ausente o inválido. La columna **SIX** se ignora. Al guardar en Excel, la aplicación vuelve a leerlo en segundo plano y actualiza las existencias y precios. También puedes pulsar **Actualizar**.
- En **Existencias** puedes filtrar los productos agotados, los que tienen cinco unidades o menos y los que necesitan un dato de cantidad.
- La tarifa diurna aplica desde las 9:00 a. m. hasta antes de las 9:00 p. m. según el reloj del computador. Durante la noche, una celda vacía o con cero mantiene el precio normal. Si hay un valor positivo en **Noche**, selecciónalo y usa **Revisar noche** después de comprobar que es el precio de una unidad. Un cambio del precio en Excel vuelve a dejarlo pendiente. Los productos con precio diurno ausente requieren corregir el Excel para venderlos desde Inventario.
- Selecciona un producto, indica la cantidad y pulsa **Agregar a venta**. En **Ver venta** revisa los importes y registra el conjunto en una operación. Puedes buscar tus operaciones en el historial por número, por ejemplo `#42`. Una tarifa nocturna pendiente debe validarse antes de registrar ese producto desde Inventario durante la noche.
- El inventario funciona sin conexión y abre el Excel en modo de lectura. Las existencias reflejan el archivo y se actualizan cuando guardas cambios en Excel.

## Registrar y corregir ventas

- Escribe un producto con al menos una letra, un precio positivo con hasta dos decimales y una cantidad entera mayor que cero. Los avisos se muestran junto al campo que debes corregir.
- La caja ofrece el último precio vigente de los productos que ya vendiste. Si el precio se duplica o cae a la mitad, la cantidad llega a 100 unidades o el total llega a $ 5.000.000,00, el programa pide revisar la venta antes de guardarla.
- Al cobrar, elige **Efectivo**, **Transferencia** o **Tarjeta**. En efectivo puedes escribir cuánto recibiste para calcular el cambio. Si el pago es exacto, deja vacío ese campo. Las ventas anteriores y las importadas conservan **Sin registrar** hasta que les asignes un medio de pago.
- Busca una venta por producto o por número, por ejemplo `#42`. Desde **Ver detalle** puedes copiar su comprobante interno o anularla indicando el motivo. Las ventas anuladas se conservan en el historial y se excluyen de los totales y las sugerencias.
- El filtro **Pago** separa las ventas por medio. En **Ver detalle → Ver pago** puedes corregir el medio de pago de toda la operación indicando un motivo. El historial de correcciones conserva los datos anteriores.
- Desde **Caja → Ver historial**, selecciona una venta y pulsa **Eliminar venta**. La venta pasa a la papelera y sale de los totales. Para recuperarla, elige **Estado → Papelera**, selecciónala y pulsa **Restaurar venta**. Si estaba anulada antes de eliminarla, vuelve al historial como anulada.
- Para arreglar un producto, precio o cantidad, selecciona una venta vigente y pulsa **Corregir venta**. El programa conserva el número y la fecha de la venta. En **Ver detalle** puedes consultar el motivo y los valores anteriores. El pie del historial muestra el total de las ventas vigentes que coinciden con la búsqueda y el período seleccionados.

## Revisar los productos más vendidos y las alertas de reposición

- Abre **Resumen** con `F4` y elige un período. El ranking muestra todos los productos vendidos, ordenados por unidades, y cuánto se vendió de cada uno. Solo cuenta ventas vigentes.
- Abre **Reposición** para ver agotados, existencias bajas y productos que podrían acabarse en una semana. Puedes filtrar todas las alertas, solo las de pronóstico, los productos por revisar o todo el catálogo y abrir la fila correspondiente del inventario.
- La duración estimada divide las existencias del Excel por las unidades vendidas al día. Usa hasta 30 días completos de ventas recientes y exige al menos siete días de historial y ventas en tres días distintos para el producto. Los nombres duplicados y las existencias sin dato se marcan para revisión. Las filas con un conteo claro de una a cinco unidades se señalan como stock bajo cuando no hay una alerta más urgente.
- La tabla muestra la fecha en que se guardó el Excel. Mantén sus cantidades al día para que las estimaciones reflejen las existencias de la tienda.

## Cuadrar el efectivo

1. Abre **Cierre de caja** con `F6` y elige el día. En **Fondo de cambio** registra el dinero con el que abrió el cajón. Si abrió vacío, registra `0`.
2. Usa **Registrar entrada o retiro** para el efectivo ajeno a una venta, como cambio adicional, un pago a proveedor o un retiro para guardar dinero. Indica el monto y el motivo.
3. El **Efectivo esperado** suma el fondo, las ventas en efectivo y las entradas, y resta los retiros. Las transferencias y tarjetas aparecen en el total de ventas y por separado del efectivo. Las ventas sin medio registrado quedan pendientes de clasificar.
4. En **Contar y cerrar caja**, escribe cuántos billetes y monedas tienes o elige **Escribir total** si ya contaste. La pantalla muestra **Caja cuadrada**, cuánto falta o cuánto sobra. Puedes dejar una observación y guardar.
5. En **Cierres guardados**, abre **Ver detalle** para revisar o copiar las cifras, la observación y el conteo por denominación. Si luego se corrige una operación, puedes guardar un nuevo cierre conservando el anterior.

## Importar Excel

Usa **Importar ventas** y selecciona un archivo `.xlsx`. La aplicación lee la hoja `Ventas` si existe. En los demás casos usa la primera hoja. En la primera fila incluye los encabezados de la tabla.

| Fecha | Producto | Precio unitario | Cantidad |
| --- | --- | --- | --- |
| 13/12/2026 | Arroz | 12.500,00 | 2 |

Puedes usar fechas de Excel, texto `día/mes/año` o fechas ISO. El precio y la cantidad deben contener valores. Antes de guardar, la ventana muestra las fechas, el número de ventas y el total. El sistema omite una segunda importación del mismo conjunto de ventas.

## Guardar y respaldar los datos

La base de datos se guarda en `%LOCALAPPDATA%\SistemaTienda\ventas.sqlite3`. Si existe un historial antiguo en `datos/ventas.json` junto al código o junto al ejecutable, el programa lo incorpora una vez y conserva el archivo original.

- **Crear respaldo** guarda una copia SQLite completa con las ventas, el historial de cambios, los movimientos, los cierres de caja y la configuración. Guarda también el Excel de inventario si quieres usarlo en otro equipo.
- **Restaurar respaldo** revisa una copia `.sqlite3` y pide confirmación para recuperar su historial. Antes de sustituir los datos actuales, guarda una copia de seguridad automática en `%LOCALAPPDATA%\SistemaTienda\respaldos`.
- **Historial → Exportar Excel** genera un `.xlsx` de consulta con todas las ventas que coinciden con los filtros, aunque ocupen varias páginas. Incluye fecha, producto, precio, cantidad, total, estado, medio de pago y operación. Para exportar el historial normal completo, selecciona **Todo**, **Todas** y **Todos** y deja vacía la búsqueda.

## Compilar el instalador

Instala [Inno Setup 6 o 7](https://jrsoftware.org/inno-setup/downloads) y prepara el entorno de Python como se indica arriba.

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\instalador\compilar.ps1 -Python .\.venv\Scripts\python.exe -Version 1.10.0
```

El instalador y su suma SHA-256 se generan en `dist\`. Al subir una etiqueta con el formato `v1.0.0`, GitHub Actions compila, prueba la instalación y publica ambos archivos en Releases. También puedes ejecutar el flujo **Instalador de Windows** manualmente con una etiqueta existente.

## Pruebas de calidad

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

GitHub ejecuta estas pruebas en cada cambio de `main`, en las solicitudes de cambio y antes de compilar una versión de Windows.
