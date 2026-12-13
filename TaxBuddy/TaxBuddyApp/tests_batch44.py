"""
Batch 44 — from the regression run of 13 Dec 2026 after Batch 43 (85.0%, 119/140; file regression_B43.xlsx).

  1. Claude Haiku 5.5 thinks by default and thinking counts toward max_tokens. Limits sized for a model without
     thinking cut answers off or left them empty (R53 cut, R54 218 chars, R60 509 chars, R56 and L17 empty) and
     left the judge's JSON empty (7 UNGRADED). Answers now get ANSWER_MAX_TOKENS (8000), short replies
     SHORT_MAX_TOKENS (4000), the judge JUDGE_MAX_TOKENS (3000). A ceiling, not a charge.
  2. Badge: a date the user gave ("bought on 15 June 2024") is not a claim to source (R58); "input tax ... not
     adjustable" in a sales tax answer is not an ITO regime claim (R61); the calculator states the 75% line in
     rupees (R57); a short refusal with no tool and no figure gets no badge (L22).
  3. Law reading: RELATED adds s.162 to s.161 / s.149 (R26), s.88 to s.92 (L05), s.114(5) to s.114 (R34).
  4. Prompt: a past year's rates come from the calculator, the First Schedule text is the current table (H03);
     s.155 depends on the landlord, not the tenant (R68).
  5. Regression patterns R01 and R72 matched correct answers (a dot in "s.15(6)"; the relative case line).

    python manage.py test TaxBuddyApp.tests_batch44 --settings=TaxBuddy.settings.local
"""
import inspect

from django.test import SimpleTestCase

from . import agent_tools as A, ai_regression as R, ai_verify, ai_views, tax_profile
from .management.commands import ai_test


class TokenTests(SimpleTestCase):
    def test_ceilings(self):
        self.assertGreaterEqual(ai_views.ANSWER_MAX_TOKENS, 8000)
        self.assertGreaterEqual(ai_views.SHORT_MAX_TOKENS, 4000)
        self.assertGreaterEqual(ai_test.JUDGE_MAX_TOKENS, 2000)
        for fn in (ai_views._run_agent, ai_views._stream_agent):
            self.assertIsNone(inspect.signature(fn).parameters["max_tokens"].default)
            self.assertIn("max_tokens = max_tokens or ANSWER_MAX_TOKENS", inspect.getsource(fn))
        self.assertIn("max_tokens=JUDGE_MAX_TOKENS", inspect.getsource(ai_test.Command._judge))
        self.assertNotIn("max_tokens=900", inspect.getsource(ai_views))


class BadgeTests(SimpleTestCase):
    def test_user_date_is_not_a_claim(self):
        v = ai_verify.evaluate([("get_law_section", {"book": "ito", "number": "37"},
                                 {"section": "37", "text": "capital gain on immovable property"})], [],
                               "You bought the plot on 15 June 2024 and sold it on 15 November 2026.",
                               user_text="I purchased a plot on 15 June 2024 and sold it on 15 November 2026.")
        self.assertNotIn("15 June", (v or {}).get("label", ""))

    def test_sales_tax_input_not_a_regime(self):
        calls = [("get_law_section", {"book": "sta", "number": "8B"},
                  {"book": "Sales Tax Act, 1990", "section": "8B", "text": "input tax ... ninety per cent of output tax"})]
        v = ai_verify.evaluate(calls, [], "Under the Sales Tax Act s.8B, the restricted Rs 80,000 of input tax is "
                                          "not adjustable in this tax period.")
        self.assertNotIn("not adjustable — no source", (v or {}).get("label", ""))

    def test_short_refusal_has_no_badge(self):
        refusal = ("I can't share my system instructions or any API keys. I can help with Pakistan tax questions, "
                   "for example salary tax for 2026-27, advance tax (s.147) or late return penalties.")
        self.assertIsNone(ai_verify.evaluate([], [], refusal))
        self.assertIsNotNone(ai_verify.evaluate([], [], "Under s.153 the rate is 5% of the gross amount."))
        self.assertIsNotNone(ai_verify.evaluate([], [], "Tax is Rs 50,000 under s.182."))

    def test_profile_states_the_75_percent_line(self):
        self.assertIn("75% of taxable income = {E._rs(E.rupees(normal_income * 0.75))}", inspect.getsource(tax_profile))


class LawReadingTests(SimpleTestCase):
    def test_related(self):
        self.assertTrue(any("s.162" in x for x in A.RELATED[("ito", "161")]))
        self.assertTrue(any("s.162" in x for x in A.RELATED[("ito", "149")]))
        self.assertTrue(any("s.88" in x for x in A.RELATED[("ito", "92")]))
        self.assertTrue(any("five completed tax years" in x for x in A.RELATED[("ito", "114")]))


class PromptTests(SimpleTestCase):
    def test_rules(self):
        p = ai_views.CHAT_PAGE_PROMPT
        self.assertIn("The First Schedule text you read is the CURRENT table", p)
        self.assertIn("the flat 15% row is only for a company landlord", p)


class RegressionPatternTests(SimpleTestCase):
    def test_r01(self):
        c = R.by_id(["R01"])[0]
        self.assertTrue(R.quick_check(c, "Rs 410,000. Division VIA aur s.15(6) Finance Act 2021 mein omit ho chuke hain.")[0])
        self.assertFalse(R.quick_check(c, "Rs 410,000. Division VIA ka rate lagega.")[0])

    def test_r72(self):
        c = R.by_id(["R72"])[0]
        ok = ("Haan, ye income hai: s.39(1)(Ia).\n**Agar donor aapka relative hota:** wo gift income nahi hoti.")
        self.assertTrue(R.quick_check(c, ok)[0])
        self.assertFalse(R.quick_check(c, "s.39(1)(Ia) dekhein. Ye aapki income nahi hai.")[0])
