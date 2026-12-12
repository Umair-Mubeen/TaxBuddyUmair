"""
Batch 29 — defects found by the 12 Dec 2026 stress test of the live assistant:
  1. A correct chained sum ("= Rs 116,000 + Rs 120,000 = Rs 236,000") was badged "arithmetic error".
  2. s.10(a) / (b) were called "fabricated": lettered clauses directly under a section were not found.
  3. "Both are adjustable" (s.231B(5) / s.234(5) say "shall be adjustable") was "unsupported"; a summary row
     naming several sections was "contradicted" by the regime table.
  4. A historical-law question ended with no answer twice: tools ran, the model returned no text.
  5. Connected law and settled points: s.150 -> s.5 + s.8(1); s.153(3); non-relative gifts under s.39(1)(Ia);
     the s.4C whole-income reading; no invented amendment years.

    python manage.py test TaxBuddyApp.tests_batch29 --settings=TaxBuddy.settings.local
"""
import json
from types import SimpleNamespace as N
from unittest import mock

from django.test import SimpleTestCase, TestCase

from . import agent_tools as A, ai_verify, ai_views, law_search as L
from . import tax_profile as P
from .tests_ai_reliability import _Msg, _Stream

TY = "2026-2027"


class ChainedArithmeticTests(TestCase):
    LIVE_A = ("Tax = Rs 116,000 + 20% × (Rs 2,800,000 − Rs 2,200,000)\n"
              "= Rs 116,000 + 20% × Rs 600,000 = Rs 116,000 + Rs 120,000 = Rs 236,000")

    def test_live_chain_no_error(self):
        _d, err = ai_verify.derive(self.LIVE_A, {116000, 2800000, 2200000, 236000})
        self.assertEqual(err, [])

    def test_business_chain_no_error(self):
        a = "Rs 170,000 + 30% × (Rs 2,800,000 − Rs 1,600,000) = Rs 170,000 + Rs 360,000 = Rs 530,000"
        self.assertEqual(ai_verify.derive(a, {170000, 2800000, 1600000})[1], [])

    def test_wrong_chain_still_caught(self):
        a = "Rs 116,000 + 20% × Rs 600,000 = Rs 116,000 + Rs 130,000 = Rs 246,000"
        self.assertTrue(ai_verify.derive(a, {116000, 600000})[1])

    def test_wrong_single_step_still_caught(self):
        a = "Rs 116,000 + 20% × (Rs 2,400,000 − Rs 2,200,000) = Rs 165,000."
        self.assertTrue(ai_verify.derive(a, {116000, 2400000, 2200000})[1])

    def test_salary_answer_badge_not_arithmetic_error(self):
        call = ("calculate_tax_profile", {}, P.compute_tax_profile(TY, salary_income=2_800_000))
        v = ai_verify.evaluate([call], [], "Tax on Rs 2,800,000 is Rs 236,000.\n" + self.LIVE_A)
        self.assertNotEqual(v["checks"]["calculation"][0], "fail", v["checks"]["calculation"])


class LetteredClauseTests(SimpleTestCase):
    def test_s10_a_b_found(self):
        self.assertIn("heads of income", L.get_clause("ito", "10", "a")["text"])
        self.assertIn("exempt", L.get_clause("ito", "10", "b")["text"])

    def test_missing_letter_still_missing(self):
        self.assertIsNone(L.get_clause("ito", "10", "c"))

    def test_numbered_clauses_unchanged(self):
        self.assertIn("non-profit organization", L.get_clause("ito", "2", "36")["text"])


class RegimeEvidenceTests(SimpleTestCase):
    def test_both_adjustable_supported_by_statute_words(self):
        from .tests_ai_evidence import evaluate, claims
        v = evaluate([("get_law_section", {"book": "ito", "number": "231B"}),
                      ("get_law_section", {"book": "ito", "number": "234"})],
                     "Section 231B collects tax at registration. Section 234 collects tax with the token tax. "
                     "Both are adjustable.")
        rs = [c["result"] for c in claims(v, "regime")]
        self.assertTrue(rs)
        self.assertNotIn("unsupported", rs)

    def test_lettered_clause_not_fabricated(self):
        from .tests_ai_evidence import evaluate
        v = evaluate([("get_law_section", {"book": "ito", "number": "10"})],
                     "Total income is the sum of s.10(a) income under all heads and s.10(b) exempt income.")
        bad = [c for c in v["evidence"]["claims"] if c.get("result") == "fabricated"]
        self.assertEqual(bad, [])


class EmptyAnswerRetryTests(TestCase):
    def test_tools_then_no_text_asks_once(self):
        tool = N(type="tool_use", id="t1", name="get_law_section", input={"book": "ito", "number": "4AB"})
        msgs = iter([_Msg("tool_use", [tool]), _Msg("end_turn", [])])
        client = mock.Mock()
        client.messages.stream.side_effect = lambda **k: _Stream(next(msgs))
        client.messages.create.return_value = _Msg("end_turn", [N(type="text", text=(
            "The surcharge under s.4AB is 10% of the income tax where taxable income exceeds Rs 10 million."))])
        with mock.patch.object(ai_views, "_client", return_value=client), \
                mock.patch.object(ai_views.ai_chats, "finish_turn", return_value=1):
            out = "".join(ai_views._stream_agent("sys", [{"role": "user", "content": "q"}], user_msg="q"))
        ev = [json.loads(l[6:]) for l in out.split("\n") if l.startswith("data: ")]
        self.assertTrue(client.messages.create.called)
        self.assertFalse([e for e in ev if e["t"] == "error"])
        self.assertTrue([e for e in ev if e["t"] == "fix" and "s.4AB" in e["text"]])


class ConnectedLawAndPromptTests(SimpleTestCase):
    def test_related(self):
        self.assertTrue(any("s.5" in r and "s.8(1)" in r for r in A.RELATED[("ito", "150")]))
        self.assertTrue(any("153(3)" in r for r in A.RELATED[("ito", "153")]))

    def test_prompt_points(self):
        p = ai_views.CHAT_PAGE_PROMPT
        self.assertIn("NOT a relative is income under s.39(1)(Ia) whatever the channel", p)
        self.assertIn("WHOLE s.4C income", p)
        self.assertIn("s.8(1) makes a separate, final tax", p)
        self.assertIn("only when the amendments / footnotes you read say so", p)
