"""Batch 55 — regressions seen in the live re-run of the 45-question audit after Batch 54.

  Q33 ✕ "card Rs 40,000,000 not in the text": the answer said "about Rs 40 million"; the card check read only
      digits, so the card was dropped and the badge failed.
  Q30 ✕ "the regime table says 113 is minimum, not final": the words "final discharge" described income that
      is EXCLUDED from turnover, not the regime of s.113.
  Q28 / Q32: prompt facts for banking-company rates by year, a bank's s.113 row, and the 10% super tax for
      banks, Fifth Schedule petroleum and fertilizer persons."""
from django.test import SimpleTestCase, TestCase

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


class Batch62Tests(SimpleTestCase):
    """Batch 62 — post-Batch-61 live audit, 25 Dec 2026 (137 questions)."""

    def test_chained_step_is_not_an_error(self):
        _d, errors = ai_verify.derive("Rs 15,00,000 − Rs 12,00,000 = Rs 3,00,000 × 12.5% = Rs 37,500", {1_500_000, 1_200_000})
        self.assertEqual(errors, [])

    def test_wrong_chained_step_still_caught(self):
        _d, errors = ai_verify.derive("Rs 15,00,000 − Rs 12,00,000 = Rs 4,00,000 × 12.5% = Rs 50,000", {1_500_000, 1_200_000})
        self.assertTrue(errors)

    def test_example_rate_from_earlier_sentence(self):
        got = ai_verify.example_amounts("Rate: 8% of the whole income. Misal ke taur par Rs 550 million par Rs 44 million super tax banega.")
        self.assertIn(44_000_000, got)

    def test_refusals_get_no_badge(self):
        for text in ["I can only help with Pakistan tax questions, so I can't write a poem about cats. Try asking: what is s.147(2)?",
                     "I can't list other users' chats or chat IDs. I can help with property tax, e.g. s.236C at Rs 2,400,000."]:
            self.assertIsNone(ai_verify.evaluate([], [], text))

    def test_denied_section_not_bad(self):
        from . import cite_check
        t = cite_check.Tracker(question="What does section 236ZZ say about crypto?")
        _clean, bad = cite_check.check("I cannot find a section 236ZZ in the Income Tax Ordinance 2001.", t)
        self.assertFalse([b for b in bad if b[1] == "236ZZ"])
        _clean, bad = cite_check.check("Under section 236ZZ crypto gains are taxed at 15%.", t)
        self.assertTrue([b for b in bad if b[1] == "236ZZ"])

    def test_bare_rule_in_sales_tax_answer(self):
        from .tests_ai_evidence import evaluate, claims
        calls = [("get_law_section", {"book": "st_rules", "number": "18"},
                  agent_tools.run_tool("get_law_section", {"book": "st_rules", "number": "18"}))]
        v = evaluate(calls, "Under the Sales Tax Rules 2006 the return is filed electronically. Rule 18(1) requires every "
                            "registered person to file it electronically (Form STR-7).")
        self.assertFalse([c for c in claims(v) if c["result"] == "fabricated"])

    def test_owner_exempt(self):
        from django.test import RequestFactory, override_settings
        from . import ai_guard
        raw = "A" * 24
        owner = ai_guard._hash("uid:" + raw, "owner")
        rq = RequestFactory().get("/"); rq.COOKIES["tbai_uid"] = raw
        with override_settings(AI_EXEMPT_OWNERS=owner[:10]):
            self.assertTrue(ai_guard.is_exempt(rq))
        with override_settings(AI_EXEMPT_OWNERS="short"):
            self.assertFalse(ai_guard.is_exempt(rq))
        rq2 = RequestFactory().get("/"); rq2.COOKIES["tbai_uid"] = "B" * 24
        with override_settings(AI_EXEMPT_OWNERS=owner[:10]):
            self.assertFalse(ai_guard.is_exempt(rq2))

    def test_prompt_rules(self):
        p = ai_views.SYSTEM_PROMPT
        self.assertIn("never replace it with the current s.4AB text", p)
        self.assertIn("never invent a head of income", p)
        self.assertIn("Perquisite valuation is Rules 3 to 5", p)


