"""Batch 49 — WHT seed: s.235 commercial / industrial slab table and FBR-card rows missing from the seed
(s.152, s.151 sukuk, s.151B, s.150 mutual funds / SPV, s.231B(2A)), each checked against the law text."""
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from . import agent_tools, wht_law_audit as W
from .models import WHTRate


class SeedRowsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        WHTRate.objects.create(uid="235_comm_2627", section="235", cat="other", name="old", sub="",
                               rate_kind="percentage", filer=12, late_filer=12, non_filer=12, nature="Advance Tax",
                               tax_type="Minimum Tax", tax_year="2026-2027", is_active=True)
        call_command("seed_wht_calc_2026", stdout=StringIO())

    def calc(self, uid, amount, status="filer"):
        return agent_tools.calculate_wht(uid, amount, status, tax_year="2026-2027")["tax"]

    def test_old_235_rows_hidden_not_deleted(self):
        r = WHTRate.objects.get(uid="235_comm_2627")
        self.assertFalse(r.is_active)
        self.assertIn("235_ind_2627", W.RETIRED)

    def test_235_commercial_bands(self):
        self.assertEqual(self.calc("235c_s1_2627", 400), 0)
        self.assertEqual(self.calc("235c_s1_2627", 10_000), 1_000)        # 10% of the whole bill
        self.assertEqual(self.calc("235c_s1_2627", 20_000), 2_000)
        self.assertEqual(self.calc("235c_s1_2627", 50_000), 1_950 + 3_600)  # 1,950 + 12% of 30,000

    def test_235_industrial_bands_and_no_non_atl_increase(self):
        self.assertEqual(self.calc("235i_s3_2627", 50_000), 1_950 + 1_500)
        self.assertEqual(self.calc("235i_s3_2627", 50_000, "non_filer"), 1_950 + 1_500)   # rule 10(i)
        self.assertEqual(self.calc("235i_s2_2627", 5_000), 500)

    def test_commercial_and_industrial_not_mixed(self):
        secs = set(WHTRate.objects.filter(uid__startswith="235c_").values_list("section", flat=True))
        self.assertEqual(secs, {"235 (commercial)"})

    def test_new_rows_rates(self):
        cases = {"152_1A_2627": (7, 7), "152_2Ab_oth_2627": (15, 30), "152_2Ab_it_2627": (4, 8),
                 "151_sukuk_co_2627": (25, 50), "151_sukuk_lo_2627": (10, 20), "151B_1y_2627": (15, 30),
                 "150_mf_debt_2627": (25, 50), "150_spv_reit_2627": (0, 0), "150_spv_oth_2627": (35, 70),
                 "231B2A_over2000_2627": (400_000, 1_200_000)}
        for uid, (f, nf) in cases.items():
            r = WHTRate.objects.get(uid=uid, is_active=True)
            self.assertEqual((float(r.filer), float(r.non_filer)), (f, nf), uid)

    def test_regimes(self):
        get = lambda u: WHTRate.objects.get(uid=u).tax_type
        self.assertEqual(get("152_1A_2627"), "Minimum Tax")       # s.152(1B)
        self.assertEqual(get("152_1D_2627"), "Final Tax")         # s.152(1E)
        self.assertEqual(get("151B_4y_2627"), "Final Tax")        # s.151B(4)

    def test_fixed_231B2A(self):
        self.assertEqual(self.calc("231B2A_1000_2627", 3_000_000, "non_filer"), 300_000)

    def test_audit_clean(self):
        res = {r["uid"]: r for r in W.audit(WHTRate.objects.filter(uid__in=[x[0] for x in W.B49_ROWS]))}
        self.assertEqual(len(res), len(W.B49_ROWS))
        for uid, r in res.items():
            self.assertEqual(r["problems"], [], uid)

    def test_iris_line_points_to_active_row(self):
        from .iris_lines import IRIS_LINES
        uids = [x["uid"] for x in IRIS_LINES]
        self.assertIn("235c_s3_2627", uids)
        self.assertNotIn("235_comm_2627", uids)


class EvidenceTests(TestCase):
    def test_every_row_has_law_words_found(self):
        for row in W.B49_ROWS:
            self.assertTrue(row[11], row[0])
            self.assertEqual([w for w, ok in W.evidence(row[0]) if not ok], [], row[0])

    def test_audit_command_adds_missing_rows(self):
        call_command("audit_wht_rates", "--apply", stdout=StringIO())
        r = WHTRate.objects.get(uid="235c_s3_2627")
        self.assertEqual((float(r.base_tax), r.slab_min), (1950, 20001))
