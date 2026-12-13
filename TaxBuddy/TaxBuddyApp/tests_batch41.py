"""
Batch 41 — two small things seen in live answers (13 Dec 2026):
  1. Q21: the assistant said it could not read Tenth Schedule rule 10. get_law_schedule(schedule="Tenth",
     clause="10") returned "not found" — the Tenth Schedule is numbered rules ("10. The provisions of this
     Schedule shall not apply ..."), not clauses. A plain rule number now returns that whole rule.
  2. "Agar RRs 10 lakh" / "Rs. Rs 500" — a doubled rupee sign is cleaned before the answer is shown.

    python manage.py test TaxBuddyApp.tests_batch41 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import agent_tools as A, ai_cards


def rule(n):
    return A.run_tool("get_law_schedule", {"book": "ito", "schedule": "Tenth", "clause": n})


class TenthScheduleRuleTests(SimpleTestCase):
    def test_rule_10(self):
        r = rule("10")
        self.assertTrue(r["text"].startswith("10. The provisions of this Schedule shall not apply"))
        self.assertEqual(r["rule"], "10")
        self.assertIn("rule_10_note", r)

    def test_whole_rule_not_a_sub_rule(self):
        self.assertTrue(rule("2")["text"].startswith("2. Persons not required to file return"))
        self.assertTrue(rule("1")["text"].startswith("1. Rate of deduction or collection of tax"))
        self.assertNotIn("2. Persons not required", rule("1")["text"])

    def test_missing_rule(self):
        self.assertIn("error", rule("11"))


class RupeeTests(SimpleTestCase):
    def test_doubled(self):
        self.assertEqual(ai_cards.scrub_tools("Agar RRs 10 lakh", "roman"), "Agar Rs 10 lakh")
        self.assertEqual(ai_cards.scrub_tools("Rs. Rs 500"), "Rs 500")
        self.assertEqual(ai_cards.scrub_tools("Rs 500 aur Rs 600"), "Rs 500 aur Rs 600")
