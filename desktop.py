"""mpp2plot — aplicación de escritorio: ventana nativa, sin servidor ni puertos.

Usa pywebview; en Windows dibuja con el WebView2 del sistema. La interfaz (static/index.html) se entrega como
texto y habla con Python mediante js_api, de modo que no se abre ningún puerto de red.

Opciones internas de línea de comandos:
  --extract ENTRADA SALIDA.json   lectura del cronograma en un subproceso (la usa la propia app)
  --selftest [ENTRADA.mpp SALIDA.pdf]   autoprueba de punta a punta sin ventana (informe en %TEMP%\\mpp2plot_selftest.txt)
  --serve                         servidor web opcional, solo para desarrollo
"""
import base64
import functools
import json
import logging
import logging.handlers
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import core
import gantt_plot

APP = "mpp2plot"
log = logging.getLogger(APP)


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    d = Path(base) / APP
    d.mkdir(parents=True, exist_ok=True)
    return d


def setup_logging():
    log.setLevel(logging.INFO)
    try:
        h = logging.handlers.RotatingFileHandler(data_dir() / "mpp2plot.log", maxBytes=500_000, backupCount=2, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
    except OSError:
        pass
    if sys.stderr is not None:
        log.addHandler(logging.StreamHandler(sys.stderr))


def build_html() -> str:
    html = (core.BASE / "static" / "index.html").read_text(encoding="utf-8")
    return html.replace("<!--MODE-->", "<script>window.__DESKTOP__ = true;</script>")


def _guard(fn):
    """Los métodos expuestos a la interfaz devuelven siempre {"ok": ...}; nunca lanzan."""
    @functools.wraps(fn)
    def wrapper(self, *a, **kw):
        try:
            return fn(self, *a, **kw)
        except core.CoreError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:                           # noqa: BLE001
            log.exception("Error en %s", fn.__name__)
            return {"ok": False, "error": f"Error inesperado: {e}"}
    return wrapper


def _first(res):
    if isinstance(res, (list, tuple)):
        res = res[0] if res else None
    return str(res) if res else None


def _open_with_system(path: Path):
    if sys.platform == "win32":
        os.startfile(str(path))                          # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class Api:
    """Métodos públicos = funciones que la interfaz puede llamar (window.pywebview.api.*)."""

    def __init__(self):
        self._core = core.Core()
        self._last_dir = None

    # --- ajustes
    @_guard
    def defaults(self):
        return {"ok": True, "defaults": gantt_plot.DEFAULTS}

    @_guard
    def get_settings(self):
        p = data_dir() / "settings.json"
        try:
            return {"ok": True, "settings": json.loads(p.read_text(encoding="utf-8"))}
        except (OSError, ValueError):
            return {"ok": True, "settings": None}

    @_guard
    def set_settings(self, cfg):
        (data_dir() / "settings.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        return {"ok": True}

    # --- diálogos (sustituibles en las pruebas)
    def _ask_open(self):
        import webview
        fd = getattr(webview, "FileDialog", None)
        kw = {"directory": self._last_dir} if self._last_dir else {}
        res = webview.windows[0].create_file_dialog(
            fd.OPEN if fd else webview.OPEN_DIALOG, allow_multiple=False,
            file_types=("Cronogramas de proyecto (*.mpp;*.mpt;*.xml;*.mpx;*.xer)", "Todos los archivos (*.*)"), **kw)
        return _first(res)

    def _ask_save(self, name):
        import webview
        fd = getattr(webview, "FileDialog", None)
        kw = {"directory": self._last_dir} if self._last_dir else {}
        res = webview.windows[0].create_file_dialog(
            fd.SAVE if fd else webview.SAVE_DIALOG, save_filename=name,
            file_types=("Documento PDF (*.pdf)",), **kw)
        return _first(res)

    # --- cronograma
    @_guard
    def choose_file(self):
        """Solo abre el diálogo y devuelve la ruta; la interfaz muestra «leyendo…» y llama a open_path."""
        return {"ok": True, "path": self._ask_open()}

    @_guard
    def open_path(self, path):
        meta = self._core.load(path)
        self._last_dir = str(Path(path).parent)
        log.info("Cargado %s (%s tareas)", meta["filename"], meta["n_tasks"])
        return {"ok": True, "meta": meta}

    @_guard
    def render(self, cfg):
        return {"ok": True, "info": self._core.render(cfg)}

    @_guard
    def preview(self, page, width_px):
        png = self._core.preview_png(page, width_px)
        return {"ok": True, "src": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}

    # --- salida
    @_guard
    def save_pdf(self):
        data = self._core.pdf_bytes()
        path = self._ask_save(self._core.pdf_name())
        if not path:
            return {"ok": True, "cancelled": True}
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        Path(path).write_bytes(data)
        self._last_dir = str(Path(path).parent)
        return {"ok": True, "path": path}

    @_guard
    def open_pdf(self):
        data = self._core.pdf_bytes()
        d = Path(tempfile.gettempdir()) / APP
        d.mkdir(exist_ok=True)
        p = d / self._core.pdf_name()
        p.write_bytes(data)
        _open_with_system(p)
        return {"ok": True, "path": str(p)}

    @_guard
    def reveal(self, path):
        p = Path(path)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(p)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p.parent)])
        return {"ok": True}


def _message_box(title, text):
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
            return
        except Exception:                                # noqa: BLE001
            pass
    print(f"{title}: {text}", file=sys.stderr)


def _wire_drop(window):
    """Arrastrar y soltar un archivo sobre la ventana (necesita pywebview >= 5)."""
    try:
        from webview.dom import DOMEventHandler

        def on_drop(e):
            files = (e.get("dataTransfer") or {}).get("files") or []
            path = files[0].get("pywebviewFullPath") if files else None
            if path:
                window.evaluate_js("window.App && window.App.openPath(%s)" % json.dumps(path))
        window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
    except Exception:                                    # noqa: BLE001
        log.exception("No se pudo activar arrastrar y soltar (se puede usar el botón de abrir)")


def run_gui():
    import webview
    api = Api()
    window = webview.create_window("mpp2plot · cronograma a plot", html=build_html(), js_api=api,
                                   width=1440, height=900, min_size=(1000, 640), background_color="#eef1f5")
    wired = []

    def on_loaded():
        if not wired:
            wired.append(1)
            _wire_drop(window)
    window.events.loaded += on_loaded
    try:
        webview.start(gui="edgechromium" if sys.platform == "win32" else None, debug=bool(os.environ.get("MPP2PLOT_DEBUG")))
    except Exception as e:                               # noqa: BLE001
        log.exception("No se pudo abrir la ventana")
        _message_box("mpp2plot", "No se pudo abrir la ventana.\n\nEn Windows se necesita «Microsoft Edge WebView2 Runtime» "
                     "(viene con Windows 11 y con Windows 10 actualizado; si falta, instálelo desde microsoft.com/edge/webview2).\n\n"
                     f"Detalle: {e}\nRegistro: {data_dir() / 'mpp2plot.log'}")
        sys.exit(1)


def main():
    a = sys.argv[1:]
    if a[:1] == ["--extract"] and len(a) >= 3:
        import extractor
        extractor.run(a[1], a[2])
        return
    setup_logging()
    if a[:1] == ["--selftest"]:
        import selftest
        sys.exit(selftest.run(a[1:]))
    if a[:1] == ["--serve"]:                              # solo desarrollo: el paquete .exe no incluye el servidor web
        import importlib
        importlib.import_module("app").main()
        return
    run_gui()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
