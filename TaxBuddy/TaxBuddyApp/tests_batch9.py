"""Batch 9 tests: /tax-calculators/ hub for generic 'tax calculator' searches.

    python manage.py test TaxBuddyApp.tests_batch9 --settings=TaxBuddy.settings.local
"""
import json
import re

from django.test import TestCase
from django.urls import reverse

from . import views


class CalculatorsHubTests(TestCase):
    def setUp(self):
        r = self.client.get("/tax-calculators/")
        self.assertEqual(r.status_code, 200)
        self.html = r.content.decode()

    def test_title_targets_generic_query(self):
        title = re.search(r"<title>(.*?)</title>", self.html, re.S).group(1)
        self.assertTrue(title.startswith("Tax Calculator Pakistan 2026-27"))
        self.assertIn('content="index, follow"', self.html)

    def test_lists_every_calculator_and_each_link_works(self):
        names = [n for _, items in views.CALCULATOR_GROUPS for n, _, _ in items]
        self.assertEqual(len(names), len(set(names)))
        for n in names:
            url = reverse(n)
            self.assertIn(f'href="{url}"', self.html, n)
            self.assertEqual(self.client.get(url).status_code, 200, n)

    def test_itemlist_schema_valid(self):
        blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', self.html, re.S)]
        item = next(b for b in blocks if b.get("@type") == "ItemList")
        self.assertEqual([e["position"] for e in item["itemListElement"]],
                         list(range(1, len(item["itemListElement"]) + 1)))

    def test_linked_from_nav_footer_and_sitemap(self):
        home = self.client.get("/privacy-policy/").content.decode()
        self.assertGreaterEqual(home.count('href="/tax-calculators/"'), 2)
        self.assertIn("/tax-calculators/", self.client.get("/sitemap.xml").content.decode())
