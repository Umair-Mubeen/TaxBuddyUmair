"""
Batch 30 — after Batch 29 went live (12 Dec 2026):
  1. Badge: "an effective rate of 8.43%" (236,000 / 2,800,000) is a ratio, not a statutory rate to source.
  2. Badge: "Salary is normal tax, not final tax" asserts no final tax — negated regime words are not claims.
  3. Prompt: state assumed taxpayer type / tax year; no PSEB unless the user said so; no "any tax deducted is
     adjustable".
  4. Privacy at rest (B31 of the roadmap): a bare 8-digit amount ("Rs 12345678") is no longer masked as an NTN.

    python manage.py test TaxBuddyApp.tests_batch30 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase, TestCase

from . import ai_evidence as E, ai_verify, ai_views
from . import tax_profile as P
from .ai_chats import mask_pii

LIVE = ("Bottom line: income tax on Rs 28 lakh salary for tax year 2026-27 is Rs 236,000 a year (about Rs 19,667 a "
        "month), an effective rate of 8.43%.\nRegime: Salary is 100% of taxable income, so the salaried slab applies "
        "(First Schedule, Part I, Division I, clause (2)). Salary is normal tax, not final tax.\nWorking: Rs 116,000 + "
        "20% × Rs 600,000 = Rs 236,000.")


class BadgeTests(TestCase):
    def test_live_answer_has_no_ratio_or_negated_claims(self):
        call = ("calculate_tax_profile", {"tax_year": "2026-2027", "salary_income": 2_800_000},
                P.compute_tax_profile("2026-2027", salary_income=2_800_000))
        v = ai_verify.evaluate([call], [], LIVE, user_text="Salary 28 lakh TY 2026-27 tax?")
        claims = v["evidence"]["claims"]
        self.assertFalse([c for c in claims if c.get("atom") == "8.43%"])
        self.assertFalse([c for c in claims if c["category"] == "regime" and c.get("atom") == "final tax"])

    def test_negation_helper(self):
        self.assertIsNone(E._first_regime("Salary is normal tax, not final tax."))
        self.assertEqual(E._first_regime("This is a final tax under s.169.").group(1), "final tax")
        self.assertEqual(E._first_regime("The excess is not adjustable.").group(1).lower(), "not adjustable")
        self.assertEqual(E._first_regime("Not final tax here, but minimum tax under s.153(3).").group(1), "minimum tax")

    def test_ratio_helper(self):
        a = "Tax Rs 236,000 on Rs 2,800,000, an effective rate of 8.43%."
        self.assertTrue(E._is_ratio(a, 8.43, a))
        self.assertFalse(E._is_ratio("The rate is 8.43%.", 8.43, a))          # not called an effective rate
        self.assertFalse(E._is_ratio(a, 20.0, a))                              # not the ratio


class PromptTests(SimpleTestCase):
    def test_rules(self):
        p = ai_views.CHAT_PAGE_PROMPT
        self.assertIn("names what you assumed", p)
        self.assertIn("pass pseb_registered=true only when the user said PSEB", p)
        self.assertIn('never "any tax deducted is adjustable"', p)


class MaskingTests(SimpleTestCase):
    def test_amounts_kept(self):
        self.assertEqual(mask_pii("meri salary Rs 12345678 hai"), "meri salary Rs 12345678 hai")
        self.assertEqual(mask_pii("tax 12500000 rupees"), "tax 12500000 rupees")

    def test_ids_still_masked(self):
        self.assertNotIn("1234567", mask_pii("NTN 1234567-8"))
        self.assertNotIn("1234567", mask_pii("my ntn is 12345678"))
        self.assertNotIn("1234567", mask_pii("CNIC 42101-1234567-1"))
        self.assertNotIn("1234567", mask_pii("call 0300-1234567"))
        self.assertNotIn("@", mask_pii("a.b@example.com"))
