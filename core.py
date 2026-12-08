"""Núcleo sin interfaz ni red: lee cronogramas, genera el PDF y las vistas previas.

Lo usan desktop.py (ventana de escritorio) y app.py (servidor web opcional).
"""
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import gantt_plot

FROZEN = bool(getattr(sys, "frozen", False))
BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))      # código y recursos
APPDIR = Path(sys.executable).resolve().parent if FROZEN else BASE         # carpeta del .exe (y de «jre»)
MAX_UPLOAD = int(os.environ.get("MAX_UPLOAD_MB", "60")) * 1024 * 1024
ALLOWED = {".mpp", ".mpt", ".xml", ".mpx", ".xer"}                          # solo .mpp está probado
PARSE_TIMEOUT = 180
MAX_PREVIEW_PX = 45e6


class CoreError(Exception):
    def __init__(self, msg, status=422):
        super().__init__(msg)
        self.status = status


# ---------------------------------------------------------------- Java y lectura
def find_java():
    """Entorno para el subproceso de lectura con una JVM disponible, o None."""
    env = dict(os.environ)
    exe = "java.exe" if os.name == "nt" else "java"
    for jre in (APPDIR / "jre", APPDIR / "_internal" / "jre"):                  # Java incluido con el programa
        if (jre / "bin" / exe).exists():
            env["JAVA_HOME"] = str(jre)
            return env
    if shutil.which("java") or (env.get("JAVA_HOME") and Path(env["JAVA_HOME"], "bin").exists()):
        return env
    local = Path.home() / ".mpp2plot" / "jre"
    cands = sorted(local.glob("*/bin/java*")) if local.exists() else []
    if not cands:
        try:                                            # opcional: descarga un JRE (no probado)
            import jdk
            local.mkdir(parents=True, exist_ok=True)
            jdk.install("17", jre=True, path=str(local))
            cands = sorted(local.glob("*/bin/java*"))
        except Exception as e:                          # noqa: BLE001
            print(f"[mpp2plot] No se encontró Java y la instalación automática falló: {e}", file=sys.stderr)
            return None
    if not cands:
        return None
    env["JAVA_HOME"] = str(cands[0].parent.parent)
    return env


_java_env = None


def parse_file(path: Path):
    """Lee el cronograma en un subproceso (aísla la JVM) y devuelve {"meta", "tasks"}."""
    global _java_env
    if _java_env is None:
        _java_env = find_java()
    if _java_env is None:
        raise CoreError("No se encontró el Java incluido (carpeta «jre» junto al programa); vuelva a descomprimir el paquete completo."
                        if FROZEN else "No se encontró Java (JRE 11 o superior). Instálalo o usa la imagen Docker.", 500)
    out = path.with_suffix(".json")
    err = Path(str(out) + ".err")
    cmd = ([sys.executable, "--extract", str(path), str(out)] if FROZEN
           else [sys.executable, str(BASE / "extractor.py"), str(path), str(out)])
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=PARSE_TIMEOUT,
                           env={**_java_env, "PYTHONUTF8": "1"}, cwd=str(path.parent), **kw)
    except subprocess.TimeoutExpired:
        raise CoreError("Tiempo de espera agotado al leer el archivo.")
    if r.returncode != 0 or not out.exists():
        msg = err.read_text(encoding="utf-8", errors="replace") if err.exists() else (r.stderr or "")
        tail = "\n".join(l for l in msg.splitlines() if l.strip() and not l.startswith("Picked up") and "Log4j" not in l)[-400:]
        raise CoreError(f"No se pudo leer el cronograma. {tail}".strip())
    return json.loads(out.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- sesión de trabajo
class Core:
    """Un cronograma cargado, su configuración vigente, el PDF generado y las vistas previas."""

    def __init__(self):
        self.data = None
        self.name = ""
        self.pdf = None
        self.info = None
        self._doc = None
        self._lock = threading.RLock()

    # -- carga
    def load(self, path, display_name=None):
        src = Path(path)
        name = display_name or src.name
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED:
            raise CoreError(f"Formato no admitido ({ext or 'sin extensión'}). Usa .mpp (o .xml, .xer, .mpx).", 415)
        if not src.is_file():
            raise CoreError("No se encontró el archivo.", 404)
        if src.stat().st_size > MAX_UPLOAD:
            raise CoreError(f"El archivo supera {MAX_UPLOAD // 1048576} MB.", 413)
        tmp = Path(tempfile.mkdtemp(prefix="mpp2plot_"))
        try:
            dst = tmp / f"input{ext}"
            shutil.copyfile(src, dst)                    # nunca se trabaja sobre el original
            data = parse_file(dst)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return self.set_data(data, name)

    def set_data(self, data, name):
        tasks = data["tasks"]
        if not tasks:
            raise CoreError("El archivo no contiene tareas con fechas.")
        with self._lock:
            self.data, self.name, self.pdf, self.info = data, name, None, None
            self._close_doc()
        return {"filename": name, "n_tasks": len(tasks), "max_level": max(t["lvl"] for t in tasks),
                "has_baseline": any(t["bl_start"] for t in tasks), "has_resources": any(t["res"] for t in tasks),
                "has_progress": any(t["pct"] > 0 for t in tasks),
                "has_root": any(t["id"] == 0 and t["lvl"] == 0 and t["summary"] for t in tasks),
                "start": min(t["start"] for t in tasks)[:10], "finish": max(t["finish"] for t in tasks)[:10]}

    # -- PDF
    def render(self, cfg):
        if self.data is None:
            raise CoreError("Cargue primero un cronograma.", 409)
        try:
            pdf, info = gantt_plot.render(self.data, cfg or {}, self.name)
        except ValueError as e:
            raise CoreError(str(e))
        with self._lock:
            self.pdf, self.info = pdf, info
            self.page_name = (cfg or {}).get("page", "B1")
            self._close_doc()
        return info

    def pdf_bytes(self):
        if self.pdf is None:
            raise CoreError("Todavía no hay un PDF generado.", 409)
        return self.pdf

    def pdf_name(self):
        return f"{Path(self.name).stem}_{getattr(self, 'page_name', 'B1')}.pdf"

    # -- vista previa
    def _close_doc(self):
        if self._doc is not None:
            try:
                self._doc.close()
            except Exception:                            # noqa: BLE001
                pass
            self._doc = None

    def preview_png(self, page, width_px):
        """PNG de una hoja del PDF vigente con el ancho pedido (acotado a ~45 megapíxeles)."""
        import pypdfium2 as pdfium
        with self._lock:
            if self.pdf is None:
                raise CoreError("Todavía no hay un PDF generado.", 409)
            if self._doc is None:
                self._doc = pdfium.PdfDocument(self.pdf)
            n = len(self._doc)
            pg = self._doc[min(max(int(page), 1), n) - 1]
            w_pt, h_pt = pg.get_size()
            scale = max(float(width_px), 200.0) / w_pt
            scale = min(scale, math.sqrt(MAX_PREVIEW_PX / (w_pt * h_pt)))
            img = pg.render(scale=scale).to_pil().convert("RGB")
            pg.close()
        buf = io.BytesIO()
        img.save(buf, "PNG", compress_level=1)
        return buf.getvalue()
