@echo off
rem Genera dist\mpp2plot\mpp2plot.exe: aplicacion de ESCRITORIO (ventana nativa, sin navegador ni puertos) con Java incluido.
rem Se ejecuta UNA vez, en un Windows con Python 3.10-3.13 e internet. Quien use el programa resultante no instala nada
rem (solo necesita WebView2, que ya viene con Windows 11 y con Windows 10 actualizado).
setlocal
cd /d "%~dp0"

echo [1/5] Preparando entorno de compilacion...
if not exist ".venv-build\Scripts\python.exe" (
  py -3.12 -m venv .venv-build 2>nul || py -3 -m venv .venv-build || goto :err
)
call ".venv-build\Scripts\activate.bat"
python -m pip install -q -r requirements.txt pyinstaller || goto :err

echo [2/5] Empaquetando con PyInstaller...
if exist build rmdir /s /q build
pyinstaller --noconfirm --clean --workpath "%TEMP%\mpp2plot_pyi" mpp2plot.spec || goto :err

echo [3/5] Descargando Java (Temurin 17, JRE)...
if not defined JRE_URL set "JRE_URL=https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jre/hotspot/normal/eclipse"
if exist jre.zip del jre.zip
if exist jre_tmp rmdir /s /q jre_tmp
powershell -NoProfile -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest $env:JRE_URL -OutFile jre.zip" || goto :errjre
powershell -NoProfile -Command "Expand-Archive -Force jre.zip jre_tmp" || goto :err
for /d %%D in (jre_tmp\*) do move "%%D" "dist\mpp2plot\jre" >nul
del jre.zip
rmdir /s /q jre_tmp
if not exist "dist\mpp2plot\jre\bin\java.exe" goto :errjre

echo [4/5] Autoprueba del programa empaquetado (Java, MPXJ, PDF, vista previa, componentes de ventana)...
if exist "%TEMP%\mpp2plot_selftest.txt" del "%TEMP%\mpp2plot_selftest.txt"
powershell -NoProfile -Command "$p = Start-Process -FilePath 'dist\mpp2plot\mpp2plot.exe' -ArgumentList '--selftest' -Wait -PassThru; exit $p.ExitCode"
set "ST=%ERRORLEVEL%"
if exist "%TEMP%\mpp2plot_selftest.txt" type "%TEMP%\mpp2plot_selftest.txt"
if not "%ST%"=="0" goto :errtest

echo [5/5] Comprimiendo...
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\mpp2plot' -DestinationPath 'mpp2plot-win64.zip'" || goto :err

echo.
rmdir /s /q "%TEMP%\mpp2plot_pyi" 2>nul
echo Listo. Aplicacion: %CD%\dist\mpp2plot\mpp2plot.exe
echo (Abra siempre la de la carpeta dist; la carpeta build solo contiene archivos intermedios y no funciona.)
echo Para compartirla: mpp2plot-win64.zip (descomprimir y abrir mpp2plot.exe).
echo La autoprueba no abre la ventana: abra mpp2plot.exe una vez para confirmar que se ve la interfaz.
if not defined CI pause
exit /b 0

:errtest
echo.
echo La autoprueba del programa empaquetado fallo (codigo %ST%). Revise el informe de arriba.
echo Si faltan componentes de ventana, instale "Microsoft Edge WebView2 Runtime" (microsoft.com/edge/webview2) y repita.
if not defined CI pause
exit /b 1

:errjre
echo.
echo No se pudo obtener el Java. Descargue un JRE 17 (zip, Windows x64) de https://adoptium.net, descomprimalo
echo y copie su contenido en dist\mpp2plot\jre (debe existir dist\mpp2plot\jre\bin\java.exe).
echo O defina JRE_URL con otra direccion de descarga y vuelva a ejecutar este archivo.
if not defined CI pause
exit /b 1

:err
echo.
echo La compilacion fallo. Revise los mensajes anteriores (Python 3.10 a 3.13 con el comando "py" e internet).
if not defined CI pause
exit /b 1
