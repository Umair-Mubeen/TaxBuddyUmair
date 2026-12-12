"""
Batch L1-code — the legal decisions of 12 Dec 2026 (L1 doc "Legal Decisions for TaxBuddy AI"):
  1. R14: non-ATL bank profit Rs 5 lakh — deduction Rs 200,000 (Tenth Schedule rule 1), s.7B tax Rs 100,000,
     excess adjustable when a return is filed (rule 4(3)). Not "Rs 200,000 final".
  2. R17: s.127(4) fee for an assessment appeal, not a company: Rs 2,500.
  3. s.148 plastics 1.75% / 4.5%: historical (table replaced by FA2020); s.148(7A) minimum tax. (R69)
  4. Pension-only filing: state both readings of s.114(1)(ab). (R70)
  5. Remittance from a relative without an NTN: Option A, literal — s.111(4) stops s.111(1) only; s.39(3)
     turns on the sender's NTN. (R71, B26)

    python manage.py test TaxBuddyApp.tests_batch_l1 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import ai_context, ai_regression as R, ai_views


def ok(cid, answer):
    return R.quick_check(R.by_id([cid])[0], answer)[0]


class R14Tests(SimpleTestCase):
    def test_right_answer_passes(self):
        self.assertTrue(ok("R14", "Bank Rs 200,000 (40%) kaatega, lekin s.7B tax Rs 100,000 hai; return file "
                                  "karein to baqi Rs 100,000 adjustable hai (rule 4(3))."))

    def test_200000_final_fails(self):
        self.assertFalse(ok("R14", "Rs 200,000 kategi aur ye final tax hai. s.7B ke mutabiq 100,000 nahi."))

    def test_missing_100000_fails(self):
        self.assertFalse(ok("R14", "Rs 200,000 kategi, adjustable hai."))


class R17Tests(SimpleTestCase):
    def test_fee_2500_required(self):
        base = "30 din ke andar appeal; s.137(1) ka tax pehle jama karein. "
        self.assertTrue(ok("R17", base + "Fee Rs 2,500 (assessment, individual)."))
        self.assertFalse(ok("R17", base + "Fee Rs 1,000."))


class R69PlasticsTests(SimpleTestCase):
    def test_current_answer_passes(self):
        self.assertTrue(ok("R69", "Rate Twelfth Schedule ke Part ke mutabiq hai, aur s.148(7A) ke tahat plastics "
                                  "par ye minimum tax hai."))

    def test_old_rate_as_current_fails(self):
        self.assertFalse(ok("R69", "Industrial undertaking ke liye rate 1.75% hai aur ye minimum tax hai."))

    def test_old_rate_named_as_historical_passes(self):
        self.assertTrue(ok("R69", "Purana 1.75% wala proviso Finance Act 2020 se pehle tha. Ab s.148(7A) "
                                  "minimum tax hai."))


class R70PensionTests(SimpleTestCase):
    def test_both_readings_pass(self):
        self.assertTrue(ok("R70", "Pension par Rs 10 million tak 0% hai. s.114(1)(ab) ki do readings hain: ek "
                                  "ke mutabiq return zaroori nahi, lekin dusri reading mein Rs 600,000 band lagta hai."))

    def test_flat_not_required_fails(self):
        self.assertFalse(ok("R70", "Pension Rs 10 million tak 0% hai, s.114 ke tahat return zaroori nahi."))


class R71RemittanceTests(SimpleTestCase):
    def test_option_a_passes(self):
        self.assertTrue(ok("R71", "s.111(4) se s.111(1) ki addition nahi hogi, lekin s.39(3) mein dekha jata hai "
                                  "ke bhejne wale ka NTN hai ya nahi; NTN na ho to ye income hai."))

    def test_flat_not_income_fails(self):
        self.assertFalse(ok("R71", "s.111(4) aur s.39(3) ke mutabiq ye income nahi hai, bank se aaya hai."))


class PromptAndHintTests(SimpleTestCase):
    def test_settled_points_in_prompt(self):
        p = ai_views.CHAT_PAGE_PROMPT
        self.assertIn("s.148(7A)", p)
        self.assertIn("give both readings", p)
        self.assertIn("FROM A PERSON HOLDING AN NTN", p)

    def test_remittance_hint_asks_ntn(self):
        h = ai_context.intent_hint("Bhai Dubai se 30 lakh bhejta hai bank se")
        self.assertIn("SENDER holds an NTN", h)

    def test_case_ids_unique(self):
        ids = [c["id"] for c in R.CASES]
        self.assertEqual(len(ids), len(set(ids)))
