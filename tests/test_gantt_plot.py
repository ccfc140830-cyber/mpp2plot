"""Pruebas del motor de plot con datos sintéticos (no requieren Java).  python -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gantt_plot as g  # noqa: E402


def task(i, name, lvl, s, f, summary=False, crit=False, preds=(), pct=0, res="", ms=False):
    return {"id": i, "uid": i, "wbs": str(i), "name": name, "lvl": lvl, "start": s, "finish": f, "dur_v": 5.0, "dur_u": "d",
            "pct": pct, "summary": summary, "milestone": ms, "critical": crit, "preds": list(preds), "res": res,
            "bl_start": s if i == 2 else None, "bl_finish": f if i == 2 else None}


def sample(n_extra=0):
    t = [task(0, "OBRA", 0, "2027-01-04T09:00", "2027-03-05T19:00", True),
         task(1, "Fase 1", 1, "2027-01-04T09:00", "2027-01-15T19:00", True),
         task(2, "Excavación Ñandú", 2, "2027-01-04T09:00", "2027-01-08T19:00", crit=True, pct=50, res="Cuadrilla A"),
         task(3, "Armado y vaciado", 2, "2027-01-11T09:00", "2027-01-15T19:00", crit=True,
              preds=[{"id": 2, "type": "FS", "lag_v": 0.0, "lag_u": "d"}]),
         task(4, "Hito", 1, "2027-03-05T19:00", "2027-03-05T19:00", ms=True,
              preds=[{"id": 3, "type": "FS", "lag_v": 2.0, "lag_u": "d"}, {"id": 2, "type": "SS", "lag_v": 0.0, "lag_u": "d"}])]
    for k in range(n_extra):
        t.append(task(10 + k, f"Tarea {k}", 1, "2027-02-01T09:00", "2027-02-12T19:00"))
    return {"meta": {"title": "OBRA", "calendar": {"workdays": [True] * 5 + [False] * 2, "hours": [["09:00", "13:00"], ["15:00", "19:00"]]}},
            "tasks": t}


class Sanitize(unittest.TestCase):
    def test_clamps_and_defaults(self):
        c = g.sanitize({"page": "zzz", "row_h_max": "abc", "font_scale": 99, "colors": {"task": "red"}, "margin": 500, "max_level": -3})
        self.assertEqual(c["page"], "B1")
        self.assertEqual(c["row_h_max"], 7.0)
        self.assertEqual(c["font_scale"], 1.8)
        self.assertEqual(c["colors"]["task"], g.DEFAULTS["colors"]["task"])
        self.assertEqual(c["margin"], 60)
        self.assertEqual(c["max_level"], 0)


class Render(unittest.TestCase):
    def pdf(self, cfg=None, data=None):
        out, info = g.render(data or sample(), cfg or {}, "demo_obra.mpp")
        self.assertTrue(out.startswith(b"%PDF"))
        return out, info

    def test_default_b1(self):
        _, i = self.pdf()
        self.assertEqual(i["page_mm"], [1000, 707]); self.assertEqual(i["pages"], 1)

    def test_page_sizes_and_orientation(self):
        _, i = self.pdf({"page": "A3", "orientation": "portrait"})
        self.assertEqual(i["page_mm"], [297, 420])
        _, i = self.pdf({"page": "custom", "page_w": 500, "page_h": 700, "orientation": "landscape"})
        self.assertEqual(i["page_mm"], [700, 500])

    def test_paginate(self):
        _, i = self.pdf({"layout": "paginate", "page": "A4", "row_h": 6}, sample(120))
        self.assertGreater(i["pages"], 1)

    def test_level_filter_and_root(self):
        _, i = self.pdf({"max_level": 1, "show_project_summary": False})
        self.assertEqual(i["rows"], 2)

    def test_all_options_do_not_crash(self):
        for ts in ("weeks", "days", "months"):
            self.pdf({"timescale": ts, "show_baseline": True, "bar_label": "resources", "today_line": True, "today_date": "2027-02-01",
                      "shade_nonworking": True, "cols": {"pct": True, "res": True, "wbs": True}, "date_fmt": "dmy_mon",
                      "range_mode": "custom", "range_start": "2027-01-01", "range_end": "2027-04-01"})

    def test_empty_filter_raises(self):
        with self.assertRaises(ValueError):
            g.render({"meta": {}, "tasks": [task(5, "x", 3, "2027-01-04T09:00", "2027-01-05T19:00")]}, {"max_level": 1}, "")

    def test_text_outside_winansi_is_safe(self):
        d = sample(); d["tasks"][2]["name"] = "Tarea ≥ 5 \U0001F6A7 Ж"
        self.pdf(data=d)


class Formats(unittest.TestCase):
    def test_duration_and_pred(self):
        self.assertEqual(g.fmt_dur(1, "d"), "1 día"); self.assertEqual(g.fmt_dur(138.5625, "d"), "138,56 días")
        self.assertEqual(g.fmt_pred([{"id": 14, "type": "SS", "lag_v": 7.0, "lag_u": "d"}]), "14CC+7 días")
        self.assertEqual(g.fmt_pred([{"id": 6, "type": "FS", "lag_v": 0.0, "lag_u": "d"}]), "6")


if __name__ == "__main__":
    unittest.main()
