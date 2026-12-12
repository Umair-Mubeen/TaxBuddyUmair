"""
Batch 31 — the tax profile covers the examiner's heads (gap P1-04). Hand-worked from the ITO (FA2026):
  * Other sources (s.39): with the normal income at the Division I rates.
  * Dividends: s.5(1)-(2) tax on the gross dividend at Division III of Part I (15% general, clause (b));
    s.8(1) makes it final; the non-ATL excess deducted under the Tenth Schedule is adjustable (s.169(4)).
  * Capital gains: a separate block (s.37(1A) / s.37A) — the tax comes from the CGT calculators.
  * s.4C(2)(i): dividends and capital gains count as income for super tax.
TY2027 slabs: salaried 2.2m-3.2m 116,000 + 20%; 3.2m-4.1m 316,000 + 25%. Non-salaried 600k-1.2m 15%;
1.6m-3.2m 170,000 + 30%.

    python manage.py test TaxBuddyApp.tests_batch31 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import ai_cards, tax_engine as E, tax_profile as P
from . import tax_rates_verified as V

SL27 = {"salary": V.SALARY["2026-2027"][0], "business": V.BUSINESS["2026-2027"][0]}


def profile(**kw):
    return P.compute_tax_profile(**{"tax_year": "2026-2027", "slabs": SL27, **kw})


def res(**kw):
    return profile(**kw)["result"]


class OtherSourcesTests(SimpleTestCase):
    def test_salary_plus_other_sources(self):
        # 3,500,000; salary 85.7% -> salaried: 316,000 + 25% × 300,000 = 391,000
        r = res(salary_income=3_000_000, other_income=500_000)
        self.assertEqual(r["normal_taxable_income"], 3_500_000)
        self.assertEqual(r["normal_tax"], 391_000)
        self.assertEqual(r["income_composition"], "mixed")

    def test_other_sources_only(self):
        # non-salaried: 15% × (900,000 − 600,000) = 45,000
        r = res(other_income=900_000)
        self.assertEqual(r["total_tax_liability"], 45_000)
        self.assertEqual(r["income_composition"], "other_sources")


class DividendTests(SimpleTestCase):
    def test_dividend_final_15(self):
        r = res(dividend_income=1_000_000, tax_deducted_dividend=150_000, on_atl=True)
        self.assertEqual(r["dividend_tax"], 150_000)
        self.assertEqual(r["normal_taxable_income"], 0)              # final: not in taxable income
        self.assertEqual(r["total_tax_liability"], 150_000)
        self.assertEqual(r["balance_payable"], 0)

    def test_non_atl_excess_is_adjustable(self):
        r = res(dividend_income=1_000_000, tax_deducted_dividend=300_000, on_atl=False)
        self.assertEqual(r["dividend_tax"], 150_000)
        self.assertEqual(r["refundable"], 150_000)

    def test_salary_plus_dividend_keeps_salaried_rates(self):
        # dividend is outside the slabs: 236,000 + 30,000 = 266,000
        r = res(salary_income=2_800_000, tax_deducted_salary=236_000, dividend_income=200_000,
                tax_deducted_dividend=30_000)
        self.assertEqual(r["rates_used"], "salary")
        self.assertEqual(r["income_composition"], "salary")
        self.assertEqual(r["total_tax_liability"], 266_000)
        self.assertEqual(r["balance_payable"], 0)

    def test_other_division_rate(self):
        self.assertEqual(res(dividend_income=1_000_000, dividend_rate=7.5)["dividend_tax"], 75_000)

    def test_bad_rate_refused(self):
        with self.assertRaises(E.EngineError):
            profile(dividend_income=1_000_000, dividend_rate=12)

    def test_default_rate_is_an_assumption(self):
        self.assertTrue(any("15%" in a for a in profile(dividend_income=10_000)["assumptions"]))

    def test_dividend_card_label(self):
        self.assertIn("Dividend", ai_cards.income_label(res(dividend_income=1_000_000), "en")[1])


class CapitalGainsTests(SimpleTestCase):
    def test_gain_with_tax_is_a_separate_block(self):
        r = res(business_profit=2_800_000, capital_gain=1_000_000, capital_gains_tax=150_000)
        self.assertEqual(r["normal_tax"], 530_000)
        self.assertEqual(r["capital_gains_tax"], 150_000)
        self.assertEqual(r["total_tax_liability"], 680_000)
        self.assertEqual(r["income_composition"], "business")

    def test_gain_without_tax_is_conditional(self):
        p = profile(business_profit=2_800_000, capital_gain=1_000_000)
        self.assertEqual(p["result"]["liability_status"], "conditional")
        self.assertTrue(any("calculate_cgt" in m for m in p["missing"]))


class SuperTaxTests(SimpleTestCase):
    def test_dividends_count_for_4c(self):
        # s.4C(2)(i): 600m dividends -> 8% × 600m = 48m super tax, plus 15% dividend tax 90m
        r = res(dividend_income=600_000_000, tax_deducted_dividend=90_000_000)
        self.assertEqual(r["super_tax"], 48_000_000)
        self.assertEqual(r["total_tax_liability"], 138_000_000)
