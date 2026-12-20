"""Batch 50 — WHT rates follow the FBR WHT rate card 2026-27 (owner's decision, 20 Dec 2026); where the card
differs from the law text the row says what the law reads. Adds the card's s.149(1A) pension rows and the
Batch 49 rows to the rate card page."""
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from . import agent_tools, ai_views, wht_law_audit as W
from .management.commands import seed_wht_2026 as CARD
from .models import WHTRate, WithholdingTaxRate


class CardRatesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        WHTRate.objects.create(uid="236G_fert_atl_2627", section="236G", cat="distribution", name="old", sub="",
                               rate_kind="percentage", filer=0.25, late_filer=0.25, non_filer=1.4,
                               nature="Advance Tax", tax_type="Adjustable", tax_year="2026-2027", is_active=True)
        call_command("seed_wht_calc_2026", stdout=StringIO())

    def rates(self, uid):
        r = WHTRate.objects.get(uid=uid)
        return float(r.filer), float(r.non_filer), r.sub

    def test_153_2_card_rate_with_law_note(self):
        f, nf, sub = self.rates("153_export_svc_2627")
        self.assertEqual((f, nf), (1, 2))
        self.assertIn("1.25%", sub)

    def test_236g_fertilizer_card_rate(self):
        f, nf, sub = self.rates("236G_fert_2627")
        self.assertEqual((f, nf), (0.25, 0.7))
        self.assertIn("BOTH", sub)
        self.assertFalse(WHTRate.objects.get(uid="236G_fert_atl_2627").is_active)     # hidden, not deleted

    def test_pension_slabs(self):
        calc = lambda a, s="filer": agent_tools.calculate_wht("149P_s1_2627", a, s, tax_year="2026-2027")["tax"]
        self.assertEqual(calc(8_000_000), 0)
        self.assertEqual(calc(12_000_000), 100_000)                 # 5% of 2m
        self.assertEqual(calc(12_000_000, "non_filer"), 100_000)    # rule 10(a)

    def test_audit_agrees_with_card(self):
        res = {r["uid"]: r for r in W.audit(WHTRate.objects.filter(
            uid__in=list(W.CARD_OVER) + [x[0] for x in W.B50_ROWS]))}
        for uid, r in res.items():
            self.assertEqual(r["problems"], [], uid)
            self.assertEqual(r["evidence_missing"], [], uid)

    def test_audit_apply_does_not_revert_to_law(self):
        call_command("audit_wht_rates", "--apply", stdout=StringIO())
        self.assertEqual(self.rates("153_export_svc_2627")[:2], (1, 2))


class RateCardPageTests(TestCase):
    def test_page_rows(self):
        call_command("seed_wht_2026", stdout=StringIO())
        q = WithholdingTaxRate.objects.filter(is_active=True)
        self.assertTrue(q.filter(section="Section 231B(2A)", non_filer_rate="Rs 1,200,000").exists())
        self.assertTrue(q.filter(section="Section 152(2A)", description__icontains="other services",
                                 filer_rate="15%").exists())
        self.assertTrue(q.filter(section="Section 149(1A)").count() == 2)
        self.assertTrue(q.filter(section="Section 150", description__icontains="Special Purpose Vehicle").count() == 2)

    def test_rows_unique(self):
        keys = [(r[1], r[2]) for r in CARD._build_rows()]
        self.assertEqual(len(keys), len(set(keys)))


class PromptTests(SimpleTestCase):
    def test_prompt_says_card_rates(self):
        p = ai_views.SYSTEM_PROMPT
        self.assertIn("FBR WHT rate card 2026-27", p)
        self.assertTrue(ai_views.PROMPT_VERSION >= "2026-12-20")
