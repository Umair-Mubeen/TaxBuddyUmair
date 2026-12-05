"""Batch 5 tests: separate Income Tax Rates page, no personal contact details in
page source, cpanel deletes are POST-only.

    python manage.py test TaxBuddyApp.tests_batch5 --settings=TaxBuddy.settings.local
"""
import json
import re

from django.contrib.auth.models import User
from django.test import TestCase

from .models import FAQ, Blog, GlossaryTerm, Question


class IncomeTaxRatesPageTests(TestCase):
    def setUp(self):
        r = self.client.get("/income-tax-rates/")
        self.assertEqual(r.status_code, 200)
        self.html = r.content.decode()

    def test_title_and_h1(self):
        title = re.search(r"<title>(.*?)</title>", self.html, re.S).group(1)
        self.assertIn("Income Tax Rates Pakistan 2026-27", title)
        self.assertIn("<h1>Income Tax Rates — Pakistan 2026-2027</h1>", self.html)

    def test_salary_and_business_slabs_from_verified_tables(self):
        self.assertIn("Up to Rs 600,000", self.html)
        self.assertIn("Rs 1,424,000 + 35% of the amount above Rs 7,000,000", self.html)   # salary top slab
        self.assertIn("Rs 1,610,000 + 45% of the amount above Rs 5,600,000", self.html)   # business top slab

    def test_company_super_tax_surcharge(self):
        for text in ("Banking company", "42%", "Small company", "20%", "Any other company", "29%",
                     "Any other person — income above Rs 500 million", "8% of the income",
                     "Surcharge (section 4AB)", "Division II, Part I, First Schedule"):
            self.assertIn(text, self.html)

    def test_history_years_listed(self):
        for y in ("2025-2026", "2024-2025", "2023-2024"):
            self.assertIn(f"Salaried individuals — Tax Year {y}", self.html)

    def test_distinct_from_withholding_page(self):
        wht = self.client.get("/withholding-tax-rates/")
        self.assertEqual(wht.status_code, 200)
        wtitle = re.search(r"<title>(.*?)</title>", wht.content.decode(), re.S).group(1)
        self.assertIn("Withholding Tax Rates", wtitle)
        self.assertIn('href="/withholding-tax-rates/"', self.html)

    def test_indexable_canonical_and_jsonld(self):
        self.assertIn('content="index, follow"', self.html)
        self.assertIn('rel="canonical" href="https://www.taxbuddyumair.com/income-tax-rates/"', self.html)
        for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', self.html, re.S):
            json.loads(b)


class PageSourcePrivacyTests(TestCase):
    def test_no_personal_contact_in_source(self):
        for url in ("/privacy-policy/", "/income-tax-rates/", "/SalaryCalculator/"):
            html = self.client.get(url).content.decode()
            # the old commented-out topbar (phone, email, area) must not reach the page source
            self.assertNotIn("topbar-contact", html, url)
            self.assertNotIn("partials/topbar.html", html, url)

    def test_wht_schema_year(self):
        html = self.client.get("/Withholding-Tax-Card/").content.decode()
        self.assertIn("Finance Act 2026.", html)
        self.assertNotIn("80+ FBR sections — Finance Act 2025.", html)


class CpanelDeletePostOnlyTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("staff5", password="pw-12345-x", is_staff=True)
        self.client.force_login(self.staff)

    def check(self, url, model, pk):
        self.assertEqual(self.client.get(url).status_code, 405, url)            # link/GET cannot delete
        self.assertTrue(model.objects.filter(pk=pk).exists(), url)
        self.assertEqual(self.client.post(url).status_code, 302, url)           # form POST deletes
        return model.objects.filter(pk=pk)

    def test_blog(self):
        b = Blog.objects.create(title="Del me", slug="del-me", content="x", status="published", is_deleted=False)
        self.assertEqual(self.client.get(f"/delete-blog/{b.slug}/").status_code, 405)
        self.client.post(f"/delete-blog/{b.slug}/")
        b.refresh_from_db()
        self.assertTrue(b.is_deleted)

    def test_faq_glossary_question(self):
        f = FAQ.objects.create(question="Q?", answer="A")
        self.assertFalse(self.check(f"/delete-faq/{f.pk}/", FAQ, f.pk).exists())
        g = GlossaryTerm.objects.create(term="Del term", short_meaning="x")
        self.assertFalse(self.check(f"/delete-glossary/{g.pk}/", GlossaryTerm, g.pk).exists())
        q = Question.objects.create(question_text="Del?")
        self.assertFalse(self.check(f"/questions/delete/{q.pk}/", Question, q.pk).exists())

    def test_manage_pages_render_delete_forms_with_csrf(self):
        FAQ.objects.create(question="Q?", answer="A")
        html = self.client.get("/manage-faqs/").content.decode()
        self.assertRegex(html, r'<form method="post" action="/delete-faq/\d+/"[^>]*>'
                               r'<input type="hidden" name="csrfmiddlewaretoken"')
        self.assertNotRegex(html, r'<a href="/delete-faq/')
