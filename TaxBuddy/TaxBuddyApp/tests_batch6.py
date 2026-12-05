"""Batch 6 tests: privacy-safe GA4 events, clean page URLs for GA, absolute
og:image, charset first in <head>.

    python manage.py test TaxBuddyApp.tests_batch6 --settings=TaxBuddy.settings.local
"""
import re
import shutil
import subprocess
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase, TestCase

from .models import Blog

APP = Path(__file__).resolve().parent
JS = (APP / "static" / "dist" / "js" / "tb-analytics.js").read_text(encoding="utf-8")


class HeadAndSharingTests(TestCase):
    def setUp(self):
        self.html = self.client.get("/privacy-policy/").content.decode()

    def test_charset_and_viewport_first(self):
        head = self.html.split("<head>", 1)[1]
        self.assertTrue(head.lstrip().startswith('<meta charset="UTF-8">'))
        self.assertLess(head.index('name="viewport"'), head.index("googlesyndication"))

    def test_og_and_twitter_image_absolute(self):
        for prop in ('property="og:image"', 'name="twitter:image"'):
            m = re.search(prop + r'\s+content="([^"]+)"', self.html)
            self.assertTrue(m.group(1).startswith("https://www.taxbuddyumair.com/"), m.group(1))

    def test_article_og_image_absolute(self):
        Blog.objects.create(title="OG test", slug="og-test", content="x", status="published", is_deleted=False)
        html = self.client.get("/articles/og-test/").content.decode()
        m = re.search(r'property="og:image"\s+content="([^"]+)"', html)
        self.assertTrue(m.group(1).startswith("https://www.taxbuddyumair.com/"), m.group(1))

    def test_ga_and_adsense_kept_and_url_cleaned(self):
        self.assertIn("googletagmanager.com/gtag/js?id=G-V2T7QFW14J", self.html)
        self.assertIn("gtag('config', 'G-V2T7QFW14J', {", self.html)
        self.assertIn("page_location: window.tbCleanUrl()", self.html)
        self.assertIn("pagead2.googlesyndication.com", self.html)
        self.assertIn("dist/js/tb-analytics.js", self.html)


class AnalyticsScriptRulesTests(SimpleTestCase):
    def test_only_whitelisted_parameters(self):
        allowed = set(re.findall(r"'(\w+)'", re.search(r"var ALLOWED = \[(.*?)\];", JS).group(1)))
        self.assertEqual(allowed, {"calculator_name", "tax_year", "page_type", "link_type", "method", "target"})

    def test_never_reads_inputs_or_chat_text(self):
        for bad in (".value)", "taInput", "income_amount", "FormData", "textContent", "innerText"):
            self.assertNotIn(bad, JS, bad)

    def test_digits_and_emails_dropped(self):
        self.assertIn(r"/\d{5,}|@/", JS)

    @skipUnless(shutil.which("node"), "node not installed")
    def test_js_behaviour(self):
        r = subprocess.run(["node", str(APP / "js_tests" / "tb_analytics_test.js")],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("ALL JS TESTS PASS", r.stdout)
