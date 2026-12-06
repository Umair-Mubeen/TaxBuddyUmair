"""Batch 10 — Core Web Vitals guards (render-blocking fonts, font-swap CLS, ad space)."""
from pathlib import Path
from django.test import TestCase

APP = Path(__file__).resolve().parent


class CoreWebVitalsTests(TestCase):
    def test_main_css_has_no_blocking_font_import(self):
        css = (APP / "static/dist/css/main.css").read_text(encoding="utf-8")
        self.assertNotIn("@import", css)
        self.assertIn("'Inter Fallback'", css)
        self.assertIn("'Literata Fallback'", css)

    def test_homepage_loads_fonts_async_only(self):
        html = self.client.get("/").content.decode()
        self.assertNotIn('<link rel="stylesheet" href="https://fonts.googleapis.com', html)
        self.assertIn("Inter:wght@400;500;600;700;800", html)
        self.assertIn("font-family:'Inter Fallback'", html)
        self.assertIn("size-adjust:107.12%", html)

    def test_ad_slot_reserves_mobile_height(self):
        tpl = (APP / "templates/partials/ad_unit.html").read_text(encoding="utf-8")
        self.assertIn("tb-ad-slot", tpl)
        self.assertIn("min-height:280px", tpl)
        self.assertIn("adsbygoogle", tpl)  # ads still served
