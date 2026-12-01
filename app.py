"""Servidor web OPCIONAL de mpp2plot (desarrollo, pruebas o uso en red). La aplicación de escritorio es desktop.py.

Ejecutar:  python app.py          (http://127.0.0.1:8000)
Variables: HOST, PORT, MAX_UPLOAD_MB, SESSION_TTL_H
"""
import json
import mimetypes
import os
import shutil
import socket
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

import gantt_plot
from core import BASE, MAX_UPLOAD, Core, CoreError

TTL = float(os.environ.get("SESSION_TTL_H", "4")) * 3600
MAX_SESSIONS = 30

mimetypes.add_type("text/javascript", ".mjs")
app = FastAPI(title="mpp2plot", docs_url=None, redoc_url=None)
_sessions = {}
_lock = threading.Lock()


def _gc():
    now = time.time()
    with _lock:
        for k in [k for k, v in _sessions.items() if now - v["ts"] > TTL]:
            _sessions.pop(k, None)
        while len(_sessions) > MAX_SESSIONS:
            _sessions.pop(min(_sessions, key=lambda k: _sessions[k]["ts"]), None)


def _core(sid) -> Core:
    _gc()
    s = _sessions.get(sid)
    if not s:
        raise HTTPException(404, "La sesión expiró; vuelva a cargar el archivo.")
    s["ts"] = time.time()
    return s["core"]


@app.exception_handler(CoreError)
async def _core_err(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


@app.exception_handler(HTTPException)
async def _http_exc(_, exc):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


@app.get("/api/defaults")
def defaults():
    return {"defaults": gantt_plot.DEFAULTS, "pages": gantt_plot.PAGES}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    name = os.path.basename(file.filename or "cronograma.mpp")
    tmp = Path(tempfile.mkdtemp(prefix="mpp2plot_up_"))
    try:
        dst = tmp / "upload"
        size = 0
        with open(dst, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, f"El archivo supera {MAX_UPLOAD // 1048576} MB.")
                f.write(chunk)
        core = Core()
        meta = await run_in_threadpool(core.load, dst, name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)           # el archivo subido no se conserva
    sid = uuid.uuid4().hex
    with _lock:
        _sessions[sid] = {"core": core, "ts": time.time()}
    _gc()
    return {"session": sid, **meta}


@app.post("/api/render/{sid}")
async def render(sid: str, cfg: dict | None = None):
    core = _core(sid)
    info = await run_in_threadpool(core.render, cfg or {})
    return {"info": info}


@app.get("/api/preview/{sid}")
async def preview(sid: str, page: int = 1, w: int = 1500):
    core = _core(sid)
    png = await run_in_threadpool(core.preview_png, page, min(max(w, 200), 12000))
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/pdf/{sid}")
async def pdf(sid: str):
    core = _core(sid)
    data = core.pdf_bytes()
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(core.pdf_name())}", "Cache-Control": "no-store"})


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html", headers={"Cache-Control": "no-store"})


app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


def free_port(host, start):
    for p in range(start, start + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sk:
            if sk.connect_ex((host if host != "0.0.0.0" else "127.0.0.1", p)) != 0:
                return p
    return start


def main():
    import uvicorn
    host = os.environ.get("HOST", "127.0.0.1")
    port = free_port(host, int(os.environ.get("PORT", "8000")))
    print(f"\n  mpp2plot (web) en http://127.0.0.1:{port}\n", flush=True)
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
