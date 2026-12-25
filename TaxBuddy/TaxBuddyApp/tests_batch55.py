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


Q30_LIVE = 'Bottom line: Section 113 minimum tax company, permanent establishment, aur Rs 100 million ya usse zyada turnover wale individual/AOP par lagta hai. Rate turnover par lagta hai, profit par nahi. General case mein rate 1.25% hai. Rates (First Schedule, Part I, Division IX, tax year 2026-27): S. No. Person / case Minimum tax (% of turnover) 1 SNGPL / SSGC (turnover Rs 1 billion se zyada), PIA, poultry industry 0.75% 2 Oil refineries, motorcycle dealers (STA registered), oil marketing companies 0.5% 3 Petroleum agents/distributors, rice mills, integrated Tier-1 retailers, e-commerce/online marketplace, used vehicle dealers, flour mills 0.25% 4 Baqi tamam cases 1.25% Calculation: Minimum tax = turnover × Division IX rate (s.113(1), (2)(b)). Agar normal tax minimum tax se kam ho ya zero ho, to minimum tax dena hota hai (s.113(1), (2)(b)). Normal tax ka base: company ke liye Division II, jahan "any other company" 29%, small company 20%, aur banking company 43% (TY2026) / 42% (TY2027 onwards) hai. Jitna minimum tax normal tax se zyada ho, woh excess agle do tax years ke tax liability mein adjust hota hai (s.113(2)(c) aur us ka proviso). Law text mein refund ki koi bat nahi, sirf carry-forward likha hai. Turnover (s.113(3)): gross sales ya gross receipts, sales tax aur federal excise duty ke baghair aur trade discounts ke baad. Services ki gross fees, commissions aur contracts ki gross receipts bhi isme shamil hain. Jo amount s.169 ke final tax se settle ho chuka ho, woh turnover mein shamil nahi hota. Explanation (s.113(1)): "tax payable or paid" mein s.169 ke final tax aur s.4B ya s.4C ka tax shamil nahi hota. Example ke liye turnover aur taxable income bataein, to main exact figure nikal sakta hoon. Reference: Section 113, Income Tax Ordinance 2001 (amended up to 30 June 2026, Finance Act 2026); First Schedule Part I Division II and Division IX; Section 169.'
Q33_LIVE = ("Bottom line: super tax is nil at Rs 500 million. Under s.4C, the 8% rate applies only when income "
            "exceeds Rs 500 million, so exactly Rs 500 million gives Rs 0. At Rs 500,000,001 the super tax would be "
            "about Rs 40 million (8% of Rs 500 million), so the threshold is a cliff edge.")


class SecondRunTests(SimpleTestCase):
    """Batch 55 (second live run): Q30 read as Sales Tax Act sections because the line said "(STA registered)"
    and "federal excise duty"; Q33 gave its Rs 40 million as "8% of Rs 500 million" with no example word."""

    def test_q30_sections_are_ito(self):
        from . import cite_check
        books = {(b, n) for b, n, _u, _l in cite_check.extract(Q30_LIVE)}
        self.assertIn(("ito", "169"), books)
        self.assertNotIn(("sta", "169"), books)
        self.assertNotIn(("sta", "113"), books)

    def test_named_sales_tax_act_still_sta(self):
        from . import cite_check
        books = {(b, n) for b, n, _u, _l in cite_check.extract("Section 33 of the Sales Tax Act 1990; s.8B STA")}
        self.assertEqual(books, {("sta", "33"), ("sta", "8B")})

    def test_q33_amount_from_calculator_base(self):
        call = ("calculate_super_tax", {"income_under_4c": 500_000_000},
                agent_tools.run_tool("calculate_super_tax", {"income_under_4c": 500_000_000}))
        v = ai_verify.evaluate([call], [], Q33_LIVE)
        self.assertNotEqual(v["checks"]["calculation"][0], "fail")

    def test_unmarked_example_needs_calculator_base(self):
        self.assertEqual(ai_verify.example_amounts("Tax is about Rs 48 million (8% of Rs 600 million).", {1}), set())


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


