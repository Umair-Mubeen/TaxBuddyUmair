"""Batch 14 — IRIS withholding lines on /withholding-tax-rates/, rates from the WHT calculator rows."""
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from .iris_lines import IRIS_LINES, iris_lines
from .models import WHTRate


class IrisLinesTests(TestCase):
    def setUp(self):
        call_command("seed_wht_calc_2026", stdout=StringIO())

    def test_every_line_points_to_a_seeded_row(self):
        uids = set(WHTRate.objects.filter(tax_year="2026-2027", is_active=True).values_list("uid", flat=True))
        self.assertEqual([x["uid"] for x in IRIS_LINES if x["uid"] not in uids], [])
        self.assertEqual(len(iris_lines()), len(IRIS_LINES))

    def test_rates_come_from_the_database(self):
        rows = {x["label"]: x for x in iris_lines()}
        self.assertEqual(rows["Payment for services u/s 153(1)(b) @15%"]["filer"], "15%")
        self.assertEqual(rows["Payment for services u/s 153(1)(b) @15%"]["non_filer"], "30%")
        self.assertEqual(rows["Tax on remitting amounts abroad through credit / debit / prepaid cards u/s 236Y"]["filer"], "0.5%")
        WHTRate.objects.filter(uid="236Y_2627").update(filer=0.6)
        rows = {x["label"]: x for x in iris_lines()}
        self.assertEqual(rows["Tax on remitting amounts abroad through credit / debit / prepaid cards u/s 236Y"]["filer"], "0.6%")

    def test_clause_42_is_adjustable(self):
        rows = {x["label"]: x for x in iris_lines()}
        x = rows["Payment for services u/s 153(1)(b) @8% u/c (42) of Part IV of Second Schedule"]
        self.assertTrue(x["treatment"].startswith("Adjustable"))

    def test_page_shows_section_and_hides_inactive_rows(self):
        WHTRate.objects.filter(uid="236CB_2627").update(is_active=False)
        r = self.client.get("/withholding-tax-rates/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "IRIS withholding lines explained")
        self.assertContains(r, "Payment for services u/s 153(1)(b) @15%")
        self.assertNotContains(r, "Functions / gatherings charges u/s 236CB")
        self.assertContains(r, 'href="/Withholding-Tax-Card/"')

    def test_page_still_works_without_rows(self):
        WHTRate.objects.all().delete()
        r = self.client.get("/withholding-tax-rates/")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "IRIS withholding lines explained")
