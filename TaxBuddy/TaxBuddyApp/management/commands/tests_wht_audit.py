"""
WHT / advance tax rate card (WHTRate, tax year 2026-27) checked against the law text.

    python manage.py test TaxBuddyApp.tests_wht_audit --settings=TaxBuddy.settings.local
"""
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from TaxBuddyApp import ai_regimes, wht_law_audit as W
from TaxBuddyApp.management.commands import seed_wht_calc_2026 as SEED
from TaxBuddyApp.models import WHTRate

KEYS = ["uid", "section", "cat", "name", "sub", "rate_kind", "filer", "late_filer", "non_filer", "nature",
        "tax_type", "slab_min", "slab_max", "base_tax"]


class LawEvidenceTests(SimpleTestCase):
    def test_every_rate_rests_on_words_in_the_law(self):
        missing = {uid: [w for w, ok in W.evidence(uid) if not ok] for uid in W.EXPECT}
        self.assertEqual({k: v for k, v in missing.items() if v}, {})

    def test_known_corrections(self):
        self.assertEqual(W.EXPECT["153_export_svc_2627"]["filer"], 1)             # Batch 50: FBR card; law text 1.25%
        self.assertIn("1.25%", W.CARD_OVER["153_export_svc_2627"]["law"])
        self.assertEqual(W.expected_non_filer("154A_it_2627"), 0.25)               # Tenth Schedule rule 10(ca)
        self.assertEqual(W.expected_non_filer("154_goods_2627"), 1.25)             # Tenth Schedule rule 10(c)
        self.assertEqual(W.expected_non_filer("153_fmcg_2627"), 11)                # (24C) needs both ATLs
        self.assertEqual(W.EXPECT["151_bank_2627"]["tax_type"], "Separate Block")  # s.7B, not final
        self.assertEqual(W.expected_non_filer("236K_over100_2627"), 18.5)          # Tenth Schedule table
        self.assertEqual(W.expected_non_filer("231B_1300_2627"), 4.5)              # +200%

    def test_148_regime_is_minimum(self):
        r = ai_regimes.regime("148")
        self.assertTrue(r["evidence"]["found"])
        self.assertTrue(r["regime"].startswith("minimum"))
        self.assertIn("industrial undertaking", r["rule"])


class SeedTests(SimpleTestCase):
    def rows(self):
        return [dict(zip(KEYS, r)) for r in SEED.ROWS]

    def test_seed_matches_the_law(self):
        res = W.audit(self.rows())
        self.assertEqual([(r["uid"], r["problems"]) for r in res if r["problems"]], [])

    def test_seed_has_the_missing_rows(self):
        uids = {r["uid"] for r in self.rows()}
        for row in W.NEW_ROWS:
            self.assertIn(row[0], uids)

    def test_every_seed_row_is_audited(self):
        self.assertEqual({r["uid"] for r in self.rows()} - set(W.EXPECT), set())

    def test_audit_catches_a_wrong_row(self):
        row = dict(self.rows()[0], filer=3.0)
        self.assertTrue(W.audit([row])[0]["problems"])


class CommandTests(TestCase):
    def test_report_apply_and_clean(self):
        call_command("seed_wht_calc_2026", stdout=StringIO())
        WHTRate.objects.filter(uid="154A_it_2627").update(non_filer=0.5)
        WHTRate.objects.filter(uid="156_win_2627").delete()
        out = StringIO()
        call_command("audit_wht_rates", stdout=out)
        self.assertIn("154A_it_2627", out.getvalue())
        self.assertIn("156_win_2627", out.getvalue())
        self.assertEqual(float(WHTRate.objects.get(uid="154A_it_2627").non_filer), 0.5)    # report changes nothing
        call_command("audit_wht_rates", "--apply", stdout=StringIO())
        self.assertEqual(float(WHTRate.objects.get(uid="154A_it_2627").non_filer), 0.25)
        self.assertTrue(WHTRate.objects.filter(uid="156_win_2627").exists())
        out = StringIO()
        call_command("audit_wht_rates", stdout=out)
        self.assertIn("0 row(s) differ from the law, 0 missing", out.getvalue())

    def test_calculator_page_has_distribution_tab(self):
        r = self.client.get("/Withholding-Tax-Card/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Distribution", r.content.decode())
        self.assertIn('value="Separate Block"', r.content.decode())