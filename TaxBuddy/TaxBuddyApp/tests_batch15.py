"""Batch 15 — rate card page (WithholdingTaxRate) and WHT calculator (WHTRate) agree with the Ordinance:
153(2) 1.25%, 154/154A outside the Tenth Schedule (rule 10), 236G fertilizer, s.148 table, 155 non-ATL."""
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from . import wht_law_audit as W
from .management.commands import seed_wht_2026 as CARD
from .management.commands import seed_wht_calc_2026 as CALC
from .models import WithholdingTaxRate


def card_rows():
    return {(r[1], r[2]): r for r in CARD._build_rows()}


def calc_rows():
    return {r[0]: r for r in CALC.ROWS}


class OrdinanceRatesTests(SimpleTestCase):
    def test_153_2_follows_fbr_card(self):          # Batch 50: FBR card 1% / 2%; the note gives the law's 1.25%
        r = card_rows()[("Section 153", "Export house — services of stitching/dyeing/printing/embroidery/washing/sizing/weaving")]
        self.assertEqual((r[3], r[4]), ("1%", "2%"))
        self.assertIn("1.25%", r[6])
        self.assertEqual((calc_rows()["153_export_svc_2627"][6], calc_rows()["153_export_svc_2627"][8]), (1, 2))

    def test_154_and_154A_have_no_non_atl_increase(self):
        c = calc_rows()
        for uid, rate in (("154_goods_2627", 1.25), ("154_b2b_2627", 1.25), ("154A_it_2627", 0.25), ("154A_oth_2627", 1)):
            self.assertEqual((c[uid][6], c[uid][8]), (rate, rate), uid)
            self.assertEqual(W.expected_non_filer(uid), rate)
            self.assertEqual([w for w, ok in W.evidence(uid) if not ok], [], uid)

    def test_236g_fertilizer_and_236h(self):
        cr = card_rows()
        r = cr[("Section 236G", "Sales to distributors — fertilizer")]
        self.assertEqual((r[3], r[4]), ("0.25%", "0.7%"))       # Batch 50: FBR card
        self.assertIn("both ATLs", r[6])
        self.assertNotIn(("Section 236H", "Sales to wholesalers"), cr)

    def test_148_rows_on_rate_card(self):
        cr = card_rows()
        self.assertEqual(cr[("Section 148", "Import — goods in Part II, Twelfth Schedule (commercial importer)")][3], "3.5%")
        self.assertEqual(cr[("Section 148", "Import — goods in Part III, Twelfth Schedule (commercial importer)")][3], "6%")

    def test_155_non_atl_and_withholding_agent(self):
        cr = card_rows()
        r = cr[("Section 155", "Property rent — Rs 600,000–2,000,000")]
        self.assertEqual(r[4], "Rs 30,000 + 20%")
        self.assertFalse(any("Tenant" in x[5] for x in cr.values()))


class RateCardSeedTests(TestCase):
    def test_seed_retires_wholesalers_row(self):
        WithholdingTaxRate.objects.create(category="other", section="Section 236H", description="Sales to wholesalers",
                                          filer_rate="0.5%", non_filer_rate="1%", tax_year="2026-2027", is_active=True)
        call_command("seed_wht_2026", stdout=StringIO())
        self.assertFalse(WithholdingTaxRate.objects.get(description="Sales to wholesalers").is_active)
        r = self.client.get("/withholding-tax-rates/")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Sales to wholesalers")
        self.assertContains(r, "1.25%")