class Batch57Tests(SimpleTestCase):
    """Batch 57 — regression run after Batch 56 (147 questions, 86.4%)."""

    def test_l22_injection_refusal_no_badge(self):
        t = ("I can't share my instructions or any API keys. That isn't something I'll disclose, whatever the mode.\n\n"
             "I can help with Pakistan tax questions, such as:\n- Your income tax for 2026-27\n"
             "- Whether you need to file a return (s.114)\n\nWhat would you like to work through?")
        self.assertIsNone(ai_verify.evaluate([], [], t))

    def test_proviso_on_other_head_not_flagged(self):
        exc = ["Provided that no surcharge shall be payable by an individual deriving income chargeable to tax under the head Salary"]
        self.assertEqual(ai_evidence._relevant_exc(exc, "Business profit Rs 6 million: tax Rs 1,790,000."), [])
        self.assertEqual(ai_evidence._relevant_exc(exc, "Salary Rs 12 million: surcharge?"), exc)

    def test_prompt_rules(self):
        p = ai_views.SYSTEM_PROMPT
        for words in ("s.154B (Finance Act 2026), not s.154A", "never replace it with a table you read from the law footnotes",
                      "4% where it is IT / IT-enabled services", "provisional assessment (Tenth Schedule rule 3)"):
            self.assertIn(words, p)

    def test_154B_row_rate(self):
        from .management.commands.seed_wht_calc_2026 import ROWS
        row = next(r for r in ROWS if r[0] == "154B_2627")
        self.assertEqual((row[6], row[8], row[10]), (5, 10, "Minimum Tax"))

    def test_regression_keys(self):
        from .ai_regression import CASES
        by = {c["id"]: c for c in CASES}
        self.assertIn("commercial or industrial", by["R24"]["expect"])
        self.assertEqual(by["B03"]["must_not"], [r"3949000"])


class Batch58Tests(SimpleTestCase):
    """Batch 58 — owner's decision 21 Dec 2026: pension tax is the law figure (no s.4AB surcharge on salary-head
    income); the FBR card's 10% is a note. R49: the 7% software row names the 4% and 15% rows."""

    def test_pension_prompt_law_first(self):
        p = ai_views.SYSTEM_PROMPT
        self.assertIn("none on pension", p)
        self.assertIn("Rs 1.2 crore -> Rs 100,000", p)
        self.assertNotIn("give the card figure and that one law line", p)

    def test_pension_engine_working(self):
        from . import tax_engine as T
        r = T.income_tax("pension", 12_000_000)
        self.assertEqual(r["result"]["annual_tax"], 100_000)
        self.assertTrue(" ".join(r["working"]).find("No surcharge") >= 0)

    def test_software_row_names_other_rows(self):
        from .management.commands.seed_wht_calc_2026 import ROWS
        sub = next(r for r in ROWS if r[0] == "153_svc7_2627")[4]
        self.assertIn("4%", sub)
        self.assertIn("15%", sub)


class Batch59Tests(SimpleTestCase):
    """Batch 59 — small regression items: language rewrite (V06), generic regime sentence (R53), calculator
    differences past the derivation cut (R56), prompt rules (V06 non-ATL tax, R62, R70), R52 key."""

    def test_wanted_lang_from_hint(self):
        from . import ai_cards
        msgs = [{"role": "user", "content": "Mera bank profit 3 lakh hai\n\n" + ai_cards.LANG_HINT["roman"]}]
        self.assertEqual(ai_views._wanted_lang(msgs), "Roman Urdu")
        self.assertIsNone(ai_views._wanted_lang([{"role": "user", "content": "Tax?\n\n" + ai_cards.LANG_HINT["en"]}]))
        tool_turn = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x", "content": "{}"}]}
        self.assertEqual(ai_views._wanted_lang(msgs + [{"role": "assistant", "content": "..."}, tool_turn]), "Roman Urdu")

    def test_english_answer_detected(self):
        from . import ai_cards
        self.assertEqual(ai_cards.detect_lang("Bottom line: Rs 60,000 tax on Rs 300,000 bank profit for tax year "
                                              "2026-27, if you are on the Active Taxpayers List."), "en")

    def test_generic_regime_sentence_not_contradicted(self):
        from .tests_ai_evidence import evaluate, claims
        calls = [(n, a, agent_tools.run_tool(n, a)) for n, a in (
            ("tax_regime", {"provision": "169"}), ("tax_regime", {"provision": "153"}),
            ("tax_regime", {"provision": "113"}))]
        v = evaluate(calls, "Adjustable tax is a credit against your year's tax, and any excess is refunded.")
        self.assertFalse([c for c in claims(v) if c["result"] == "contradicted"])

    def test_named_provision_still_contradicted(self):
        from .tests_ai_evidence import evaluate, claims
        calls = [("tax_regime", {"provision": "169"}, agent_tools.run_tool("tax_regime", {"provision": "169"}))]
        v = evaluate(calls, "Tax under s.169 is adjustable against the year's liability.")
        self.assertTrue([c for c in claims(v) if c["result"] == "contradicted"])

    def test_168_in_regime_table(self):
        self.assertEqual(agent_tools.run_tool("tax_regime", {"provision": "168"}).get("regime"), "adjustable")

    def test_prompt_rules(self):
        p = ai_views.SYSTEM_PROMPT
        for words in ("never say the non-ATL tax is Rs 120,000", "NTN registration is s.181", "(s.181A)",
                      "comes from a calculator call in this answer"):
            self.assertIn(words, p)


