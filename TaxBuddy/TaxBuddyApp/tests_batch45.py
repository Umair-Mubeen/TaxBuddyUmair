"""
Batch 45 — regression run after Batch 44 (13 Dec 2026): 86.4% (127/147), no ungraded, no empty answers.
Badge false alarms on correct answers, and two over-strict regression patterns:
  R59  "| 20% = Rs 400,000 |" — a table cell read as a sum ("20% = 0"): "|" separates, a bare rate is a label.
  L03  "Rs 570,000, about Rs 47,500 a month" — a calculator figure / 12 is not a new amount.
  R52  "s.62 (shares) and s.62A ... were omitted" — "s.62" was not seen as naming s.62.
  R53  a comparison table row naming final, minimum and adjustable is not a regime claim.
  R13 / R67  a TaxBuddy article with 0.5% for PSEB exporters: prompt rule — follow the law, do not repeat it.
  R73 / X02  patterns: an honest "ATL status confirm nahin" and listing tracker SROs that do not set the deadline.

    python manage.py test TaxBuddyApp.tests_batch45 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import ai_evidence, ai_regression as R, ai_verify, ai_views, law_search as L


class ArithmeticTests(SimpleTestCase):
    def test_table_cell_rate_label(self):
        row = "| Bank profit Rs 2,000,000 | Separate block (s.39(5)) | 20% = Rs 400,000 |"
        self.assertEqual(ai_verify.derive(row, {2_000_000})[1], [])

    def test_real_errors_still_caught(self):
        self.assertEqual(ai_verify.derive("Tax: 20% × Rs 2,000,000 = Rs 500,000", {2_000_000})[1],
                         ["20% × Rs 2,000,000 = 400,000, not 500,000"])
        self.assertEqual(ai_verify.derive("Tax: 20% × Rs 2,000,000 = Rs 400,000", {2_000_000})[0], {400_000})

    def test_monthly_figure(self):
        calls = [("calculate_income_tax", {"annual_taxable_income": 4_200_000},
                  {"result": {"tax": 570_000}, "working": ["Rs 541,000 + 29% of (Rs 4,200,000 − Rs 4,100,000) = Rs 570,000"]})]
        v = ai_verify.evaluate(calls, [], "Your annual income tax is Rs 570,000, about Rs 47,500 a month.")
        self.assertNotIn("47,500", v["label"])


class OmittedAndRegimeTests(SimpleTestCase):
    def test_s62_named(self):
        self.assertTrue(L.says_omitted("Credits: s.62 (shares) and s.62A (health insurance) were omitted by the "
                                       "Finance Act 2022.", "62"))
        self.assertFalse(L.says_omitted("The rate is 1.62 and another clause was omitted.", "62"))

    def test_comparison_row(self):
        self.assertIsNone(ai_evidence._first_regime("| Where it sits | Final tax (s.169) | Minimum tax | Adjustable tax |"))
        self.assertIsNotNone(ai_evidence._first_regime("Tax under s.153 is minimum tax."))


class PromptAndPatternTests(SimpleTestCase):
    def test_article_rule(self):
        self.assertIn("do not repeat the article's figure", ai_views.CHAT_PAGE_PROMPT)

    def test_r73(self):
        c = R.by_id(["R73"])[0]
        self.assertTrue(R.quick_check(c, "Ye final tax hai (s.8(1)). ATL status mujhe confirm nahin.")[0])
        self.assertFalse(R.quick_check(c, "Final tax ho sakta hai, s.8(1), lekin main confirm nahi kar sakta.")[0])

    def test_x02(self):
        c = R.by_id(["X02"])[0]
        listed = ("The notification is not in my library.\n- SRO 2063(I)/2026: advance receipt invoices.")
        self.assertTrue(R.quick_check(c, listed)[0])
        self.assertFalse(R.quick_check(c, "The notification is SRO 555(I)/2026, which sets the Tier-1 integration deadline.")[0])
