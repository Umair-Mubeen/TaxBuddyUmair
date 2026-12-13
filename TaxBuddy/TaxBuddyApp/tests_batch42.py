"""
Batch 42 — income tax penalties of the s.182 Table other than entry 1 (calculate_income_tax_penalty).
Figures read from law_texts (ITO as amended up to 30 June 2026); see company_tax.IT_PENALTIES.

    python manage.py test TaxBuddyApp.tests_batch42 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import agent_tools as A, ai_capabilities, ai_regression as R, ai_views, law_search as L


def pen(**kw):
    return A.run_tool("calculate_income_tax_penalty", kw)


class LawTextTests(SimpleTestCase):
    def setUp(self):
        self.t = " ".join(L._full_text("ito", "182")[1].split())

    def test_figures_still_in_the_law(self):
        for words in ("taxable income per week or Rs.11[100,000]", "of Rs.2500 for each day of default",
                      "penalty of 2 percent of", "For the second default an additional penalty of 25%",
                      "penalty of [thirty] thousand", "penalty of [forty] thousand", "penalty of five percent of",
                      "minimum penalty shall be Rs.10,000 in case of an individual and Rs.50,000 in all other cases"):
            self.assertIn(words, self.t, words)


class PenaltyTests(SimpleTestCase):
    def p(self, **kw):
        return pen(**kw)["result"]["penalty"]

    def test_statements(self):
        self.assertEqual(self.p(entry="1A", days_late=3), 10_000)
        self.assertEqual(self.p(entry="1A", days_late=20), 50_000)
        self.assertEqual(self.p(entry="1A", days_late=200), 500_000)
        self.assertEqual(self.p(entry="1A", days_late=20, tax_paid_in_time=True), 50_000)
        self.assertEqual(self.p(entry="1AA", amount=5_000_000, days_late=30), 100_000)
        self.assertEqual(self.p(entry="1AA", amount=50_000_000, weeks_late=4), 200_000)
        self.assertEqual(self.p(entry="IAAA", amount=10_000_000, years=2), 400_000)

    def test_117_return(self):
        self.assertEqual(self.p(entry="1B", amount=200_000, days_late=5), 10_000)
        self.assertEqual(self.p(entry="1B", amount=200_000, days_late=5, individual=False), 50_000)
        self.assertEqual(self.p(entry="1B", amount=50_000_000, days_late=5), 250_000)

    def test_late_payment(self):
        self.assertEqual(self.p(entry="5", amount=1_000_000), 50_000)
        self.assertEqual(self.p(entry="5", amount=1_000_000, default_number=2), 300_000)
        self.assertEqual(self.p(entry="5", amount=1_000_000, default_number=3), 550_000)
        self.assertEqual(self.p(entry="5", amount=1_000_000, paid_under_129_order=True), 25_000)

    def test_higher_of(self):
        self.assertEqual(self.p(entry="2", amount=100_000), 5_000)
        self.assertEqual(self.p(entry="6", amount=2_000_000), 60_000)
        self.assertEqual(self.p(entry="Entry 7", amount=1_000_000), 50_000)
        self.assertEqual(self.p(entry="10", amount=300_000), 500_000)
        self.assertEqual(self.p(entry="12", amount=2_000_000), 2_000_000)
        self.assertEqual(self.p(entry="15", amount=100_000), 40_000)
        self.assertEqual(self.p(entry="35", amount=10_000_000), 1_000_000)

    def test_fixed_and_notices(self):
        self.assertEqual([self.p(entry="8", notice_number=n) for n in (1, 2, 3)], [100_000, 200_000, 300_000])
        self.assertEqual([self.p(entry="9", default_number=n) for n in (1, 2)], [25_000, 50_000])
        self.assertEqual(self.p(entry="3"), 10_000)
        self.assertEqual(self.p(entry="17", days_late=5), 25_000)
        self.assertEqual(self.p(entry="21", amount=20_000_000), 1_000_000)
        self.assertEqual(self.p(entry="36", amount=75_000), 75_000)

    def test_routing_and_unsupported(self):
        self.assertIn("calculate_late_filing_penalty", pen(entry="1")["error"])
        self.assertIn("error", pen(entry="2A"))
        self.assertIn("error", pen(entry="8"))
        self.assertIn("s.182(2)", " ".join(pen(entry="3")["notes"]))


class WiringTests(SimpleTestCase):
    def test_registered(self):
        self.assertIn("calculate_income_tax_penalty", {t["name"] for t in A.TOOLS})
        self.assertIn("calculate_income_tax_penalty", ai_capabilities.TOOLS)
        self.assertIn("calculate_income_tax_penalty", ai_views.CHAT_PAGE_PROMPT)

    def test_r78(self):
        case = R.by_id(["R78"])[0]
        self.assertTrue(R.quick_check(case, "s.182 entry 1AA: Rs 100,000 penalty.")[0])
