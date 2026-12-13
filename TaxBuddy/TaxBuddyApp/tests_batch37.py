"""
Batch 37 — sales tax calculators (Sales Tax Act 1990, law_texts/sta_1990.txt; see st_engine.py for the text read):
  calculate_sales_tax           s.3(1) 18% and s.3(1A) further tax 4% on the s.2(46) value
  calculate_sales_tax_penalty   s.33 Table (serials 1-10, 12, 14-17, 19; serial 21 doubles)
  calculate_st_default_surcharge s.34(1)(a) 12% or KIBOR + 3% p.a.; s.34(1)(c) fraud 2% per month; s.34(2) period

    python manage.py test TaxBuddyApp.tests_batch37 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import agent_tools as A, ai_capabilities, ai_regression as R, ai_views, law_search as L


def run(name, **kw):
    return A.run_tool(name, kw)


class LawTextTests(SimpleTestCase):
    """The figures coded here are still the ones in the bundled law text."""
    def test_s3_rates(self):
        t = " ".join(L._full_text("sta", "3")[1].split())
        self.assertIn("at the rate of [eighteen] per cent of the value", t)
        self.assertIn("further tax at the rate of [four] percent of the value", t)

    def test_s34_rates(self):
        t = " ".join(L._full_text("sta", "34")[1].split())
        self.assertIn("twelve percent per annum or KIBOR plus three percent per annum, whichever is higher", t)
        self.assertIn("two per cent per month", t)
        self.assertIn("from the 16th day of a month", t)

    def test_s33_serials(self):
        t = " ".join(L._full_text("sta", "33")[1].split())
        self.assertIn("penalty of [two] [thousand] rupees for each day of default", t)
        self.assertIn("penalty of five [thousand] rupees for each day of default", t)
        self.assertIn("Such person shall pay twice the", t)


class SalesTaxTests(SimpleTestCase):
    def test_standard(self):
        r = run("calculate_sales_tax", value=1_000_000)["result"]
        self.assertEqual((r["sales_tax"], r["further_tax"], r["invoice_total"]), (180_000, 0, 1_180_000))

    def test_further_tax_inclusive(self):
        r = run("calculate_sales_tax", value=1_220_000, buyer_registered_active=False, value_includes_tax=True)["result"]
        self.assertEqual((r["value_excluding_tax"], r["sales_tax"], r["further_tax"]), (1_000_000, 180_000, 40_000))

    def test_excluded_and_zero(self):
        self.assertEqual(run("calculate_sales_tax", value=100, buyer_registered_active=False,
                             further_tax_excluded=True)["result"]["further_tax"], 0)
        self.assertEqual(run("calculate_sales_tax", value=100, rate_percent=0,
                             buyer_registered_active=False)["result"]["total_tax"], 0)

    def test_source_is_sta(self):
        self.assertEqual(run("calculate_sales_tax", value=1)["source_version"]["law"], L.BOOKS["sta"][1])


class PenaltyTests(SimpleTestCase):
    def pen(self, **kw):
        return run("calculate_sales_tax_penalty", **kw)["result"]["penalty"]

    def test_late_return(self):
        self.assertEqual(self.pen(serial="1"), 50_000)
        self.assertEqual(self.pen(serial="1", days_late=7), 14_000)
        self.assertEqual(self.pen(serial="1", days_late=11), 50_000)
        self.assertEqual(self.pen(serial="1", tax_involved=10_000_000), 50_000)

    def test_late_payment(self):
        self.assertEqual(self.pen(serial="5", tax_involved=300_000), 50_000)
        self.assertEqual(self.pen(serial="5", tax_involved=2_000_000), 100_000)
        self.assertEqual(self.pen(serial="5", tax_involved=300_000, days_late=7), 35_000)
        self.assertEqual(self.pen(serial="5", tax_involved=2_000_000, first_miscalculation_in_year=True), 0)
        self.assertIn("Special Judge", " ".join(run("calculate_sales_tax_penalty", serial="5")["notes"]))

    def test_higher_of(self):
        self.assertEqual(self.pen(serial="3", tax_involved=1_000_000), 100_000)
        self.assertEqual(self.pen(serial="12", tax_involved=10_000), 25_000)
        self.assertEqual(self.pen(serial="S.No. 2", tax_involved=100_000, repeat=True), 50_000)

    def test_record_notices(self):
        self.assertEqual([self.pen(serial="9", notice_number=n) for n in (1, 2, 3)], [5_000, 10_000, 50_000])
        self.assertIn("error", run("calculate_sales_tax_penalty", serial="9"))

    def test_unsupported(self):
        self.assertIn("error", run("calculate_sales_tax_penalty", serial="13"))


class SurchargeTests(SimpleTestCase):
    def test_unpaid_tax(self):
        r = run("calculate_st_default_surcharge", amount=1_000_000, tax_period="2026-07", payment_date="2026-09-15")
        self.assertEqual((r["result"]["days"], r["result"]["default_surcharge"]), (30, 9_863))

    def test_kibor(self):
        r = run("calculate_st_default_surcharge", amount=1_000_000, tax_period="2026-12", payment_date="2027-01-17",
                kibor_percent=11)["result"]
        self.assertEqual((r["rate_percent"], r["days"]), (14.0, 1))

    def test_fraud_and_credit(self):
        r = run("calculate_st_default_surcharge", amount=1_000_000, start_date="2026-08-16",
                payment_date="2026-09-15", tax_fraud=True, inadmissible_credit=True)
        self.assertEqual(r["result"]["default_surcharge"], 19_726)
        self.assertIn("s.34(2)(a)", r["working"][0])

    def test_needs_period(self):
        self.assertIn("error", run("calculate_st_default_surcharge", amount=1, payment_date="2026-09-15"))
        self.assertIn("error", run("calculate_st_default_surcharge", amount=1, payment_date="2026-09-15",
                                   tax_period="2026-13"))


class WiringTests(SimpleTestCase):
    def test_registered(self):
        names = {t["name"] for t in A.TOOLS}
        for n in ("calculate_sales_tax", "calculate_sales_tax_penalty", "calculate_st_default_surcharge"):
            self.assertIn(n, names)
            self.assertIn(n, ai_capabilities.TOOLS)
            self.assertIn(n, ai_views.CHAT_PAGE_PROMPT)

    def test_r77(self):
        case = R.by_id(["R77"])[0]
        self.assertTrue(R.quick_check(case, "s.33 serial 1: Rs 14,000; serial 5: Rs 35,000; aur s.34 default surcharge.")[0])
