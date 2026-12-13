"""
Batch 32 — company tax, s.113 minimum tax, s.205 default surcharge, s.182 Table entry 1 (gap P1-05).
Hand-worked from law_texts/ito_2001.txt (ITO as amended by FA2026); see company_tax.py for the text read.

    python manage.py test TaxBuddyApp.tests_batch32 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import agent_tools as A, ai_views, company_tax as C


def run(name, **args):
    return A.run_tool(name, args)


class CompanyTaxTests(SimpleTestCase):
    def test_minimum_tax_applies_and_carries_forward(self):
        # 29% × 10m = 2.9m; 1.25% × 500m = 6.25m -> minimum payable; 3.35m carried forward two years
        r = run("calculate_company_tax", taxable_income=10_000_000, turnover=500_000_000)["result"]
        self.assertEqual(r["tax_on_taxable_income"], 2_900_000)
        self.assertEqual(r["minimum_tax"], 6_250_000)
        self.assertEqual(r["total_tax_liability"], 6_250_000)
        self.assertEqual(r["minimum_tax_carried_forward"], 3_350_000)

    def test_normal_tax_higher(self):
        r = run("calculate_company_tax", taxable_income=100_000_000, turnover=500_000_000)["result"]
        self.assertEqual(r["total_tax_liability"], 29_000_000)
        self.assertFalse(r["minimum_tax_applies"])

    def test_small_company_and_reduced_minimum(self):
        r = run("calculate_company_tax", taxable_income=5_000_000, turnover=100_000_000, company_type="small",
                minimum_category="0.25")["result"]
        self.assertEqual(r["tax_on_taxable_income"], 1_000_000)      # 20%
        self.assertEqual(r["minimum_tax"], 250_000)                  # 0.25%
        self.assertEqual(r["total_tax_liability"], 1_000_000)

    def test_banking_rates_by_year(self):
        self.assertEqual(run("calculate_company_tax", taxable_income=1e9, company_type="banking",
                             turnover=1)["result"]["rate_percent"], 42.0)
        self.assertEqual(run("calculate_company_tax", taxable_income=1e9, company_type="banking", turnover=1,
                             tax_year="2025-2026")["result"]["rate_percent"], 43.0)

    def test_super_tax_whole_income(self):
        r = run("calculate_company_tax", taxable_income=600_000_000, turnover=1)["result"]
        self.assertEqual(r["super_tax"], 48_000_000)                 # 8% × 600m (whole-income reading)
        self.assertEqual(r["total_tax_liability"], 174_000_000 + 48_000_000)

    def test_turnover_missing_is_conditional(self):
        r = run("calculate_company_tax", taxable_income=10_000_000)
        self.assertEqual(r["result"]["status"], "conditional")

    def test_bad_inputs(self):
        self.assertIn("error", run("calculate_company_tax", taxable_income=1, company_type="bank"))
        self.assertIn("error", run("calculate_company_tax", taxable_income=1, minimum_category="1"))


class DefaultSurchargeTests(SimpleTestCase):
    def test_twelve_percent_floor(self):
        r = run("calculate_default_surcharge", amount=1_000_000, due_date="2026-09-30",
                payment_date="2026-12-29")["result"]
        self.assertEqual((r["days"], r["default_surcharge"]), (90, 29_589))   # 1m × 12% × 90/365

    def test_kibor_plus_three_when_higher(self):
        r = run("calculate_default_surcharge", amount=1_000_000, due_date="2026-09-30", payment_date="2026-12-29",
                kibor_percent=11)["result"]
        self.assertEqual((r["rate_percent"], r["default_surcharge"]), (14.0, 34_521))

    def test_kibor_low_keeps_twelve(self):
        r = run("calculate_default_surcharge", amount=1_000_000, due_date="2026-09-30", payment_date="2026-12-29",
                kibor_percent=8)["result"]
        self.assertEqual(r["rate_percent"], 12.0)

    def test_147_stops_at_return_due_date(self):
        r = run("calculate_default_surcharge", amount=1_000_000, due_date="2026-09-25", payment_date="2027-01-31",
                advance_tax_147=True, return_due_date="2026-09-30")["result"]
        self.assertEqual(r["days"], 5)


class LateFilingPenaltyTests(SimpleTestCase):
    def test_minimum_then_reduction(self):
        # 20 days: (a) 10,000, (b) 20,000 -> 20,000; minimum 50,000; filed within a month: −75% = 12,500
        r = run("calculate_late_filing_penalty", tax_payable=500_000, due_date="2026-09-30",
                filing_date="2026-10-20")["result"]
        self.assertEqual((r["penalty_before_reduction"], r["penalty"]), (50_000, 12_500))

    def test_salaried_minimum(self):
        r = run("calculate_late_filing_penalty", tax_payable=50_000, due_date="2026-09-30", filing_date="2026-10-05",
                salary_75_percent=True)["result"]
        self.assertEqual(r["penalty_before_reduction"], 10_000)

    def test_daily_percentage_and_no_reduction(self):
        r = run("calculate_late_filing_penalty", tax_payable=5_000_000, due_date="2026-09-30",
                filing_date="2027-03-30")["result"]
        self.assertEqual(r["penalty"], 905_000)                       # 0.1% × 5m × 181

    def test_cap_200_percent(self):
        r = run("calculate_late_filing_penalty", tax_payable=100_000, due_date="2025-09-30",
                filing_date="2026-12-30")["result"]
        self.assertEqual(r["penalty"], 200_000)                       # 456 days × 1,000 capped at 200%

    def test_preceding_year_tax_used_when_higher(self):
        r = run("calculate_late_filing_penalty", tax_payable=0, preceding_year_tax=5_000_000, due_date="2026-09-30",
                filing_date="2027-03-30")["result"]
        self.assertEqual(r["penalty"], 905_000)

    def test_no_tax_payable_is_conditional(self):
        r = run("calculate_late_filing_penalty", tax_payable=0, due_date="2026-09-30", filing_date="2027-03-30",
                salary_75_percent=True)
        self.assertEqual(r["result"]["status"], "conditional")

    def test_on_time(self):
        self.assertEqual(run("calculate_late_filing_penalty", tax_payable=1, due_date="2026-09-30",
                             filing_date="2026-09-30")["result"]["penalty"], 0)


class WiringTests(SimpleTestCase):
    def test_tools_and_prompt(self):
        names = {t["name"] for t in A.TOOLS}
        for n in C.FUNCTIONS:
            self.assertIn(n, names)
        self.assertIn("calculate_company_tax", ai_views.CHAT_PAGE_PROMPT)
        self.assertIn("calculate_late_filing_penalty", ai_views.CHAT_PAGE_PROMPT)