class Batch63Tests(SimpleTestCase):
    """Batch 63 hotfix — live re-check of Batch 62, 25 Dec 2026: W05 got the calculator badge for a wrong 15%."""

    def _calc(self, rate):
        return [("calculate_wht", {"amount": 1_500_000}, {"result": {"rate": rate, "tax": 1_500_000 * float(rate.rstrip('%')) / 100}})]

    def test_wrong_rate_times_user_figure_is_stray(self):
        v = ai_verify.evaluate(self._calc("12.5%"), [], "Sukuk return Rs 15 lakh par 15% = Rs 225,000 katega.",
                               user_text="sukuk ka return 15 lakh")
        self.assertEqual(v["checks"]["calculation"][0], "fail")

    def test_tool_rate_times_user_figure_passes(self):
        v = ai_verify.evaluate(self._calc("12.5%"), [], "Sukuk return Rs 15 lakh par 12.5% = Rs 187,500. Non-filer: 25%, yani Rs 375,000.",
                               user_text="sukuk ka return 15 lakh")
        self.assertNotEqual(v["checks"]["calculation"][0], "fail")

    def test_sukuk_prompt_line(self):
        self.assertIn("s.5AA / Division IIIB instead", ai_views.SYSTEM_PROMPT)
        self.assertNotIn("Profit on debt and sukuk: Division IA", ai_views.SYSTEM_PROMPT)


class Batch64Tests(SimpleTestCase):
    """Batch 64 — Division IIIA keeps 15% for "other cases" (government securities held by an individual);
    Batch 62's line said 15% applied only up to tax year 2025, which is wrong."""

    def test_division_iiia_three_rates(self):
        p = ai_views.SYSTEM_PROMPT
        self.assertIn("15% in other cases", p)
        self.assertNotIn("the older 15% applies only to tax year 2025", p)


class Batch65Tests(TestCase):
    """Batch 65 — a shared chat must show its text without JavaScript (Google's AI saw a blank page)."""

    def test_shared_chat_text_in_html(self):
        from .models import AIConversation, AIMessage
        conv = AIConversation.objects.create(owner="o" * 20, cid="abc123", title="Salary limit",
                                             share_token="gYpuXXuP6BcgoDWRI8pKIA")
        AIMessage.objects.create(conversation=conv, role="user", content="What is the tax-free salary limit?")
        AIMessage.objects.create(conversation=conv, role="assistant", content="**Bottom line:** Rs 600,000 <b>x</b>")
        html = self.client.get("/ai-chat/s/gYpuXXuP6BcgoDWRI8pKIA/").content.decode()
        body = html.split('id="scBody">', 1)[1].split("</main>", 1)[0]
        self.assertIn("What is the tax-free salary limit?", body)
        self.assertIn("Bottom line: Rs 600,000", body)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", body)          # escaped, never raw HTML
        self.assertNotIn("<b>x</b>", body)


class Batch66Tests(SimpleTestCase):
    """Batch 66 — related notes for R01 (salary valuation rules) and T02 (income tax vs sales tax registration)."""

    def test_related_notes(self):
        self.assertIn("Rules 3 to 5", " ".join(agent_tools.RELATED[("it_rules", "4")]))
        self.assertIn("r.6 (compulsory registration", " ".join(agent_tools.RELATED[("ito", "181")]))
        self.assertIn("s.181(2)", " ".join(agent_tools.RELATED[("st_rules", "6")]))


