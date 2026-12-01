@echo off
rem mpp2plot - modo desarrollo en Windows: abre la ventana de escritorio. Requiere Python 3.10-3.13 y Java 11+ (JRE).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv 2>nul || py -3 -m venv .venv || goto :err
)
call ".venv\Scripts\activate.bat"
python -m pip install -q -r requirements.txt || goto :err
python desktop.py
goto :eof
:err
echo.
echo No se pudo iniciar. Verifique que Python 3.10 o superior este instalado (comando "py").
pause
