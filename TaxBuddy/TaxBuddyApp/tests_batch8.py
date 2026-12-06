"""Batch 8 tests: WHT distribution tab, no debug prints, real sitemap lastmod.

    python manage.py test TaxBuddyApp.tests_batch8 --settings=TaxBuddy.settings.local
"""
import re
from pathlib import Path

from django.test import TestCase

APP = Path(__file__).resolve().parent


def _lastmod(xml, path):
    m = re.search(r"<loc>https?://[^/<]+" + re.escape(path) + r"</loc><lastmod>([\d-]+)</lastmod>", xml)
    return m and m.group(1)


class Batch8Tests(TestCase):
    def test_wht_page_has_distribution_tab(self):
        html = self.client.get("/Withholding-Tax-Card/").content.decode()
        self.assertIn("whtSetCat('distribution',this)", html)
        self.assertIn('<option value="distribution">', html)

    def test_no_debug_prints_in_views(self):
        src = (APP / "views.py").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^\s*print\(", src, re.M), [])

    def test_robots_served_from_view_only(self):
        self.assertFalse((APP / "templates" / "robots.txt").exists())
        self.assertIn("Sitemap: https://www.taxbuddyumair.com/sitemap.xml", self.client.get("/robots.txt").content.decode())

    def test_sitemap_lastmod_is_per_page(self):
        xml = self.client.get("/sitemap.xml").content.decode().replace("\n", "").replace(" ", "")
        self.assertEqual(_lastmod(xml, "/SalaryCalculator/"), "2026-12-05")
        self.assertEqual(_lastmod(xml, "/BusinessCalculator/"), "2026-11-26")
        self.assertEqual(_lastmod(xml, "/editorial-policy/"), "2026-12-05")
        self.assertEqual(_lastmod(xml, "/tax-guides/salary/"), "2026-12-05")
