"""Pruebas del núcleo y de la API de escritorio (sin Java ni ventana).  python -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="m2p_cfg_")
import core  # noqa: E402
import desktop  # noqa: E402
from test_gantt_plot import sample  # noqa: E402


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.c = core.Core()

    def test_render_before_load(self):
        with self.assertRaises(core.CoreError) as cm:
            self.c.render({})
        self.assertEqual(cm.exception.status, 409)

    def test_set_data_meta_render_and_preview(self):
        meta = self.c.set_data(sample(), "Obra Ñandú.mpp")
        self.assertEqual(meta["n_tasks"], 5)
        self.assertTrue(meta["has_baseline"] and meta["has_resources"] and meta["has_progress"] and meta["has_root"])
        info = self.c.render({"page": "A1", "layout": "paginate"})
        self.assertGreaterEqual(info["pages"], 1)
        self.assertEqual(self.c.pdf_bytes()[:5], b"%PDF-")
        self.assertEqual(self.c.pdf_name(), "Obra Ñandú_A1.pdf")
        png = self.c.preview_png(1, 900)
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        from PIL import Image
        import io
        w, h = Image.open(io.BytesIO(png)).size
        self.assertAlmostEqual(w, 900, delta=2)
        self.assertGreater(w, h * 0.5)

    def test_preview_page_clamped_and_pixel_cap(self):
        self.c.set_data(sample(), "x.mpp")
        self.c.render({})
        png = self.c.preview_png(99, 100000)             # hoja fuera de rango y ancho enorme: se acota
        from PIL import Image
        import io
        w, h = Image.open(io.BytesIO(png)).size
        self.assertLessEqual(w * h, core.MAX_PREVIEW_PX * 1.01)

    def test_new_render_invalidates_preview_document(self):
        self.c.set_data(sample(), "x.mpp")
        self.c.render({"page": "A3"})
        a = self.c.preview_png(1, 600)
        self.c.render({"page": "A3", "orientation": "portrait"})
        b = self.c.preview_png(1, 600)
        self.assertNotEqual(a, b)

    def test_empty_schedule_rejected(self):
        with self.assertRaises(core.CoreError):
            self.c.set_data({"meta": {}, "tasks": []}, "vacio.mpp")

    def test_load_errors(self):
        with self.assertRaises(core.CoreError) as cm:
            self.c.load(__file__, "x.txt")
        self.assertEqual(cm.exception.status, 415)
        with self.assertRaises(core.CoreError) as cm:
            self.c.load("/no/existe.mpp")
        self.assertEqual(cm.exception.status, 404)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.api = desktop.Api()
        self.tmp = Path(tempfile.mkdtemp(prefix="m2p_api_"))
        self.api._ask_save = lambda name: str(self.tmp / "salida")        # sin extensión: debe añadirse .pdf
        self.api.nextopen = None
        self.api._ask_open = lambda: self.api.nextopen

    def test_methods_never_raise_and_report_errors(self):
        r = self.api.render({})
        self.assertFalse(r["ok"])
        self.assertIn("Cargue", r["error"])
        self.assertFalse(self.api.preview(1, 800)["ok"])
        self.assertFalse(self.api.save_pdf()["ok"])
        self.assertFalse(self.api.open_path("/no/existe.mpp")["ok"])

    def test_choose_cancel_and_flow_with_loaded_data(self):
        self.assertEqual(self.api.choose_file(), {"ok": True, "path": None})
        self.api._core.set_data(sample(), "demo.mpp")
        r = self.api.render({"page": "A2"})
        self.assertTrue(r["ok"] and r["info"]["pages"] >= 1)
        p = self.api.preview(1, 700)
        self.assertTrue(p["ok"] and p["src"].startswith("data:image/png;base64,"))
        s = self.api.save_pdf()
        self.assertTrue(s["ok"] and s["path"].endswith(".pdf"))
        self.assertEqual(Path(s["path"]).read_bytes()[:5], b"%PDF-")

    def test_save_cancelled_and_settings_roundtrip(self):
        self.api._core.set_data(sample(), "demo.mpp")
        self.api.render({})
        self.api._ask_save = lambda name: None
        self.assertEqual(self.api.save_pdf(), {"ok": True, "cancelled": True})
        self.assertEqual(self.api.get_settings()["settings"] is None or isinstance(self.api.get_settings()["settings"], dict), True)
        self.assertTrue(self.api.set_settings({"page": "A3", "colors": {"task": "#123456"}})["ok"])
        self.assertEqual(self.api.get_settings()["settings"]["colors"]["task"], "#123456")

    def test_first_helper_normalizes_dialog_results(self):
        self.assertIsNone(desktop._first(None))
        self.assertIsNone(desktop._first([]))
        self.assertEqual(desktop._first(("/a/b.mpp",)), "/a/b.mpp")
        self.assertEqual(desktop._first("/a/c.mpp"), "/a/c.mpp")

    def test_html_is_self_contained(self):
        html = desktop.build_html()
        self.assertIn("window.__DESKTOP__ = true", html)
        self.assertNotIn("<!--MODE-->", html)
        self.assertNotIn("/static/", html)                  # sin recursos externos: se entrega como texto
        self.assertLess(len(html.encode("utf-8")), 1_000_000)   # NavigateToString de WebView2 admite ~2 MB


if __name__ == "__main__":
    unittest.main()
