"""Batch 53 — R68: s.155 rent for an individual / AOP landlord not on the ATL. Tenth Schedule rule 1 doubles
every slab rate, so the fixed part doubles too: rent Rs 3,000,000 -> Rs 810,000 (not Rs 655,000)."""
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from . import agent_tools, ai_views
from .tests_ai_evidence import evaluate


class RentNonAtlTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_wht_calc_2026", stdout=StringIO())

    def tax(self, amount, status):
        return agent_tools.calculate_wht("155_s4_2627", amount, status, tax_year="2026-2027")

    def test_atl_and_non_atl(self):
        self.assertEqual(self.tax(3_000_000, "filer")["tax"], 405_000)
        self.assertEqual(self.tax(3_000_000, "non_filer")["tax"], 810_000)

    def test_middle_slab_non_atl_doubles_base(self):
        self.assertEqual(self.tax(1_000_000, "non_filer")["tax"], 2 * (15_000 + 40_000))

    def test_answer_with_calculator_is_not_failed(self):
        res = self.tax(3_000_000, "non_filer")
        v = evaluate([("calculate_wht", {"uid": "155_s4_2627", "amount": 3_000_000, "status": "non_filer"}, res)],
                     "Landlord not on the ATL: tax under s.155 on rent of Rs 3,000,000 is Rs 810,000 "
                     "(Rs 310,000 + 50% of Rs 1,000,000), adjustable.")
        self.assertNotEqual(v["dimensions"]["calculation"]["status"], "fail")
        self.assertNotEqual(v["status"], "not_verified")


class PromptTests(SimpleTestCase):
    def test_prompt_rule(self):
        p = ai_views.SYSTEM_PROMPT
        self.assertIn("Rs 810,000", p)
        self.assertIn("whole slab tax is doubled", p)
        self.assertNotIn("doubled off the ATL", p)
