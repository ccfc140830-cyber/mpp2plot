"""Autoprueba de punta a punta, sin ventana ni archivos del usuario.

  mpp2plot.exe --selftest                  cronograma interno -> Java + MPXJ -> PDF -> PNG (y, en Windows, carga de la ventana)
  mpp2plot.exe --selftest ENTRADA.mpp SALIDA.pdf   lo mismo con un archivo propio

Deja el informe en %TEMP%\\mpp2plot_selftest.txt y devuelve 0 si todo pasó (el .exe de ventana no tiene consola).
"""
import importlib.util
import json
import platform
import sys
import tempfile
import traceback
from pathlib import Path

import core

SAMPLE_XML = r"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Project xmlns="http://schemas.microsoft.com/project">
<SaveVersion>14</SaveVersion><Name>Autoprueba</Name><Title>Autoprueba</Title>
<StartDate>2027-01-04T09:00:00</StartDate><FinishDate>2027-01-15T19:00:00</FinishDate>
<CalendarUID>1</CalendarUID><MinutesPerDay>480</MinutesPerDay><MinutesPerWeek>2400</MinutesPerWeek><DaysPerMonth>20</DaysPerMonth>
<DefaultStartTime>09:00:00</DefaultStartTime><DefaultFinishTime>19:00:00</DefaultFinishTime>
<Calendars><Calendar><UID>1</UID><Name>Estandar</Name><IsBaseCalendar>1</IsBaseCalendar><WeekDays>
<WeekDay><DayType>1</DayType><DayWorking>0</DayWorking></WeekDay>
<WeekDay><DayType>2</DayType><DayWorking>1</DayWorking><WorkingTimes><WorkingTime><FromTime>09:00:00</FromTime><ToTime>13:00:00</ToTime></WorkingTime><WorkingTime><FromTime>15:00:00</FromTime><ToTime>19:00:00</ToTime></WorkingTime></WorkingTimes></WeekDay>
<WeekDay><DayType>3</DayType><DayWorking>1</DayWorking><WorkingTimes><WorkingTime><FromTime>09:00:00</FromTime><ToTime>13:00:00</ToTime></WorkingTime><WorkingTime><FromTime>15:00:00</FromTime><ToTime>19:00:00</ToTime></WorkingTime></WorkingTimes></WeekDay>
<WeekDay><DayType>4</DayType><DayWorking>1</DayWorking><WorkingTimes><WorkingTime><FromTime>09:00:00</FromTime><ToTime>13:00:00</ToTime></WorkingTime><WorkingTime><FromTime>15:00:00</FromTime><ToTime>19:00:00</ToTime></WorkingTime></WorkingTimes></WeekDay>
<WeekDay><DayType>5</DayType><DayWorking>1</DayWorking><WorkingTimes><WorkingTime><FromTime>09:00:00</FromTime><ToTime>13:00:00</ToTime></WorkingTime><WorkingTime><FromTime>15:00:00</FromTime><ToTime>19:00:00</ToTime></WorkingTime></WorkingTimes></WeekDay>
<WeekDay><DayType>6</DayType><DayWorking>1</DayWorking><WorkingTimes><WorkingTime><FromTime>09:00:00</FromTime><ToTime>13:00:00</ToTime></WorkingTime><WorkingTime><FromTime>15:00:00</FromTime><ToTime>19:00:00</ToTime></WorkingTime></WorkingTimes></WeekDay>
<WeekDay><DayType>7</DayType><DayWorking>0</DayWorking></WeekDay>
</WeekDays></Calendar></Calendars>
<Tasks>
<Task><UID>0</UID><ID>0</ID><Name>Autoprueba</Name><OutlineLevel>0</OutlineLevel><Summary>1</Summary><Start>2027-01-04T09:00:00</Start><Finish>2027-01-15T19:00:00</Finish><Duration>PT80H0M0S</Duration></Task>
<Task><UID>1</UID><ID>1</ID><Name>Excavacion</Name><OutlineLevel>1</OutlineLevel><Start>2027-01-04T09:00:00</Start><Finish>2027-01-08T19:00:00</Finish><Duration>PT40H0M0S</Duration></Task>
<Task><UID>2</UID><ID>2</ID><Name>Vaciado</Name><OutlineLevel>1</OutlineLevel><Start>2027-01-11T09:00:00</Start><Finish>2027-01-15T19:00:00</Finish><Duration>PT40H0M0S</Duration><PredecessorLink><PredecessorUID>1</PredecessorUID><Type>1</Type></PredecessorLink></Task>
</Tasks></Project>
"""


def run(argv):
    report = Path(tempfile.gettempdir()) / "mpp2plot_selftest.txt"
    lines, failed = [], []

    def step(name, fn):
        try:
            res = fn()
            lines.append(f"OK    {name}" + (f": {res}" if res else ""))
        except BaseException as e:                       # noqa: BLE001
            failed.append(name)
            lines.append(f"FALLA {name}: {type(e).__name__}: {e}")
            lines.append(traceback.format_exc(limit=3))

    c = core.Core()
    work = Path(tempfile.mkdtemp(prefix="mpp2plot_st_"))
    if len(argv) >= 2:
        src, out_pdf = Path(argv[0]), Path(argv[1])
    else:
        src, out_pdf = work / "autoprueba.xml", work / "autoprueba.pdf"
        src.write_text(SAMPLE_XML, encoding="utf-8")

    lines.append(f"Python {platform.python_version()} · {platform.platform()} · congelado={core.FROZEN}")

    def s_java():
        env = core.find_java()
        assert env is not None, "no se encontró Java"
        return env.get("JAVA_HOME", "java del PATH")

    def s_load():
        meta = c.load(src)
        if len(argv) < 2:
            assert meta["n_tasks"] == 3, meta
        return f"{meta['n_tasks']} tareas"

    def s_render():
        info = c.render({})
        out_pdf.write_bytes(c.pdf_bytes())
        assert c.pdf_bytes()[:5] == b"%PDF-"
        return f"{info['pages']} hoja(s), {info['page_mm']} mm, {len(c.pdf_bytes())} bytes"

    def s_png():
        png = c.preview_png(1, 1200)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        if len(argv) >= 2:
            Path(str(out_pdf) + ".png").write_bytes(png)
        return f"{len(png)} bytes"

    def s_noserver():
        if core.FROZEN:
            hay = [m for m in ("uvicorn", "fastapi", "starlette") if importlib.util.find_spec(m) is not None]
            assert not hay, f"el paquete incluye servidor web: {hay}"
        return "sin servidor web"

    def s_gui():
        import webview  # noqa: F401
        if sys.platform == "win32":
            import clr  # noqa: F401  (pythonnet)
            import webview.platforms.edgechromium  # noqa: F401
        return "pywebview importa" + (" (WebView2/pythonnet)" if sys.platform == "win32" else "")

    step("Java", s_java)
    step("lectura del cronograma (MPXJ)", s_load)
    step("PDF", s_render)
    step("vista previa PNG", s_png)
    step("sin servidor web", s_noserver)
    step("componentes de ventana", s_gui)

    lines.append("RESULTADO: " + ("TODO OK" if not failed else "FALLÓ -> " + ", ".join(failed)))
    text = "\n".join(lines)
    try:
        report.write_text(text, encoding="utf-8")
    except OSError:
        pass
    if sys.stdout is not None:
        print(text)
    return 1 if failed else 0
