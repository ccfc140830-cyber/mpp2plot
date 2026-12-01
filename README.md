# mpp2plot

Carga un cronograma de MS Project (`.mpp`) y obtiene una hoja lista para plotear: tabla de tareas más diagrama de Gantt con aspecto de Project. Incluye vista previa en vivo y un panel para configurar el plot. La salida es un **PDF vectorial** (por defecto ISO B1 apaisada, 1000 × 707 mm, escala 1:1).

Es una **aplicación de escritorio**: una ventana propia, sin navegador, sin servidor y sin abrir puertos de red. El archivo se lee y se procesa en el mismo equipo y no sale de él.

## Usar el programa (Windows)

1. Descomprima `mpp2plot-win64.zip` (o, si compiló usted, use la carpeta `dist\mpp2plot`; nunca la carpeta `build`) en una carpeta (por ejemplo `C:\mpp2plot`). No hay instalador ni hace falta instalar Java o Python.
2. Abra `mpp2plot.exe`.
3. Arrastre el `.mpp` a la ventana, o haga clic para elegirlo.
4. Ajuste las opciones; la vista previa se actualiza sola. **Guardar PDF…** abre el diálogo de Windows para elegir dónde guardarlo; **Abrir PDF** lo abre con el visor predeterminado (para ver más detalle del que da la vista previa). Imprima al 100 %, sin «ajustar a página».

Requisito del equipo: *Microsoft Edge WebView2 Runtime*, que normalmente ya viene con Windows 11 y con Windows 10 actualizado. Si falta, la ventana no abre y aparece un aviso con la indicación para instalarlo (normalmente ya está presente; no se ha verificado en todas las versiones de Windows 10).

Las opciones se recuerdan en `%APPDATA%\mpp2plot\settings.json`; el registro de errores está en `%APPDATA%\mpp2plot\mpp2plot.log`. **Restablecer** vuelve a los valores por defecto.

## Generar el .exe (se hace una vez)

`build_exe.bat` (en un Windows con Python 3.10 a 3.13 e internet) crea `dist\mpp2plot\mpp2plot.exe` con PyInstaller, descarga un Java (Temurin 17, JRE) y lo deja en `dist\mpp2plot\jre`, ejecuta una autoprueba del programa empaquetado y produce `mpp2plot-win64.zip` para compartir.

- Sin Python en su equipo: `.github/workflows/build-exe.yml` hace la misma compilación en GitHub Actions (*Run workflow*) y deja el zip como artefacto.
- Si la descarga del Java falla, el script lo indica: descargue un JRE 17 (zip, Windows x64) de adoptium.net y copie su contenido en `dist\mpp2plot\jre`, o defina `JRE_URL` con otra dirección.
- La autoprueba (`mpp2plot.exe --selftest`, informe en `%TEMP%\mpp2plot_selftest.txt`) comprueba Java, la lectura con MPXJ, el PDF, la vista previa y que los componentes de ventana (pywebview, pythonnet) cargan. No abre la ventana: abra el `.exe` una vez para confirmarlo.
- Windows SmartScreen o algunos antivirus pueden avisar porque el ejecutable no está firmado; es habitual con PyInstaller.
- Para probar el empaquetado en Linux: `build_linux_test.sh` y luego `dist/mpp2plot/mpp2plot --selftest`.

## Ejecutar desde el código

Requiere Python 3.10 a 3.13 y Java 11+ (JRE).

- **Windows:** `run.bat` crea un entorno virtual, instala `requirements.txt` y abre la ventana.
- **Cualquier sistema:** `python desktop.py` abre la ventana (necesita `requirements.txt`; en Linux, además un motor de ventana de pywebview como GTK o Qt).
- **Servidor web opcional** (desarrollo, pruebas o uso en red; **sí abre un puerto**): `pip install -r requirements-web.txt` y `python app.py`, o `./run.sh`; también `Dockerfile`. Variables: `HOST` (`127.0.0.1`), `PORT` (`8000`), `MAX_UPLOAD_MB` (`60`), `SESSION_TTL_H` (`4`). No tiene autenticación: si lo publica, póngalo detrás de un proxy con control de acceso.

