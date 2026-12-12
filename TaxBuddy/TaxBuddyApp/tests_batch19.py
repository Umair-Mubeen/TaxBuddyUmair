"""
Batch 19 — rent in the whole-year tax profile; no income input dropped silently.

Expected figures worked out by hand from the law text (ITO as amended by FA2026):
  * s.15(6) (separate rental rate) omitted by FA2021: rent is normal-regime income.
  * s.15A(1)(a): repairs allowance = one-fifth of the gross rent.
  * s.155(2) (deduction final) omitted by FA2010: the s.155 deduction is adjustable.
  * TY2027 clause (1) (non-salaried): 1.6m-3.2m → Rs 170,000 + 30% above Rs 1.6m.
  * TY2027 clause (2) (salaried): 4.1m-... → Rs 541,000 + 29% above Rs 4.1m.

    python manage.py test TaxBuddyApp.tests_batch19 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase, TestCase

from . import ai_cards, ai_facts, tax_profile as P
from . import tax_rates_verified as V

SL27 = {"salary": V.SALARY["2026-2027"][0], "business": V.BUSINESS["2026-2027"][0]}
TY = "2026-2027"


def profile(**kw):
    return P.compute_tax_profile(**{"tax_year": TY, "slabs": SL27, **kw})


class RentInProfileTests(SimpleTestCase):
    def test_rent_only_one_fifth_repairs_normal_rates(self):
        # R01: rent 3,000,000 − 600,000 = 2,400,000; 170,000 + 30% × 800,000 = 410,000
        r = profile(rental_income=3_000_000, tax_deducted_rent=0)
        self.assertEqual(r["result"]["normal_taxable_income"], 2_400_000)
        self.assertEqual(r["result"]["total_tax_liability"], 410_000)
        self.assertEqual(r["result"]["liability_status"], "exact")
        self.assertIn("s.15A", r["law"])

    def test_salary_plus_rent_salaried_rates(self):
        # R04: 4,000,000 + 480,000 = 4,480,000; salary 89% → salaried: 541,000 + 29% × 380,000 = 651,200
        r = profile(salary_income=4_000_000, rental_income=600_000)
        self.assertEqual(r["result"]["normal_taxable_income"], 4_480_000)
        self.assertEqual(r["result"]["rates_used"], "salary")
        self.assertEqual(r["result"]["total_tax_liability"], 651_200)

    def test_other_s15a_deductions(self):
        # 3,000,000 − 600,000 − 100,000 = 2,300,000; 170,000 + 30% × 700,000 = 380,000
        r = profile(rental_income=3_000_000, property_expenses=100_000, tax_deducted_rent=0)
        self.assertEqual(r["result"]["total_tax_liability"], 380_000)

    def test_s155_deduction_is_adjustable(self):
        r = profile(rental_income=3_000_000, tax_deducted_rent=100_000)
        self.assertEqual(r["result"]["adjustable_credits"], 100_000)
        self.assertEqual(r["result"]["remaining_payable"], 310_000)
        self.assertEqual(r["result"]["total_tax_liability"], 410_000)   # liability never includes credits

    def test_rent_deduction_unknown_keeps_liability_exact(self):
        r = profile(rental_income=3_000_000)
        self.assertEqual(r["result"]["liability_status"], "exact")
        self.assertEqual(r["result"]["payable_status"], "undetermined")
        self.assertTrue(any("s.155" in m for m in r["missing_for_balance"]))


class NoSilentDropTests(SimpleTestCase):
    def test_unknown_income_is_warned_and_conditional(self):
        # Batch 31: dividends are now a head of the profile; agricultural income is still unknown to it
        r = profile(salary_income=2_400_000, agricultural_income=500_000)
        self.assertEqual(r["result"]["normal_tax"], 156_000)          # unchanged: 116,000 + 20% × 200,000
        self.assertEqual(r["result"]["liability_status"], "conditional")
        self.assertIn("agricultural_income", r["unrecognised_inputs"])
        self.assertTrue(r["warnings"] and "NOT INCLUDED" in r["warnings"][0])
        self.assertTrue(any("agricultural_income" in m for m in r["missing"]))

    def test_zero_or_empty_unknown_is_not_warned(self):
        r = profile(salary_income=2_400_000, dividend_income=0, note="")
        self.assertNotIn("unrecognised_inputs", r)
        self.assertEqual(r["result"]["liability_status"], "exact")

    def test_card_says_income_left_out(self):
        r = profile(salary_income=2_400_000, agricultural_income=500_000)
        card = ai_cards.profile_card("calculate_tax_profile", {}, r, "en")
        self.assertTrue(card["conditional"])
        self.assertIn("NOT included", card["nature"]["why"])


class FactsPathTests(TestCase):
    """The chat-facts path used by the AI: rent reaches the calculator; unhandled income warns."""

    def setUp(self):
        ai_facts.begin(None)

    def test_rental_income_fact_is_used(self):
        res = ai_facts.calculate_tax_profile(tax_year=TY, salary_income=4_000_000, rental_income=600_000)
        self.assertEqual(res["result"]["total_tax_liability"], 651_200)
        self.assertEqual(res["facts_used"]["rental_income"], 600_000)

    def test_saved_other_income_is_included(self):
        # Batch 31: other_income is a head now — 2,700,000 normal income, salary 88.9% -> salaried rates:
        # 116,000 + 20% × 500,000 = 216,000
        ai_facts.update_case_facts(set={"other_income": 300_000})
        res = ai_facts.calculate_tax_profile(tax_year=TY, salary_income=2_400_000)
        self.assertNotIn("other_income", res.get("unrecognised_inputs", {}))
        self.assertEqual(res["result"]["normal_tax"], 216_000)

    def test_unknown_argument_is_warned_not_dropped(self):
        res = ai_facts.calculate_tax_profile(tax_year=TY, salary_income=2_400_000, agricultural_income=1_000_000)
        self.assertIn("agricultural_income", res.get("unrecognised_inputs", {}))
