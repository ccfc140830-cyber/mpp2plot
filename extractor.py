"""Lee un cronograma (.mpp y otros formatos de MPXJ) y lo vuelca a JSON.

Se ejecuta como subproceso (python extractor.py ENTRADA SALIDA.json) para aislar la JVM
y la memoria del servidor web. Solo lee; nunca modifica el archivo de origen.
"""
import json
import re
import sys


def _dur(d):
    """org.mpxj.Duration -> (valor, unidad) o (None, None)."""
    if d is None:
        return None, None
    return float(d.getDuration()), str(d.getUnits().getName()) if hasattr(d.getUnits(), "getName") else _unit(str(d))


def _unit(s):
    m = re.match(r"^-?[\d.]+(\w+|%)$", s)
    return m.group(1) if m else "d"


def _iso(x):
    return str(x) if x is not None else None


def main(src, dst):
    import jpype
    import mpxj  # noqa: F401  (registra los JAR en el classpath de JPype)
    jpype.startJVM()
    from org.mpxj.reader import UniversalProjectReader
    from java.time import DayOfWeek

    project = UniversalProjectReader().read(src)
    if project is None:
        raise SystemExit("Formato no reconocido por MPXJ")

    pp = project.getProjectProperties()
    cal = project.getDefaultCalendar()
    workdays, hours = [], []
    order = [DayOfWeek.MONDAY, DayOfWeek.TUESDAY, DayOfWeek.WEDNESDAY, DayOfWeek.THURSDAY,
             DayOfWeek.FRIDAY, DayOfWeek.SATURDAY, DayOfWeek.SUNDAY]
    for d in order:
        w = bool(cal.isWorkingDay(d)) if cal is not None else d.getValue() <= 5
        workdays.append(w)
        if w and not hours and cal is not None:
            hours = [[str(r.getStart())[:5], str(r.getEnd())[:5]] for r in cal.getCalendarHours(d)]

    tasks = []
    for t in project.getTasks():
        name = str(t.getName()) if t.getName() is not None else ""
        tid = int(t.getID()) if t.getID() is not None else None
        if tid is None or (not name and not t.getSummary()):
            continue                                   # filas en blanco
        dv, du = _dur(t.getDuration())
        preds = []
        for r in (t.getPredecessors() or []):
            pt = r.getPredecessorTask()
            if pt is None or pt.getID() is None:
                continue
            lv, lu = _dur(r.getLag())
            preds.append({"id": int(pt.getID()), "type": str(r.getType()), "lag_v": lv or 0.0, "lag_u": lu or "d"})
        bs, bf = t.getBaselineStart(), t.getBaselineFinish()
        tasks.append({
            "id": tid, "uid": int(t.getUniqueID()), "wbs": str(t.getWBS()) if t.getWBS() is not None else "",
            "name": name, "lvl": int(t.getOutlineLevel() or 0),
            "start": _iso(t.getStart()), "finish": _iso(t.getFinish()),
            "dur_v": dv, "dur_u": du,
            "pct": float(t.getPercentageComplete() or 0),
            "summary": bool(t.getSummary()), "milestone": bool(t.getMilestone()),
            "critical": bool(t.getCritical()), "preds": preds,
            "res": str(t.getResourceNames()) if t.getResourceNames() else "",
            "bl_start": _iso(bs), "bl_finish": _iso(bf),
        })
    tasks = [t for t in tasks if t["start"] and t["finish"]]
    meta = {"title": str(pp.getProjectTitle()) if pp.getProjectTitle() is not None else "",
            "calendar": {"workdays": workdays, "hours": hours}}
    json.dump({"meta": meta, "tasks": tasks}, open(dst, "w", encoding="utf-8"), ensure_ascii=False)


def run(src, dst):
    """Como main(), pero deja el motivo del fallo en DST.err (en modo ventana no hay stderr)."""
    try:
        main(src, dst)
    except BaseException as e:                         # noqa: BLE001
        try:
            with open(dst + ".err", "w", encoding="utf-8") as f:
                f.write(str(e.code) if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}")
        except OSError:
            pass
        raise SystemExit(1)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