## Opciones del panel

| Sección | Opciones |
|---|---|
| Hoja | B0, B1, B2, A0 a A4 o medida personalizada; apaisada o vertical; margen; marco; todo en una hoja (ajusta la altura de fila) o varias hojas con altura de fila fija |
| Encabezado y pie | título y subtítulo, inicio/fin/duración, calendario, leyenda, pie con fuente y fecha, nota al pie |
| Tabla | Id, EDT, duración, comienzo, fin, predecesoras, % completado, recursos; formato de fecha; mostrar hasta el nivel de esquema N; tarea resumen del proyecto; tamaño de texto |
| Escala de tiempo | meses y semanas, semanas y días, años y meses; rango automático o personalizado; cuadrícula; sombreado de días no laborables; línea de fecha |
| Barras y vínculos | vínculos FC, CC, FF y CF (rojos en ruta crítica); resaltar críticas; avance; línea base; rótulo junto a la barra |
| Colores | tarea, crítica, resumen e hitos, vínculos; presets «Project clásico», «Escala de grises» y «Alto contraste» |

## Cómo funciona

- `desktop.py` abre la ventana con pywebview (WebView2 en Windows). La interfaz (`static/index.html`) se entrega como texto y habla con Python por el puente `js_api`: no hay peticiones de red.
- `core.py` es el núcleo sin interfaz: lee el cronograma, genera el PDF y dibuja la vista previa como imagen PNG con PDFium (`pypdfium2`).
- `extractor.py` lee el archivo con MPXJ en un subproceso (aísla la JVM) y lo vuelca a JSON; no modifica el original. El empaquetado lo invoca con el propio `.exe` (`--extract`).
- `gantt_plot.py` dibuja el PDF con ReportLab; no depende de Java.
- `app.py` es el mismo núcleo servido por FastAPI, solo para desarrollo o uso en red; el paquete `.exe` no lo incluye.
- Pruebas: `python -m unittest discover -s tests` (motor de plot, núcleo y API de escritorio, con datos sintéticos; no requieren Java ni ventana).

## Criterios de dibujo

- Fechas, duraciones, predecesoras y marca de ruta crítica se toman tal como están guardadas en el archivo; no se recalcula el cronograma.
- Las tareas resumen abarcan de la fecha más temprana a la más tardía de sus subtareas (como Project al recalcular). La duración que se muestra es la guardada.
- Las barras se ubican con el horario laboral del calendario del proyecto (por ejemplo 09:00–19:00).
- Los caracteres que Helvetica no puede dibujar (emojis, alfabetos no latinos) se reemplazan por `?`.

## Límites conocidos

- Solo se ha probado con `.mpp`. También se aceptan `.mpt`, `.xml`, `.mpx` y `.xer` porque MPXJ los lee, sin pruebas.
- Un cronograma muy largo en «todo en una hoja» deja el texto diminuto; la app avisa cuando la fila baja de 3,4 mm. Use «Varias hojas» o limite el nivel de esquema.
- La paginación es solo vertical (por filas); el eje de tiempo siempre cabe en el ancho de la hoja.
- La vista previa es una imagen (no vectorial): el zoom llega hasta unos 160 a 200 % de tamaño real; para más detalle use **Abrir PDF**.

## Licencias de las dependencias

MPXJ (LGPL 2.1 o posterior) se usa como librería externa y no se copia ni modifica. ReportLab (BSD), pywebview (BSD-3), pypdfium2 (BSD-3 o Apache 2.0; PDFium: BSD-3), Pillow (HPND), JPype (Apache 2.0), pythonnet (MIT), Temurin/OpenJDK (GPL 2 con excepción Classpath). Solo en el servidor web opcional: FastAPI (MIT), Uvicorn (BSD), python-multipart (Apache 2.0).
