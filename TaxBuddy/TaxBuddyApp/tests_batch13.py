"""Batch 13 — WHT calculator rates checked against the FBR WHT card 2026-27 and the Ordinance:
s.148 current table, 236Z non-ATL, 236H 'wholesalers' row retired."""
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from . import wht_law_audit as W
from .management.commands import seed_wht_calc_2026 as SEED
from .models import WHTRate


class Batch13LawTests(SimpleTestCase):
    def test_148_rows_follow_the_twelfth_schedule(self):
        rows = {r[0]: r for r in SEED.ROWS}
        self.assertEqual((rows["148_p1_2627"][6], rows["148_p1_2627"][8]), (1, 2))
        self.assertEqual((rows["148_p2_2627"][6], rows["148_p2_2627"][8]), (2, 4))
        self.assertEqual((rows["148_p2_comm_2627"][6], rows["148_p2_comm_2627"][8]), (3.5, 7))
        self.assertEqual((rows["148_p3_2627"][6], rows["148_p3_2627"][8]), (5.5, 11))
        self.assertEqual((rows["148_p3_comm_2627"][6], rows["148_p3_comm_2627"][8]), (6, 12))
        self.assertEqual(rows["148_pharma_2627"][6], 4)
        for old in ("148_comm_2627", "148_coal_2627", "148_ship_2627", "148_ind_2627", "148_co_2627", "148_oth_2627"):
            self.assertNotIn(old, rows)
            self.assertIn(old, W.RETIRED)

    def test_236z_non_atl_doubles_and_236h_wholesaler_gone(self):
        rows = {r[0]: r for r in SEED.ROWS}
        self.assertEqual(rows["236Z_2627"][8], 20)
        self.assertEqual(W.expected_non_filer("236Z_2627"), 20)
        self.assertNotIn("236H_whole_2627", rows)
        self.assertIn("236H_whole_2627", W.RETIRED)

    def test_new_rows_rest_on_words_in_the_law(self):
        for uid in ("148_p2_comm_2627", "148_p3_2627", "148_p3_comm_2627", "148_sro1125_2627",
                    "148_pharma_2627", "148_ev_ckd_2627"):
            self.assertEqual([w for w, ok in W.evidence(uid) if not ok], [], uid)


class Batch13CommandTests(TestCase):
    def test_seed_retires_old_rows(self):
        WHTRate.objects.create(uid="148_coal_2627", section="148", cat="imports", name="Import — coal",
                               rate_kind="percentage", filer=4, late_filer=4, non_filer=8, nature="Advance Tax",
                               tax_type="Minimum Tax", tax_year="2026-2027", is_active=True)
        call_command("seed_wht_calc_2026", stdout=StringIO())
        self.assertFalse(WHTRate.objects.get(uid="148_coal_2627").is_active)
        self.assertTrue(WHTRate.objects.get(uid="148_p3_comm_2627").is_active)

    def test_audit_reports_and_retires(self):
        call_command("seed_wht_calc_2026", stdout=StringIO())
        WHTRate.objects.filter(uid="236Z_2627").update(non_filer=10)
        WHTRate.objects.create(uid="236H_whole_2627", section="236H", cat="goods", name="Sales to wholesalers",
                               rate_kind="percentage", filer=0.5, late_filer=0.5, non_filer=1, nature="Advance Tax",
                               tax_type="Adjustable", tax_year="2026-2027", is_active=True)
        out = StringIO(); call_command("audit_wht_rates", stdout=out)
        self.assertIn("236H_whole_2627", out.getvalue())
        self.assertIn("236Z_2627", out.getvalue())
        call_command("audit_wht_rates", "--apply", stdout=StringIO())
        self.assertFalse(WHTRate.objects.get(uid="236H_whole_2627").is_active)
        self.assertEqual(float(WHTRate.objects.get(uid="236Z_2627").non_filer), 20)

    def test_api_hides_retired_rows(self):
        call_command("seed_wht_calc_2026", stdout=StringIO())
        WHTRate.objects.filter(uid="148_p1_2627").update(is_active=False)
        data = self.client.get("/api/wht-rates/?year=2026-2027").json()
        rows = data["rates"]
        self.assertNotIn("148_p1_2627", [r["id"] for r in rows])