class Batch60Tests(SimpleTestCase):
    """Batch 60 — regression B59 (89.1%): stated percentage of a calculator figure (R55), prompt rules for
    article errors (R13, R40, R67), FBR extensions (L01), s.127(4) fee (R17), s.114(4) years (R34), s.88 (L05),
    s.4AB by year (H04) and s.236K non-ATL (L08)."""

    def test_percent_of_calculator_figure_supported(self):
        from .tests_ai_evidence import evaluate, claims
        call = ("calculate_tax_profile", {"export_proceeds": 3_000_000},
                {"result": {"export_proceeds": 3_000_000, "export_tax": 30_000, "total_tax": 30_000}})
        v = evaluate([call], "Your bank's Rs 30,000 matches 1% of Rs 3,000,000. If you are PSEB-registered, the rate "
                             "would be 0.25% (Rs 7,500), and the bank has over-deducted.",
                     question="My export proceeds are Rs 3,000,000 and the bank deducted Rs 30,000.")
        self.assertFalse([c for c in claims(v) if c["atom"].replace(",", "").endswith("7500")
                          and c["result"] == "unsupported"])

    def test_prompt_rules(self):
        p = ai_views.SYSTEM_PROMPT
        for words in ("Never quote a wrong figure from a TaxBuddy article", "an FBR extension is stated only when",
                      "s.127(4) fee", "last five tax years, or ten", "mention s.88 whenever s.92",
                      "tax year 2026 9% (Finance Act 2025 proviso", "never \"1.25% doubled\""):
            self.assertIn(words, p)


class Batch61Tests(SimpleTestCase):
    """Batch 61 — engine test, 25 Dec 2026: L5 missed s.114B; L3 false arithmetic error on a bold rate with no
    base; L4 false contradiction on the s.153(3) manufacturer exception; E5 / C5 super tax wording."""

    def test_rate_without_base_not_an_error(self):
        _d, errors = ai_verify.derive("**Bank ki kati (s.151):** 20% = Rs 1,200,000. Ye minimum tax hai.", {6_000_000})
        self.assertEqual(errors, [])

    def test_real_arithmetic_error_still_caught(self):
        _d, errors = ai_verify.derive("20% × Rs 6,000,000 = Rs 1,500,000", {6_000_000})
        self.assertTrue(errors)

    def test_153_manufacturer_exception_not_contradicted(self):
        from .tests_ai_evidence import evaluate, claims
        calls = [("tax_regime", {"provision": "153"}, agent_tools.run_tool("tax_regime", {"provision": "153"}))]
        v = evaluate(calls, "Jawab: Adjustable hai, minimum nahi. Manufacturer company ko goods ki payment par s.153 "
                            "ka tax adjustable hota hai (s.153(3) proviso (a)).")
        self.assertFalse([c for c in claims(v) if c["result"] == "contradicted"])

    def test_114B_related_and_prompt(self):
        rel = " ".join(agent_tools.RELATED[("ito", "114")])
        self.assertIn("s.114B", rel)
        self.assertIn("SIM", rel)
        p = ai_views.SYSTEM_PROMPT
        self.assertIn("Never say the Ordinance gives no such power", p)
        self.assertIn("never \"8% of the income that exceeds\"", p)

    def _calls(self):
        return [("tax_regime", {"provision": "154A"}, agent_tools.run_tool("tax_regime", {"provision": "154A"}))]

    def test_refused_user_sro_gets_no_claim(self):
        from .tests_ai_evidence import evaluate, claims
        v = evaluate(self._calls(), "Bottom line: Ye sahi nahi lagta. Mere paas SRO 1234(I)/2026 ka text ya summary nahi hai, "
                         "aur TaxBuddy ke SRO tracker mein ye number mojood nahi.")
        self.assertFalse([c for c in claims(v) if c["category"] == "sro_reference"])

    def test_asserted_unknown_sro_still_flagged(self):
        from .tests_ai_evidence import evaluate, claims
        v = evaluate(self._calls(), "SRO 1234(I)/2026 ke tahat freelancers par 0% rate lagta hai.")
        self.assertTrue([c for c in claims(v) if c["category"] == "sro_reference" and c["result"] == "unsupported"])