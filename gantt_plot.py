"""Motor de trazado: cronograma (JSON de extractor.py) -> PDF vectorial con aspecto de MS Project.

Unidades: milímetros, origen arriba-izquierda (se convierte a puntos de ReportLab al dibujar).
No depende de Java ni de MPXJ: recibe datos ya extraídos, de modo que se puede probar de forma aislada.
"""
import copy
import datetime as dt
import io
import math
import re

from reportlab.lib.colors import Color, HexColor, black
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

PAGES = {"B0": (1000, 1414), "B1": (707, 1000), "B2": (500, 707),
         "A0": (841, 1189), "A1": (594, 841), "A2": (420, 594), "A3": (297, 420), "A4": (210, 297)}

DEFAULTS = {
    "page": "B1", "page_w": 707.0, "page_h": 1000.0, "orientation": "landscape", "margin": None, "frame": True,
    "layout": "fit", "row_h_max": 7.0, "row_h": 6.6, "font_scale": 1.0,
    "title": "", "subtitle": "", "footer_note": "",
    "show_title_block": True, "show_info": True, "show_calendar": True,
    "show_legend": True, "show_footer": True, "show_print_date": True,
    "cols": {"id": True, "duration": True, "start": True, "finish": True, "pred": True,
             "pct": False, "res": False, "wbs": False},
    "date_fmt": "project", "max_level": 0, "show_project_summary": True,
    "range_mode": "auto", "range_start": "", "range_end": "",
    "timescale": "weeks", "show_week_grid": True, "shade_nonworking": False, "show_row_lines": True,
    "show_links": True, "highlight_critical": True, "show_progress": True, "show_baseline": False,
    "bar_label": "none", "today_line": False, "today_date": "",
    "colors": {"task": "#5C9BD6", "critical": "#E61F1F", "summary": "#000000",
               "link": "#000000", "link_critical": "#D90000"},
}
ENUMS = {"page": list(PAGES) + ["custom"], "orientation": ["landscape", "portrait"], "layout": ["fit", "paginate"],
         "date_fmt": ["project", "dmy4", "dmy_mon"], "timescale": ["weeks", "days", "months"],
         "range_mode": ["auto", "custom"], "bar_label": ["none", "resources", "name"]}

DOW = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
DOW_FULL = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DOW_L = ["L", "M", "M", "J", "V", "S", "D"]
MON = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


