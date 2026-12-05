"""Batch 3 tests: /SalaryCalculator/ examples, take-home, legal basis, 301 from the
2026-27 duplicate, sitemap. Tax logic itself is not changed by this batch.

    python manage.py test TaxBuddyApp.tests_salary_page --settings=TaxBuddy.settings.local
"""
import inspect
import json
import re

from django.test import TestCase

from . import tax_rates_verified as V
from . import views
from .models import Blog, TaxBracket


def load_slabs(*years):
    for year in years:
        rows, _ = V.table("salary", year)
        for lo, hi, rate, base_income, base_tax in rows:
            TaxBracket.objects.create(year=year, income_min=lo, income_max=hi, rate=rate,
                                      base_income=base_income, base_tax=base_tax)


class SalaryPageTests(TestCase):
    def setUp(self):
        load_slabs("2026-2027", "2025-2026")

    def get(self):
        r = self.client.get("/SalaryCalculator/")
        self.assertEqual(r.status_code, 200)
        return r, r.content.decode()

    def test_title_and_description(self):
        _, html = self.get()
        title = re.search(r"<title>(.*?)</title>", html, re.S).group(1)
        self.assertIn("Salary Tax Calculator 2026-27 Pakistan", title)
        self.assertIn("Take-Home", title)
        self.assertIn("take-home pay", html)

    def test_examples_match_engine(self):
        r, html = self.get()
        ex = r.context["examples"]
        self.assertEqual([x["monthly"] for x in ex], views.SALARY_EXAMPLE_MONTHLY)
        for x in ex:
            direct = views.FetchResult("2026-2027", "2025-2026", "Salary Individual", x["monthly"] * 12)
            a, b = direct["tax_year_1_result"], direct["tax_year_2_result"]
            self.assertEqual(x["tax_year"], a["total_tax_with_surcharge"])
            self.assertEqual(x["tax_month"], a["per_month"])
            self.assertEqual(x["change_month"], a["per_month"] - b["per_month"])
            self.assertEqual(x["net_year"], x["annual"] - x["tax_year"])

    def test_known_values_rs_200k(self):
        r, html = self.get()
        row = next(x for x in r.context["examples"] if x["monthly"] == 200_000)
        # 2,400,000: 116,000 + 20% x 200,000 = 156,000 (the page's own worked example)
        self.assertEqual(row["tax_year"], 156_000)
        self.assertEqual(row["tax_month"], 13_000)
        self.assertEqual(row["net_month"], 187_000)
        # 2025-26: 116,000 + 23% x 200,000 = 162,000 -> 13,500 a month
        self.assertEqual(row["change_month"], -500)
        self.assertIn("Rs 500 less", html)

    def test_no_examples_when_db_slabs_do_not_match_law(self):
        TaxBracket.objects.filter(year="2026-2027", rate=0.20).update(rate=0.21)
        r, html = self.get()
        self.assertFalse(r.context.get("examples"))
        self.assertNotIn("take-home pay 2026-2027 — examples", html)
        self.assertNotIn("matches the Ordinance text", html)

    def test_legal_basis_and_review_note(self):
        _, html = self.get()
        self.assertIn("First Schedule, Part I, Division I, clause (2)", html)
        self.assertIn("matches the Ordinance text as amended up to 30 June 2026", html)
        self.assertIn('href="/salary-tax-slabs-history/"', html)

    def test_post_shows_take_home(self):
        r = self.client.post("/SalaryCalculator/", {"income_amount": "100000", "income_type": "Monthly",
                                                    "tax_year_1": "2026-2027", "tax_year_2": "2025-2026"})
        self.assertEqual(r.status_code, 200)
        # 1,200,000: 1% x 600,000 = 6,000 a year -> 500 a month
        self.assertEqual(r.context["take_home_month"], 99_500)
        self.assertEqual(r.context["take_home_year"], 1_194_000)

    def test_related_salary_articles_linked(self):
        Blog.objects.create(title="Salary tax on bonus", slug="salary-tax-bonus", content="x",
                            status="published", is_deleted=False)
        Blog.objects.create(title="Draft salary post", slug="draft-salary", content="x", status="draft")
        _, html = self.get()
        self.assertIn('href="/articles/salary-tax-bonus/"', html)
        self.assertNotIn("draft-salary", html)
        self.assertIn('href="/ai-chat/"', html)

    def test_jsonld_valid(self):
        _, html = self.get()
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
            json.loads(block)

    def test_no_debug_prints(self):
        self.assertNotIn("print(", inspect.getsource(views.SalaryCalculator))


class DuplicateUrlTests(TestCase):
    def test_old_2026_27_url_redirects_301(self):
        r = self.client.get("/salary-tax-calculator-2026-27/")
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r["Location"], "/SalaryCalculator/")

    def test_sitemap_lists_only_main_salary_url(self):
        xml = self.client.get("/sitemap.xml").content.decode()
        self.assertIn("/SalaryCalculator/", xml)
        self.assertNotIn("salary-tax-calculator-2026-27", xml)
