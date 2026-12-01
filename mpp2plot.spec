# PyInstaller:  pyinstaller --noconfirm --clean mpp2plot.spec   ->   dist/mpp2plot/mpp2plot.exe (ventana, sin consola)
import os
import sys
from PyInstaller.utils.hooks import collect_all

datas, binaries, hidden = [("static", "static")], [], ["extractor", "gantt_plot", "core", "selftest"]
pkgs = ["mpxj", "jpype", "pypdfium2", "pypdfium2_raw", "webview"]          # JAR de MPXJ, JPype, PDFium y recursos de pywebview
if sys.platform == "win32":
    pkgs += ["pythonnet", "clr_loader"]                                     # puente .NET hacia WebView2
for pkg in pkgs:
    try:
        d, b, h = collect_all(pkg)
    except Exception as e:                                                  # noqa: BLE001
        print(f"[spec] aviso: no se pudo recolectar {pkg}: {e}")
        continue
    datas += d; binaries += b; hidden += h
if sys.platform == "win32":
    hidden += ["clr", "webview.platforms.edgechromium"]

# Sin servidor: nada de FastAPI/Uvicorn en el paquete (app.py es solo para desarrollo).
excludes = ["tkinter", "pytest", "unittest", "fastapi", "uvicorn", "starlette", "anyio", "multipart", "python_multipart", "h11"]

a = Analysis(["desktop.py"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hidden, excludes=excludes)
pyz = PYZ(a.pure)
icon = "assets/mpp2plot.ico" if os.path.exists("assets/mpp2plot.ico") else None
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="mpp2plot", console=False, icon=icon)
coll = COLLECT(exe, a.binaries, a.datas, name="mpp2plot")