# ------------------------------------------------------------------ configuración
def _num(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(v) else min(max(v, lo), hi)


def _date(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def sanitize(raw):
    """Completa con valores por defecto y acota todo lo que llega del cliente."""
    raw = raw or {}
    c = copy.deepcopy(DEFAULTS)
    for k, dv in DEFAULTS.items():
        if k not in raw:
            continue
        v = raw[k]
        if k in ENUMS:
            c[k] = v if v in ENUMS[k] else dv
        elif k == "cols":
            c[k] = {kk: bool((v or {}).get(kk, dd)) for kk, dd in dv.items()}
        elif k == "colors":
            c[k] = {kk: (v.get(kk) if isinstance(v, dict) and HEX.match(str(v.get(kk, ""))) else dd) for kk, dd in dv.items()}
        elif isinstance(dv, bool):
            c[k] = bool(v)
        elif k == "margin":
            c[k] = None if v in (None, "", 0) else _num(v, 3, 60, None)
        elif k in ("title", "subtitle", "footer_note"):
            c[k] = str(v or "")[:300]
        elif k in ("range_start", "range_end", "today_date"):
            c[k] = str(v or "")[:10]
        elif k == "max_level":
            c[k] = int(_num(v, 0, 20, 0))
        elif isinstance(dv, float):
            c[k] = _num(v, {"page_w": 100, "page_h": 100, "row_h_max": 2, "row_h": 2.5, "font_scale": 0.6}[k],
                        {"page_w": 5000, "page_h": 5000, "row_h_max": 20, "row_h": 20, "font_scale": 1.8}[k], dv)
    return c


# ------------------------------------------------------------------ utilidades de texto
def safe(s):
    """Reemplaza caracteres que Helvetica (WinAnsi) no puede dibujar."""
    return str(s).encode("cp1252", "replace").decode("cp1252")


def fit(s, font, fs, maxw_mm):
    if stringWidth(s, font, fs) / mm <= maxw_mm:
        return s
    while len(s) > 1 and stringWidth(s + "…", font, fs) / mm > maxw_mm:
        s = s[:-1]
    return s.rstrip() + "…"


def fmt_date(d, style):
    if style == "dmy4":
        return f"{d:%d/%m/%Y}"
    if style == "dmy_mon":
        return f"{d.day:02d}-{MON[d.month - 1]}-{d:%y}"
    return f"{DOW[d.weekday()]} {d:%d/%m/%y}"


def _num_es(v):
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


UNITS = {"m": ("min", "min"), "h": ("h", "h"), "d": ("día", "días"), "w": ("sem", "sem"),
         "mo": ("mes", "meses"), "y": ("año", "años"), "%": ("%", "%")}


def fmt_dur(v, u, signed=False):
    if v is None:
        return ""
    el = u.startswith("e") and u[1:] in UNITS
    one, many = UNITS.get(u[1:] if el else u, UNITS["d"])
    if u == "%":
        txt = f"{_num_es(abs(v))}%"
    else:
        txt = f"{_num_es(abs(v))} {one if abs(v) == 1 else many}" + (" trans." if el else "")
    if signed:
        return ("-" if v < 0 else "+") + txt
    return ("-" if v < 0 else "") + txt


LINK = {"FS": "FC", "SS": "CC", "FF": "FF", "SF": "CF"}


def fmt_pred(preds):
    out = []
    for p in preds:
        lag = p["lag_v"] or 0
        typ = LINK.get(p["type"], "FC") if (p["type"] != "FS" or lag) else ""
        out.append(f"{p['id']}{typ}{fmt_dur(lag, p['lag_u'], True) if lag else ''}")
    return ";".join(out)


def calendar_text(cal):
    wd, hrs = cal.get("workdays") or [], cal.get("hours") or []
    idx = [i for i, w in enumerate(wd) if w]
    if not idx:
        return ""
    if idx == list(range(idx[0], idx[-1] + 1)) and len(idx) > 2:
        days = f"{DOW_FULL[idx[0]]} a {DOW_FULL[idx[-1]]}"
    else:
        days = ", ".join(DOW_FULL[i] for i in idx)
    h = " y ".join(f"{a}–{b}" for a, b in hrs)
    return f"Calendario: {days}" + (f", {h}" if h else "")


# ------------------------------------------------------------------ preparación de filas
def prepare_rows(tasks, cfg):
    """Roll-up de resúmenes, filtro por nivel y tarea resumen del proyecto."""
    P = dt.datetime.fromisoformat
    T = []
    for t in tasks:
        t = dict(t)
        t["_s"], t["_f"] = P(t["start"]), P(t["finish"])
        T.append(t)
    n = len(T)
    for i, t in enumerate(T):                      # los resúmenes abarcan a sus descendientes
        if not t["summary"]:
            continue
        j = i + 1
        while j < n and T[j]["lvl"] > t["lvl"]:
            j += 1
        kids = T[i + 1:j]
        if kids:
            t["_s"] = min(k["_s"] for k in kids)
            t["_f"] = max(k["_f"] for k in kids)
    rows = []
    for t in T:
        is_root = t["id"] == 0 and t["lvl"] == 0 and t["summary"]
        if is_root and not cfg["show_project_summary"]:
            continue
        if cfg["max_level"] and t["lvl"] > cfg["max_level"]:
            continue
        rows.append(t)
    return T, rows


# ------------------------------------------------------------------ render
def render(data, raw_cfg=None, filename=""):
    cfg = sanitize(raw_cfg)
    warns = []
    meta, tasks = data["meta"], data["tasks"]
    cal = meta.get("calendar") or {}
    allT, rows = prepare_rows(tasks, cfg)
    n = len(rows)
    if n == 0:
        raise ValueError("No hay tareas para mostrar con el filtro actual")
    idx = {t["id"]: i for i, t in enumerate(rows)}
    root = next((t for t in allT if t["id"] == 0 and t["lvl"] == 0 and t["summary"]), None)

    # ---- hoja
    if cfg["page"] == "custom":
        a, b = cfg["page_w"], cfg["page_h"]
    else:
        a, b = PAGES[cfg["page"]]
    short, long_ = min(a, b), max(a, b)
    PW, PH = (long_, short) if cfg["orientation"] == "landscape" else (short, long_)
    S = min(PW, PH) / 707.0
    M = cfg["margin"] if cfg["margin"] else min(max(13 * S, 6.0), 13.0)
    FR = M * 0.54
    L, R, T0, B = M, PW - M, M, PH - M
    usable_w = R - L

    TH = 25 * S if cfg["show_title_block"] else 3 * S
    HDR_Y0 = T0 + TH
    HDR_H = 14 * S
    ROW_Y0 = HDR_Y0 + HDR_H
    foot_rows = (cfg["show_legend"], cfg["show_footer"] or cfg["footer_note"])
    LEG_H = (24 * S if any(foot_rows) else 4 * S)
    avail = B - LEG_H - ROW_Y0
    if cfg["layout"] == "fit":
        RH = min(cfg["row_h_max"], avail / n)
        rpp, npages = n, 1
        if RH < 3.4:
            warns.append(f"Altura de fila {RH:.1f} mm: el texto queda muy pequeño. Usa «Varias hojas», limita el nivel de esquema o una hoja mayor.")
    else:
        RH = cfg["row_h"]
        rpp = max(1, int(avail // RH))
        npages = math.ceil(n / rpp)

    fsc = cfg["font_scale"]
    ptrow = RH * mm
    FSN = max(ptrow * 0.50 * fsc, 3.5)       # texto de nombre
    FSS = max(ptrow * 0.46 * fsc, 3.5)       # texto de columnas
    FSH = max(HDR_H * mm * 0.24 * fsc, 4.5)  # cabeceras de tabla y escala
    BOLD, REG = "Helvetica-Bold", "Helvetica"
    pad = RH * 0.25
    base_lvl = min(t["lvl"] for t in rows)
    INDENT = RH * 0.51

    # ---- columnas
    DS = cfg["date_fmt"]
    colspec = []
    if cfg["cols"]["id"]:
        colspec.append(("Id", "c", lambda t: str(t["id"]), "id"))
    colspec.append(("Nombre de tarea", "l", lambda t: safe(t["name"].strip()), "name"))
    if cfg["cols"]["wbs"]:
        colspec.append(("EDT", "l", lambda t: safe(t["wbs"]), "wbs"))
    if cfg["cols"]["duration"]:
        colspec.append(("Duración", "r", lambda t: fmt_dur(t["dur_v"], t["dur_u"]), "dur"))
    if cfg["cols"]["start"]:
        colspec.append(("Comienzo", "c", lambda t: fmt_date(t["_s"], DS), "start"))
    if cfg["cols"]["finish"]:
        colspec.append(("Fin", "c", lambda t: fmt_date(t["_f"], DS), "fin"))
    if cfg["cols"]["pct"]:
        colspec.append(("% completado", "r", lambda t: f"{t['pct']:g}%", "pct"))
    if cfg["cols"]["pred"]:
        colspec.append(("Predecesoras", "l", lambda t: fmt_pred(t["preds"]), "pred"))
    if cfg["cols"]["res"]:
        colspec.append(("Recursos", "l", lambda t: safe(t["res"]), "res"))

    widths = []
    for label, al, fn, key in colspec:
        fnt = lambda t: BOLD if t["summary"] else REG
        if key == "name":
            w = max(stringWidth(fn(t), fnt(t), FSN) / mm + (t["lvl"] - base_lvl) * INDENT for t in rows) + 2 * pad + 1
            w = max(w, stringWidth(label, BOLD, FSH) / mm + 2 * pad)
            cap = 0.42 * usable_w
            if w > cap:
                warns.append("Los nombres largos se abrevian (…) para dejar espacio al Gantt.")
                w = cap
        else:
            fs = FSS if key != "id" else FSS
            w = max(stringWidth(fn(t), BOLD if (t["summary"] and key == "dur") else REG, fs) / mm for t in rows)
            w = max(w, stringWidth(label, BOLD, FSH) / mm) + 2 * pad
            if key in ("res", "wbs", "pred"):
                w = min(w, 0.16 * usable_w)
        widths.append(w)
    tbl_w = sum(widths)
    GX0, GX1 = L + tbl_w, R
    if (GX1 - GX0) < 0.35 * usable_w:
        warns.append("El Gantt queda estrecho (< 35 % del ancho): quita columnas o usa una hoja mayor.")

    # ---- escala de tiempo
    t0 = min(t["_s"] for t in rows).date()
    t1 = max(t["_f"] for t in rows).date()
    if cfg["range_mode"] == "custom":
        a_, b_ = _date(cfg["range_start"]), _date(cfg["range_end"])
        if a_ and b_ and b_ > a_:
            t0, t1 = a_, b_
        else:
            warns.append("Rango personalizado inválido (usa fecha de inicio < fin); se usa el rango automático.")
    TS = t0 - dt.timedelta(days=t0.weekday())
    TE = t1 + dt.timedelta(days=(6 - t1.weekday()) + 1)
    ndays = (TE - TS).days
    MPD = (GX1 - GX0) / ndays
    scale = cfg["timescale"]
    if scale == "days" and MPD < 1.8:
        warns.append(f"La escala diaria no cabe ({MPD:.2f} mm/día): se usa escala semanal.")
        scale = "weeks"
    wd = (cal.get("workdays") or [True] * 5 + [False] * 2)
    hrs = cal.get("hours") or [["09:00", "13:00"], ["15:00", "19:00"]]
    to_min = lambda s: int(s[:2]) * 60 + int(s[3:5])
    DS_MIN, DE_MIN = to_min(hrs[0][0]), to_min(hrs[-1][1])

    def xt(d, fin=False):
        base = (d.date() - TS).days
        mins = d.hour * 60 + d.minute
        if fin and mins < DS_MIN:                    # cierre nocturno -> fin del día hábil previo
            return GX0 + base * MPD
        f = min(max((mins - DS_MIN) / max(DE_MIN - DS_MIN, 1), 0.0), 1.0)
        return GX0 + (base + f) * MPD

    # ---- colores
    col = {k: HexColor(v) for k, v in cfg["colors"].items()}
    dark = lambda c_, f=0.6: Color(c_.red * f, c_.green * f, c_.blue * f)
    GRID_L, GRID_M2, GRID_M = Color(.90, .90, .90), Color(.72, .72, .72), Color(.55, .55, .55)
    ROWLN, HDRF, NONW = Color(.80, .80, .80), Color(.93, .93, .93), Color(.955, .955, .955)

    # ---- título / pie
    stem = re.sub(r"\.[A-Za-z0-9]+$", "", filename or "").replace("_", " ").strip()
    title = cfg["title"] or stem or (root["name"].strip() if root else "Cronograma")
    subtitle = cfg["subtitle"] or ((root["name"].strip() + "  ·  " if root and root["name"].strip().upper() != title.upper() else "") + "Cronograma de obra (diagrama de Gantt)")
    n_real = sum(1 for t in allT if not (t["id"] == 0 and t["lvl"] == 0))
    info_parts = []
    span_s = min(t["_s"] for t in allT).date() if allT else t0
    span_f = max(t["_f"] for t in allT).date() if allT else t1
    if root:
        span_s, span_f = root["_s"].date(), root["_f"].date()
        info_parts.append(f"Inicio: {fmt_date(span_s, DS)}")
        info_parts.append(f"Fin: {fmt_date(span_f, DS)}")
        info_parts.append(f"Duración: {fmt_dur(root['dur_v'], root['dur_u'])}")
    else:
        info_parts += [f"Inicio: {fmt_date(span_s, DS)}", f"Fin: {fmt_date(span_f, DS)}"]
    info_parts.append(f"Tareas: {n_real}")
    info_txt = "   ·   ".join(info_parts)
    print_date = dt.date.today()
    mark_date = _date(cfg["today_date"]) or print_date

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PW * mm, PH * mm))
    c.setTitle(safe(title)); c.setAuthor("mpp2plot"); c.setSubject("Cronograma Gantt")
    Y = lambda y: (PH - y) * mm
    X = lambda x: x * mm

    def line(x0, y0, x1, y1, w=0.3, color=black, dash=None):
        c.setStrokeColor(color); c.setLineWidth(w); c.setDash(*(dash or [])); c.line(X(x0), Y(y0), X(x1), Y(y1)); c.setDash()

    def rect(x, y, w, h, fill=None, stroke=None, lw=0.4):
        c.setLineWidth(lw)
        if fill is not None: c.setFillColor(fill)
        if stroke is not None: c.setStrokeColor(stroke)
        c.rect(X(x), Y(y + h), w * mm, h * mm, fill=1 if fill is not None else 0, stroke=1 if stroke is not None else 0)

    def text(x, y, s, font=REG, fs=9, color=black, al="l"):
        c.setFont(font, fs); c.setFillColor(color)
        {"l": c.drawString, "r": c.drawRightString, "c": c.drawCentredString}[al](X(x), Y(y), s)

    def poly(pts, fill):
        c.setFillColor(fill); p = c.beginPath(); p.moveTo(X(pts[0][0]), Y(pts[0][1]))
        for q in pts[1:]: p.lineTo(X(q[0]), Y(q[1]))
        p.close(); c.drawPath(p, fill=1, stroke=0)

    def clip(x, y, w, h):
        p = c.beginPath(); p.rect(X(x), Y(y + h), w * mm, h * mm); c.clipPath(p, stroke=0, fill=0)

    # ------------------------------------------------------------ una hoja
    def draw_page(pg):
        r0 = pg * rpp
        r1 = min(n, r0 + rpp)
        ROW_Y1 = ROW_Y0 + (r1 - r0) * RH
        ry = lambda i: ROW_Y0 + (i - r0) * RH       # y superior de la fila global i en esta hoja
        if cfg["frame"]:
            rect(FR, FR, PW - 2 * FR, PH - 2 * FR, stroke=black, lw=1.2)

        # título
        if cfg["show_title_block"]:
            ts, ss, is_, cs = 26 * S, 12.5 * S, 12 * S, 10 * S
            info_w = stringWidth(info_txt, BOLD, is_) / mm if cfg["show_info"] else 0
            room = usable_w - info_w - 12 * S
            tfs = ts
            while tfs > 8 and stringWidth(safe(title), BOLD, tfs) / mm > max(room, usable_w * 0.4):
                tfs -= 0.5
            text(L, T0 + 9 * S, fit(safe(title), BOLD, tfs, usable_w), BOLD, tfs)
            text(L, T0 + 17 * S, fit(safe(subtitle), REG, ss, max(room, usable_w * 0.4)), REG, ss, Color(.25, .25, .25))
            if cfg["show_info"]:
                text(R, T0 + 9 * S, info_txt, BOLD, is_, black, "r")
            if cfg["show_calendar"] and cal:
                text(R, T0 + 17 * S, calendar_text(cal), REG, cs, Color(.25, .25, .25), "r")
            line(L, T0 + 21 * S, R, T0 + 21 * S, 1.0)

        # cabecera de tabla
        rect(L, HDR_Y0, tbl_w, HDR_H, fill=HDRF)
        x = L
        for (label, al, fn, key), w in zip(colspec, widths):
            text(x + w / 2, HDR_Y0 + HDR_H / 2 + FSH * 0.3528 * 0.35, label, BOLD, FSH, black, "c")
            x += w
            line(x, HDR_Y0, x, ROW_Y1, 0.3, Color(.6, .6, .6))
        line(L, HDR_Y0, L, ROW_Y1, 0.3, Color(.6, .6, .6))

        # cabecera de escala + cuadrícula
        rect(GX0, HDR_Y0, GX1 - GX0, HDR_H, fill=HDRF)
        half = HDR_H / 2
        line(GX0, HDR_Y0 + half, GX1, HDR_Y0 + half, 0.3, Color(.6, .6, .6))
        FSM, FSW = max(HDR_H * mm * 0.214 * fsc, 4), max(HDR_H * mm * 0.18 * fsc, 3.6)
        ymid_t, ymid_b = HDR_Y0 + half / 2 + 1.3 * S, HDR_Y0 + 3 * half / 2 + 1.2 * S
        X_ = lambda d: GX0 + (d - TS).days * MPD
        body_lines = []

        def label_cells(cells, y, font, fs, _unused=None):
            """Usa la misma variante de rótulo (larga -> corta) en todas las celdas completas del nivel."""
            if not cells:
                return
            ws = sorted(b_ - a_ for a_, b_, _ in cells)
            ref = ws[len(ws) // 2]
            full = [cl for cl in cells if (cl[1] - cl[0]) >= 0.8 * ref]
            nv = max(len(cl[2]) for cl in cells)
            pick = None
            for vi in range(nv):
                if all(stringWidth(cl[2][min(vi, len(cl[2]) - 1)], font, fs) / mm + 1.2 <= (cl[1] - cl[0]) for cl in full):
                    pick = vi; break
            if pick is None:
                return
            for a_, b_, vs in cells:
                v = vs[min(pick, len(vs) - 1)]
                if stringWidth(v, font, fs) / mm + 1.2 <= (b_ - a_):
                    text((a_ + b_) / 2, y, v, font, fs, black, "c")

        def month_bounds():
            d_ = TS.replace(day=1)
            while d_ < TE:
                nm = (d_.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
                yield d_, nm
                d_ = nm

        cells_t, cells_b = [], []
        if scale == "months":
            for d_, nm in month_bounds():
                a_, b_ = X_(max(d_, TS)), X_(min(nm, TE))
                cells_b.append((a_, b_, [MON[d_.month - 1], MON[d_.month - 1][0]]))
                body_lines.append((b_, 0.9 if nm.month == 1 else 0.3, GRID_M if nm.month == 1 else GRID_M2, True))
            yrs = {}
            for d_, nm in month_bounds():
                yrs.setdefault(d_.year, [X_(max(d_, TS)), X_(min(nm, TE))])
                yrs[d_.year][1] = X_(min(nm, TE))
            cells_t = [(a_, b_, [str(y_)]) for y_, (a_, b_) in yrs.items()]
        elif scale == "days":
            wk = TS
            while wk < TE:
                a_, b_ = X_(wk), X_(wk + dt.timedelta(days=7))
                cells_t.append((a_, b_, [f"{wk.day:02d} {MON[wk.month - 1]} {wk:%Y}", f"{wk.day:02d} {MON[wk.month - 1]}", f"{wk.day:02d}"]))
                body_lines.append((b_, 0.5, GRID_M2, True))
                wk += dt.timedelta(days=7)
            for k in range(ndays):
                a_ = GX0 + k * MPD
                text(a_ + MPD / 2, ymid_b, DOW_L[(TS + dt.timedelta(days=k)).weekday()], REG, min(FSW, MPD * mm * 0.62), black, "c")
                if cfg["show_week_grid"]:
                    body_lines.append((a_ + MPD, 0.15, GRID_L, False))
            for d_, nm in month_bounds():
                body_lines.append((X_(min(nm, TE)), 0.6, GRID_M, True))
        else:
            for d_, nm in month_bounds():
                a_, b_ = X_(max(d_, TS)), X_(min(nm, TE))
                full = f"{MON[d_.month - 1]} {d_.year}"
                cells_t.append((a_, b_, [full, MON[d_.month - 1], MON[d_.month - 1][0]]))
                body_lines.append((b_, 0.5 if nm.month != 1 else 0.9, GRID_M, True))
            wk, w_len = TS, 7 * MPD
            step = 1
            while stringWidth("00", REG, FSW) / mm + 1.4 > w_len * step:
                step += 1
            k = 0
            while wk < TE:
                a_ = X_(wk)
                if k % step == 0:
                    text(a_ + w_len / 2, ymid_b, f"{wk.day:02d}", REG, FSW, black, "c")
                if wk != TS and cfg["show_week_grid"]:
                    body_lines.append((a_, 0.18, GRID_L, False))
                wk += dt.timedelta(days=7); k += 1

        label_cells(cells_t, ymid_t, BOLD, FSM)
        label_cells(cells_b, ymid_b, REG, FSW)
        c.saveState()
        clip(GX0, ROW_Y0, GX1 - GX0, ROW_Y1 - ROW_Y0)
        if cfg["shade_nonworking"]:
            for k in range(ndays):
                if not wd[(TS + dt.timedelta(days=k)).weekday()]:
                    rect(GX0 + k * MPD, ROW_Y0, MPD, ROW_Y1 - ROW_Y0, fill=NONW)
        c.restoreState()
        for xx, w_, colr, full_h in body_lines:
            if GX0 < xx < GX1:
                line(xx, HDR_Y0 if full_h else HDR_Y0 + half, xx, ROW_Y1, w_, colr)

        # filas de tabla
        for i in range(r0, r1):
            t = rows[i]
            y0 = ry(i)
            if cfg["show_row_lines"]:
                line(L, y0 + RH, GX1, y0 + RH, 0.15, ROWLN)
            base = y0 + RH / 2 + FSN * 0.3528 * 0.35
            fnt = BOLD if t["summary"] else REG
            x = L
            for (label, al, fn, key), w in zip(colspec, widths):
                s = fn(t)
                if key == "name":
                    ind = (t["lvl"] - base_lvl) * INDENT
                    text(x + pad + ind, base, fit(s, fnt, FSN, w - 2 * pad - ind), fnt, FSN)
                elif key == "id":
                    text(x + w / 2, base, s, REG, FSS, black, "c")
                else:
                    f_ = BOLD if (t["summary"] and key == "dur") else REG
                    if al == "c":
                        text(x + w / 2, base, s, f_, FSS, black, "c")
                    elif al == "r":
                        text(x + w - pad, base, s, f_, FSS, black, "r")
                    else:
                        text(x + pad, base, fit(s, f_, FSS, w - 2 * pad), f_, FSS)
                x += w
        line(L, HDR_Y0, R, HDR_Y0, 0.8); line(L, ROW_Y0, R, ROW_Y0, 0.6); line(L, ROW_Y1, R, ROW_Y1, 0.8)
        line(L, HDR_Y0, L, ROW_Y1, 0.8); line(R, HDR_Y0, R, ROW_Y1, 0.8); line(GX0, HDR_Y0, GX0, ROW_Y1, 0.6)

        # barras, vínculos y rotulos (recortados al área del Gantt)
        BH = RH * 0.52
        c.saveState()
        clip(GX0, ROW_Y0, GX1 - GX0, ROW_Y1 - ROW_Y0)

        for i in range(r0, r1):
            t = rows[i]
            y0 = ry(i); ym = y0 + RH / 2
            xs, xf = xt(t["_s"]), xt(t["_f"], True)
            if t["summary"]:
                h = RH * 0.30; yy = ym - RH * 0.22; tri = RH * 0.30
                rect(xs, yy, xf - xs, h, fill=col["summary"], stroke=col["summary"], lw=0.2)
                poly([(xs, yy), (xs + tri, yy), (xs, yy + h + tri * 0.9)], col["summary"])
                poly([(xf, yy), (xf - tri, yy), (xf, yy + h + tri * 0.9)], col["summary"])
            elif t["milestone"]:
                hs = RH * 0.36
                poly([(xs, ym - hs), (xs + hs, ym), (xs, ym + hs), (xs - hs, ym)], col["summary"])
                xf = xs + hs
            else:
                crit = t["critical"] and cfg["highlight_critical"]
                fill = col["critical"] if crit else col["task"]
                bh, by = BH, ym - BH / 2
                if cfg["show_baseline"] and t.get("bl_start") and t.get("bl_finish"):
                    bh, by = BH * 0.62, ym - RH * 0.30
                    bs_, bf_ = xt(dt.datetime.fromisoformat(t["bl_start"])), xt(dt.datetime.fromisoformat(t["bl_finish"]), True)
                    rect(bs_, ym + RH * 0.06, bf_ - bs_, BH * 0.34, fill=Color(.55, .55, .55), stroke=Color(.35, .35, .35), lw=0.25)
                rect(xs, by, xf - xs, bh, fill=fill, stroke=dark(fill), lw=0.35)
                if cfg["show_progress"] and t["pct"] > 0:
                    pw = (xf - xs) * min(t["pct"], 100) / 100
                    rect(xs, by + bh * 0.3, pw, bh * 0.4, fill=dark(fill, 0.45), stroke=None)
            lab = ""
            if cfg["bar_label"] == "resources" and not t["summary"]:
                lab = safe(t["res"])
            elif cfg["bar_label"] == "name":
                lab = safe(t["name"].strip())
            if lab:
                fs_l = FSS
                if xf + 1.5 + stringWidth(lab, REG, fs_l) / mm <= GX1:
                    text(xf + 1.5 + (RH * 0.3 if t["summary"] else 0), ym + fs_l * 0.3528 * 0.35, lab, REG, fs_l)
                else:
                    text(xs - 1.5, ym + fs_l * 0.3528 * 0.35, lab, REG, fs_l, black, "r")

        if cfg["show_links"]:
            g, ah, aw = RH * 0.20, RH * 0.24, RH * 0.135

            def link(pi, si, typ, crit_link):
                p, s = rows[pi], rows[si]
                colr = col["link_critical"] if (crit_link and p["critical"] and s["critical"]) else col["link"]
                yp, ys = ry(pi) + RH / 2, ry(si) + RH / 2
                sg = 1 if ys > yp else -1
                ps, pf, ss, sf = xt(p["_s"]), xt(p["_f"], True), xt(s["_s"]), xt(s["_f"], True)
                if typ == "FS":
                    if ss >= pf + 2 * g:
                        pts = [(pf, yp), (pf + g, yp), (pf + g, ys), (ss, ys)]
                    else:
                        yb = yp + sg * RH * 0.5
                        pts = [(pf, yp), (pf + g, yp), (pf + g, yb), (ss - g, yb), (ss - g, ys), (ss, ys)]
                    d = 1
                elif typ == "SS":
                    xv = min(ps, ss) - g
                    pts = [(ps, yp), (xv, yp), (xv, ys), (ss, ys)]; d = 1
                elif typ == "FF":
                    xv = max(pf, sf) + g
                    pts = [(pf, yp), (xv, yp), (xv, ys), (sf, ys)]; d = -1
                else:
                    xv = ps - g
                    pts = [(ps, yp), (xv, yp), (xv, ys), (sf, ys)]; d = -1
                c.setStrokeColor(colr); c.setLineWidth(0.3)
                pth = c.beginPath(); pth.moveTo(X(pts[0][0]), Y(pts[0][1]))
                for q in pts[1:-1]: pth.lineTo(X(q[0]), Y(q[1]))
                lx, ly_ = pts[-1]; pth.lineTo(X(lx - d * ah), Y(ly_)); c.drawPath(pth, fill=0, stroke=1)
                poly([(lx, ly_), (lx - d * ah, ly_ - aw), (lx - d * ah, ly_ + aw)], colr)

            for si in range(n):
                for pr in rows[si]["preds"]:
                    pi = idx.get(pr["id"])
                    if pi is None or (max(pi, si) < r0) or (min(pi, si) >= r1):
                        continue
                    link(pi, si, pr["type"], cfg["highlight_critical"])

        if cfg["today_line"] and TS <= mark_date <= TE:
            xx = GX0 + ((mark_date - TS).days + 0.5) * MPD
            line(xx, ROW_Y0, xx, ROW_Y1, 0.7, Color(.85, 0, 0), [2.2, 1.6])
        c.restoreState()

        # leyenda y pie
        if any(foot_rows):
            ly = B - LEG_H + 6 * S                       # leyenda anclada al pie de la hoja
            line(L, ly - 2 * S, R, ly - 2 * S, 0.5)
            lfs = max(9.5 * S, 6.0)
            if cfg["show_legend"]:
                text(L, ly + 4.5 * S, "Leyenda", BOLD, lfs + 0.5)
                lx = L + stringWidth("Leyenda", BOLD, lfs + 0.5) / mm + 6 * S
                my = ly + 3.4 * S
                sw, sh = 16 * S, 3.2 * S

                def lab(xx, s):
                    text(xx, my + 1.2 * S, s, REG, lfs)
                    return xx + stringWidth(s, REG, lfs) / mm + 9 * S
                rect(lx, my - sh / 2, sw, sh, fill=col["task"], stroke=dark(col["task"]), lw=0.35); lx = lab(lx + sw + 3 * S, "Tarea")
                if cfg["highlight_critical"]:
                    rect(lx, my - sh / 2, sw, sh, fill=col["critical"], stroke=dark(col["critical"]), lw=0.35); lx = lab(lx + sw + 3 * S, "Tarea crítica")
                hh = 1.9 * S
                rect(lx, my - sh / 2, sw, hh, fill=col["summary"], stroke=col["summary"], lw=0.2)
                poly([(lx, my - sh / 2), (lx + 2 * S, my - sh / 2), (lx, my - sh / 2 + hh + 2 * S)], col["summary"])
                poly([(lx + sw, my - sh / 2), (lx + sw - 2 * S, my - sh / 2), (lx + sw, my - sh / 2 + hh + 2 * S)], col["summary"])
                lx = lab(lx + sw + 3 * S, "Tarea resumen")
                hs = 1.9 * S
                poly([(lx + hs, my - hs), (lx + 2 * hs, my), (lx + hs, my + hs), (lx, my)], col["summary"])
                lx = lab(lx + 2 * hs + 3 * S, "Hito")
                if cfg["show_links"]:
                    line(lx, my, lx + 14 * S, my, 0.3, col["link"])
                    poly([(lx + 15.6 * S, my), (lx + 14 * S, my - 0.9 * S), (lx + 14 * S, my + 0.9 * S)], col["link"]); lx = lab(lx + 19 * S, "Vínculo")
                    if cfg["highlight_critical"]:
                        line(lx, my, lx + 14 * S, my, 0.3, col["link_critical"])
                        poly([(lx + 15.6 * S, my), (lx + 14 * S, my - 0.9 * S), (lx + 14 * S, my + 0.9 * S)], col["link_critical"]); lx = lab(lx + 19 * S, "Vínculo en ruta crítica")
            y2 = ly + 11 * S
            nfs = max(8.5 * S, 5.5)
            right = []
            if cfg["show_footer"]:
                right.append(f"Hoja ISO {cfg['page']} · {PW:.0f} × {PH:.0f} mm" if cfg["page"] in PAGES else f"Hoja {PW:.0f} × {PH:.0f} mm")
                right.append("imprimir al 100 % (sin ajustar a página)")
                if filename:
                    right.append(f"Fuente: {safe(filename)}")
                if cfg["show_print_date"]:
                    right.append(f"Impreso: {print_date:%d/%m/%Y}")
                if npages > 1:
                    right.append(f"Hoja {pg + 1} de {npages}")
            rtxt = "   |   ".join(right) if cfg["show_footer"] else ""
            if cfg["footer_note"]:
                text(L, y2 + 1.2 * S, fit(safe(cfg["footer_note"]), REG, nfs, usable_w * 0.5), REG, nfs, Color(.3, .3, .3))
            elif cfg["show_legend"]:
                note = "Tipos: sin sufijo / FC = fin-comienzo · CC = comienzo-comienzo · FF = fin-fin · CF = comienzo-fin;  +n días = retraso"
                if stringWidth(note, REG, nfs) / mm + stringWidth(rtxt, REG, nfs) / mm + 10 < usable_w:
                    text(L, y2 + 1.2 * S, note, REG, nfs, Color(.3, .3, .3))
            if rtxt:
                text(R, y2 + 1.2 * S, fit(rtxt, REG, nfs, usable_w * 0.75), REG, nfs, Color(.3, .3, .3), "r")

    for pg in range(npages):
        draw_page(pg)
        c.showPage()
    c.save()
    info = {"pages": npages, "rows": n, "row_h": round(RH, 2), "mm_per_day": round(MPD, 3),
            "page_mm": [round(PW, 1), round(PH, 1)], "font_pt": round(FSN, 1), "warnings": warns,
            "timescale": scale, "range": [str(TS), str(TE)]}
    return buf.getvalue(), info