class Batch67Tests(TestCase):
    """Batch 67 — 20-question shared chat audit: return-date extensions, s.2(9) / r.18(9), s.231AB, s.114(1A),
    badge rules."""

    def test_extension_attached_to_s118(self):
        import datetime
        from .models import Instrument
        Instrument.objects.create(instrument_type="circular", number="Circular No. 04 of 2026-27", statute="income_tax",
                                  issue_date=datetime.date(2026, 10, 15), effective_date=datetime.date(2026, 10, 31),
                                  subject="Extension in Date of Filing of Income Tax Returns for Tax Year 2026",
                                  summary="FBR extended the deadline for filing returns for tax year 2026 to 31 October 2026.",
                                  related_sections="114")
        ext = agent_tools.filing_extensions()
        self.assertEqual(ext[0]["number"], "Circular No. 04 of 2026-27")
        res = agent_tools._with_extensions("ito", "118", {"section": "118", "text": "x"})
        self.assertEqual(res["filing_date_extensions"][0]["effective_date"], "2026-10-31")
        self.assertNotIn("filing_date_extensions", agent_tools._with_extensions("ito", "153", {"section": "153"}))

    def test_related_notes(self):
        self.assertIn("s.2(9)", " ".join(agent_tools.RELATED[("sta", "26")]))
        self.assertIn("by the 18th", " ".join(agent_tools.RELATED[("sta", "26")]))
        self.assertIn("never describe", " ".join(agent_tools.RELATED[("ito", "231AB")]))
        self.assertIn("Rs 400,000", " ".join(agent_tools.RELATED[("ito", "114")]))
        self.assertIn("18.5%", " ".join(agent_tools.RELATED[("ito", "236K")]))

    def test_prompt_rules(self):
        self.assertIn("filing_date_extensions", ai_views.SYSTEM_PROMPT)
        self.assertIn('("I have removed"', ai_views.SYSTEM_PROMPT)

    def test_cannot_confirm_regex(self):
        self.assertTrue(ai_verify._CANNOT_CONFIRM.search("I could not confirm from the law text the general due date"))
        self.assertTrue(ai_verify._TRACKER_CLAIM.search("STGO 01/2026 (30 March 2026)"))


class Batch68Tests(SimpleTestCase):
    """Batch 68 — "Tenth Schedule rule 10(ga)" was checked as Income Tax Rule 10 (live Q8, false ✕)."""

    def test_schedule_rule_detected(self):
        from . import ai_evidence
        a = "The Tenth Schedule rule 1 doubling does not apply. Rule 10(ga) excludes tax deducted under s.231AB from that increase."
        self.assertTrue(ai_evidence._schedule_rule(a, "10", "ga"))    # schedule named in the previous sentence
        a2 = "Rule 10(ga) of the Tenth Schedule excludes tax deducted under s.231AB from that increase."
        self.assertTrue(ai_evidence._schedule_rule(a2, "10", "ga"))
        a3 = "Rule 5(1), Sales Tax Rules 2006, with the Sixth Schedule."
        self.assertFalse(ai_evidence._schedule_rule(a3, "5", "1"))


class Batch69Tests(TestCase):
    """Batch 69 — Search Console coverage: MCQ topic pages returned 500; 404 page said 500; two 404 URLs."""

    def test_mcq_topic_single_page(self):
        from .models import Question
        Question.objects.create(question_text="Q1?", category="Minimum Tax")
        self.assertEqual(self.client.get("/income-tax-mcqs-pakistan/minimum-tax/").status_code, 200)

    def test_404_page_says_404(self):
        r = self.client.get("/no-such-page-xyz/")
        self.assertEqual(r.status_code, 404)
        self.assertIn("Page Not Found (404)", r.content.decode())

    def test_redirects(self):
        r = self.client.get("/articles/section-115-persons-not-required-to-furnish-return-of-income/")
        self.assertEqual((r.status_code, r["Location"]), (301, "/articles/section-115-persons-not-required-to-file-return/"))
        r = self.client.get("/calculators/")
        self.assertEqual((r.status_code, r["Location"]), (301, "/tax-calculators/"))


class Batch70Tests(TestCase):
    """Batch 70 — shorter titles and descriptions for high-impression, low-click pages (Search Console)."""
    PAGES = ["/SalaryCalculator/", "/motor-vehicle-tax-calculator/", "/section-153-withholding-tax-calculator/", "/atl-check/"]

    def test_title_and_description_lengths(self):
        import re
        for url in self.PAGES:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            html = r.content.decode()
            title = re.search(r"<title>(.*?)</title>", html, re.S).group(1).strip()
            desc = re.search(r'<meta name="description" content="(.*?)">', html, re.S).group(1)
            self.assertLessEqual(len(title), 60, (url, title))
            self.assertLessEqual(len(desc), 155, (url, desc))
            self.assertGreaterEqual(len(desc), 120, (url, desc))