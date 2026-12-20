"""Batch 55 — regressions seen in the live re-run of the 45-question audit after Batch 54.

  Q33 ✕ "card Rs 40,000,000 not in the text": the answer said "about Rs 40 million"; the card check read only
      digits, so the card was dropped and the badge failed.
  Q30 ✕ "the regime table says 113 is minimum, not final": the words "final discharge" described income that
      is EXCLUDED from turnover, not the regime of s.113.
  Q28 / Q32: prompt facts for banking-company rates by year, a bank's s.113 row, and the 10% super tax for
      banks, Fifth Schedule petroleum and fertilizer persons."""
from django.test import SimpleTestCase

from . import agent_tools, ai_cards, ai_evidence, ai_verify, ai_views

Q33 = ("Bottom line: super tax is nil. Rs 500 million is not \"exceeding\" Rs 500 million, so the 8% rate does not "
       "apply. Once the threshold is crossed: the 8% applies to the whole income, not just the excess. For example, "
       "at Rs 500,000,001 super tax is about Rs 40 million (8% of the whole amount).")
Q30 = ("Turnover (s.113(3)): gross sales ya receipts, Sales Tax aur FED ke bagair. Jo deemed income final "
       "discharge ho, ya jis receipt par final tax alag se adaa ho, woh turnover mein shamil nahi.")


class CardWordsTests(SimpleTestCase):
    def test_amount_in_words_keeps_card(self):
        card = {"type": "calc", "amount": 40_000_000}
        self.assertEqual(ai_cards.consistent([card], Q33), [card])

    def test_missing_amount_still_drops_card(self):
        self.assertEqual(ai_cards.consistent([{"type": "calc", "amount": 40_000_000}], "Super tax is nil."), [])

    def test_q33_badge_not_failed(self):
        calls = [(n, a, agent_tools.run_tool(n, a)) for n, a in (
            ("calculate_super_tax", {"income_under_4c": 500_000_000}),
            ("calculate_super_tax", {"income_under_4c": 500_000_001}))]
        card = {"type": "calc", "amount": 40_000_000}
        kept = ai_cards.consistent([card], Q33)
        v = ai_verify.evaluate(calls, [], Q33, cards_built=[card], cards_kept=kept)
        self.assertNotEqual(v["checks"]["card_consistency"][0], "fail")


class ExclusionHedgeTests(SimpleTestCase):
    def test_exclusion_sentence_is_hedged(self):
        self.assertTrue(ai_evidence._HEDGE.search(Q30))
        self.assertTrue(ai_evidence._HEDGE.search("Income taxed as final tax is excluded from turnover."))

    def test_plain_claim_not_hedged(self):
        self.assertIsNone(ai_evidence._HEDGE.search("Tax under s.113 is final tax."))


class PromptTests(SimpleTestCase):
    def test_facts(self):
        p = ai_views.SYSTEM_PROMPT
        for words in ("43% (tax year 2026)", "42% (tax year 2027 onwards)", "1.25% \"all other cases\" row",
                      "never say their threshold is unknown"):
            self.assertIn(words, p)

    def test_engine_sector_rates_unchanged(self):
        for person in ("banking", "petroleum_fifth_schedule", "fertilizer"):
            r = agent_tools.run_tool("calculate_super_tax", {"income_under_4c": 200_000_000, "person": person})
            self.assertEqual(r["result"]["super_tax"], 20_000_000, person)
