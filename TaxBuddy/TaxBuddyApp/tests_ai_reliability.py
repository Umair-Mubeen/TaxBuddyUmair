"""
Post-upgrade reliability fixes (Dec 2026): verification gateway, s.4AB by year and taxpayer,
profit on debt (s.7B / s.151), s.39(3) for every combination, liability vs payable, one source of
truth for text and cards, card classification, completion, capability registry, regression set.
No API calls. Expected figures are worked out by hand from the law text, not from the code.

    python manage.py test TaxBuddyApp.tests_ai_reliability --settings=TaxBuddy.settings.local
"""
import itertools

from django.test import SimpleTestCase, TestCase

from . import agent_tools, ai_capabilities, ai_cards, ai_receipts, ai_regression, ai_verify, ai_views
from . import law_search
from . import tax_profile as P

TY = "2026-2027"


def profile(**kw):
    return P.compute_tax_profile(**{"tax_year": TY, **kw})


class MixedIncomeTests(TestCase):
    """5M salary + 15M business + 2M bank profit, tax year 2027."""

    def setUp(self):
        self.r = profile(salary_income=5_000_000, business_profit=15_000_000, profit_on_debt=2_000_000)
        self.res = self.r["result"]

    def test_normal_tax_on_clause_1(self):
        # 25% salary -> clause (1): 1,610,000 + 45% x (20,000,000 - 5,600,000)
        self.assertEqual(self.res["rates_used"], "business")
        self.assertEqual(self.res["normal_taxable_income"], 20_000_000)
        self.assertEqual(self.res["normal_tax"], 8_090_000)

    def test_profit_on_debt_separate_block(self):
        self.assertEqual(self.res["separate_block_tax"], 400_000)            # 20% (Division IIIA (a))
        self.assertIsNone(self.res["profit_on_debt_tax_deducted"])           # not confirmed
        self.assertEqual(self.res["withholding"]["profit on debt (s.151)"]["expected"], 400_000)
        self.assertIn("separate", " ".join(d["regime"] for d in self.r["regime_decisions"]))

    def test_surcharge_proviso_covers_any_salary(self):
        self.assertEqual(self.res["surcharge"], 0)                           # FA2026 proviso, salary > 0
        self.assertNotIn("alternatives", self.res)
        self.assertEqual(self.res["liability_status"], "exact")

    def test_super_tax_and_total(self):
        self.assertEqual(self.res["super_tax"], 0)                           # s.4C income 22m < 500m
        self.assertEqual(self.res["tax_liability"], 8_090_000 + 400_000)

    def test_withholding_never_added_to_liability(self):
        r = profile(salary_income=5_000_000, business_profit=15_000_000, profit_on_debt=2_000_000,
                    tax_deducted_profit_on_debt=400_000, tax_deducted_salary=1_000_000)["result"]
        self.assertEqual(r["tax_liability"], 8_490_000)
        self.assertEqual(r["remaining_payable"], 8_490_000 - 400_000 - 1_000_000)


class SurchargeYearTests(TestCase):
    def test_by_year_and_classification(self):
        cases = [((2027, "individual", 1, "salary"), 0.0), ((2027, "individual", 0, "business"), 0.10),
                 ((2027, "individual", 1, "business"), 0.0), ((2026, "individual", 1, "business"), 0.09),
                 ((2027, "aop", 0, "aop"), 0.10), ((2026, "individual", 1, "salary"), 0.09),
                 ((2026, "individual", 0, "business"), 0.10), ((2025, "individual", 1, "salary"), 0.10),
                 ((2024, "individual", 0, "business"), 0.0)]
        for args, rate in cases:
            self.assertEqual(P.surcharge_for(*args)[0], rate, args)

    def test_salaried_12m_no_surcharge_2027(self):
        r = profile(salary_income=12_000_000)["result"]
        self.assertEqual((r["normal_tax"], r["surcharge"]), (3_174_000, 0))

    def test_salaried_15m_2026_nine_percent(self):
        r = P.compute_tax_profile("2025-2026", salary_income=15_000_000)["result"]
        self.assertEqual((r["normal_tax"], r["surcharge"]), (4_431_000, 398_790))

    def test_business_12m(self):
        r = profile(business_profit=12_000_000)["result"]
        self.assertEqual((r["normal_tax"], r["surcharge"], r["total_tax_liability"]), (4_490_000, 449_000, 4_939_000))

    def test_law_text_matches(self):
        t = " ".join(law_search.get_section("ito", "4AB")["text"].split())
        self.assertIn("ten percent", t)
        self.assertIn("deriving income chargeable under the head “Salary”, no surcharge", t.replace("[", "").replace("]", ""))


class ProfitOnDebtTests(TestCase):
    def test_up_to_5m_is_7B(self):
        r = profile(profit_on_debt=300_000)["result"]
        self.assertEqual((r["normal_taxable_income"], r["separate_block_tax"]), (0, 60_000))

    def test_other_source_15_percent(self):
        r = profile(profit_on_debt=1_000_000, profit_on_debt_source="other")["result"]
        self.assertEqual(r["separate_block_tax"], 150_000)

    def test_above_5m_normal_head_and_minimum(self):
        r = profile(profit_on_debt=6_000_000, tax_deducted_profit_on_debt=1_200_000)
        res = r["result"]
        # 6,000,000 at clause (1): 1,610,000 + 45% x 400,000 = 1,790,000 ≥ 1,200,000 deducted -> no extra
        self.assertEqual(res["normal_taxable_income"], 6_000_000)
        self.assertEqual(res["separate_block_tax"], 0)
        self.assertEqual(res["normal_tax"], 1_790_000)
        self.assertEqual(res["minimum_tax_extra"], 0)
        self.assertIn("minimum", " ".join(d["regime"] for d in r["regime_decisions"]))

    def test_minimum_tax_from_deductible_not_actual_deduction(self):
        # s.151(3): the minimum is the tax DEDUCTIBLE at the schedule rate (20% x 5,100,000 = 1,020,000), so the
        # liability is the same whether or not the bank has deducted; normal tax on it is higher here
        a = profile(profit_on_debt=5_100_000)["result"]
        b = profile(profit_on_debt=5_100_000, tax_deducted_profit_on_debt=2_000_000)["result"]
        self.assertEqual(a["normal_tax"], 1_410_000)                     # 650,000 + 40% x 1,900,000
        self.assertEqual((a["minimum_tax_extra"], a["tax_liability"]), (0, 1_410_000))
        self.assertEqual(a["tax_liability"], b["tax_liability"])
        self.assertEqual(b["potential_refund"], 590_000)


class LiabilityPayableTests(TestCase):
    def test_unknown_withholding_keeps_liability_exact(self):
        r = profile(salary_income=2_400_000, export_proceeds=1_000_000, pseb_registered=True, return_filed=True,
                    wht_statements_filed=True, foreign_tax_credit_claimed=False)
        res = r["result"]
        self.assertEqual((res["total_tax_liability"], res["liability_status"]), (158_500, "exact"))
        self.assertEqual(res["payable_status"], "undetermined")
        self.assertIsNone(res["balance_payable"])
        self.assertIsNone(res["remaining_payable"])
        self.assertIsNone(res["potential_refund"])
        self.assertIsNone(res["assumed_withholding"])
        self.assertEqual(res["confirmed_withholding"], 0)
        self.assertTrue(r["missing_for_balance"])

    def test_balance_and_final_settled(self):
        res = profile(salary_income=2_400_000, export_proceeds=3_000_000, pseb_registered=False, return_filed=True,
                      wht_statements_filed=True, sales_tax_returns_filed=True, foreign_tax_credit_claimed=False,
                      tax_deducted_salary=100_000, tax_deducted_exports=30_000)["result"]
        self.assertEqual((res["total_tax_liability"], res["final_tax_settled"], res["balance_payable"]),
                         (186_000, 30_000, 56_000))

    def test_refundable(self):
        res = profile(salary_income=2_400_000, tax_deducted_salary=200_000)["result"]
        self.assertEqual((res["balance_payable"], res["refundable"]), (0, 44_000))


class Section39Tests(SimpleTestCase):
    def test_every_combination(self):
        C = ai_receipts.classify_receipt
        for kind, mode, ntn, rel in itertools.product(ai_receipts.KINDS, ai_receipts.MODES,
                                                      (True, False, None), (True, False, None)):
            r = C(kind, mode, from_ntn_holder=ntn, from_relative=rel)["result"]
            if mode == "cash":
                self.assertIs(r["taxable"], True, (kind, mode, ntn, rel))          # cash: always s.39(3)
            elif ntn is False:
                self.assertIs(r["taxable"], True, (kind, mode, ntn, rel))          # bank but no NTN
            elif ntn is None:
                self.assertIsNone(r["taxable"], (kind, mode, ntn, rel))
            elif kind != "gift":
                self.assertIs(r["taxable"], False, (kind, mode, ntn, rel))
            elif rel is True:
                self.assertIs(r["taxable"], False)
            elif rel is False:
                self.assertIs(r["taxable"], True)                                  # s.39(1)(Ia)
            else:
                self.assertIsNone(r["taxable"])

    def test_exclusions(self):
        C = ai_receipts.classify_receipt
        self.assertIs(C("loan", "cash", lender_is_bank=True)["result"]["taxable"], False)
        self.assertIs(C("advance", "cash", advance_for_goods_or_services=True)["result"]["taxable"], False)
        self.assertIs(C("advance", "cash")["result"]["taxable"], True)

    def test_cash_loan_without_ntn_is_income(self):
        r = ai_receipts.classify_receipt("loan", "cash", from_ntn_holder=False, amount=2_000_000)
        self.assertEqual(r["result"]["amount_added_to_income"], 2_000_000)
        self.assertIn("does not matter", r["decision"])
        self.assertIn("liability", r["wealth_statement"])

    def test_tool_registered(self):
        names = [t["name"] for t in agent_tools.TOOLS]
        self.assertIn("classify_loan_or_gift", names)
        self.assertIn("error", agent_tools.run_tool("classify_loan_or_gift", {"kind": "x", "mode": "cash"}))


def _profile_call(**kw):
    return ("calculate_tax_profile", kw, profile(**kw))


class VerificationGatewayTests(TestCase):
    def test_narrative_total_differs_from_card(self):
        call = _profile_call(salary_income=5_000_000, business_profit=15_000_000, profit_on_debt=2_000_000)
        built = ai_cards.build([call])
        answer = "Total tax is Rs 9,299,000 (Rs 8,090,000 normal tax, Rs 809,000 surcharge, Rs 400,000 on bank profit)."
        kept = ai_cards.consistent(built, answer)
        v = ai_verify.evaluate([call], [], answer, cards_built=built, cards_kept=kept)
        self.assertEqual(v["status"], "not_verified")
        self.assertEqual(v["checks"]["card_consistency"][0], "fail")

    def test_amount_not_from_calculator(self):
        call = _profile_call(salary_income=2_400_000)
        ans = "Your total tax is Rs 156,000. Your monthly tax is Rs 13,500."
        v = ai_verify.evaluate([call], [], ans, user_text="salary 2,400,000")
        self.assertEqual(v["status"], "not_verified")
        self.assertIn("13,500", v["label"])

    def test_calculated_and_conditional(self):
        call = _profile_call(salary_income=2_400_000, tax_deducted_salary=100_000)
        ans = "Total tax Rs 156,000; balance payable Rs 56,000 after Rs 100,000 deducted."
        self.assertEqual(ai_verify.evaluate([call], [], ans)["status"], "calculated")
        call2 = _profile_call(salary_income=1_000_000, business_receipts=2_000_000)
        r = call2[2]["result"]
        ans2 = f"Upper figure Rs {r['total_tax_liability']:,} until expenses are known."
        self.assertEqual(ai_verify.evaluate([call2], [], ans2)["status"], "conditional")

    def test_unknown_withholding_is_not_conditional(self):
        call = _profile_call(salary_income=2_400_000)
        self.assertEqual(ai_verify.evaluate([call], [], "Liability Rs 156,000.")["status"], "calculated")

    def test_incomplete_never_verified(self):
        law = [("get_law_section", {"number": "8B"}, {"section": "8B", "text": "..."})]
        v = ai_verify.evaluate(law, [], "Bottom line: payable nil. **Working", complete=False)
        self.assertEqual(v["status"], "not_verified")

    def test_law_only_is_verified_not_calculated(self):
        law = [("get_law_section", {"number": "113"}, {"section": "113", "text": "two tax years ..."})]
        self.assertEqual(ai_verify.evaluate(law, [], "Carried forward two years (s.113).")["status"], "verified")

    def test_illustrative_example_is_not_a_legal_claim(self):
        # spec: illustrative amounts are not unverified tax calculations
        law = [("get_law_section", {"number": "9"}, {"section": "9", "text": "taxable income ..."})]
        v = ai_verify.evaluate(law, [], "Example: salary Rs 1,000,000 less allowance Rs 50,000 = Rs 950,000 (s.9).")
        self.assertEqual(v["status"], "verified")
        v = ai_verify.evaluate(law, [], "Allowances under s.9 are capped at 35% of taxable income.")
        self.assertEqual(v["status"], "partial")                 # a rate claim with no evidence

    def test_wrong_tax_year(self):
        call = _profile_call(salary_income=2_400_000)
        v = ai_verify.evaluate([call], [], "Rs 156,000", user_text="Recalculate for Tax Year 2025")
        self.assertEqual(v["status"], "partial")

    def test_cited_without_reading(self):
        v = ai_verify.evaluate([], [], "Under s.39(3) a cash loan is income.")
        self.assertEqual(v["status"], "insufficient")

    def test_no_tools_no_claims(self):
        self.assertIsNone(ai_verify.evaluate([], [], "Hello! Ask me a Pakistan tax question."))

    def test_years_and_sections_not_amounts(self):
        self.assertEqual(ai_verify._amounts("Tax year 2027, section 1000, 1,000 cc, Rs 25,000"), [25000])
        self.assertEqual(ai_verify._amounts("Rs 2 million and 50 lakh"), [2_000_000, 5_000_000])


class CardTests(TestCase):
    def test_profile_card_components_and_classification(self):
        call = _profile_call(salary_income=5_000_000, business_profit=15_000_000, profit_on_debt=2_000_000)
        c = ai_cards.profile_card(*call)
        self.assertEqual(c["amount"], 8_490_000)
        self.assertEqual((c["title"], c["subtitle"]), ("Individual Income Tax",
                                                       "Mixed Income — Non-Salaried Rates · 2026-2027"))
        labels = [e[0] for e in c["extra"]]
        self.assertIn("Profit on debt tax (s.7B)", labels)
        self.assertNotIn("Tax already deducted", labels)          # expected deduction is not shown as deducted
        self.assertEqual(c["nature"]["type"], "exact")
        self.assertEqual(c["link"], "/ai-tax-calculator/")

    def test_pending_balance_shown(self):
        c = ai_cards.profile_card(*_profile_call(salary_income=2_400_000))
        self.assertIn("—", [e[1] for e in c["extra"]])
        self.assertEqual(c["nature"]["type"], "exact")

    def test_build_has_no_duplicates(self):
        call = _profile_call(salary_income=2_400_000)
        cards = ai_cards.build([call, call])
        keys = [(c["title"], c["subtitle"], c["amount"]) for c in cards if c["type"] == "calc"]
        self.assertEqual(len(keys), len(set(keys)))


class CapabilityTests(SimpleTestCase):
    def test_registry_matches_tools(self):
        names = {t["name"] for t in agent_tools.TOOLS}
        self.assertEqual(set(ai_capabilities.TOOLS) - names, set(), "registry lists a tool that does not exist")
        self.assertEqual(names - set(ai_capabilities.TOOLS), set(), "a tool is missing from the registry")

    def test_prompt_states_limits(self):
        p = ai_views.CHAT_PAGE_PROMPT
        for words in ("You CANNOT", "Sindh Sales Tax on Services Act 2011", "Not live FBR verification",
                      "Do not ask for a CNIC"):
            self.assertIn(words, p)


class RegressionSetTests(SimpleTestCase):
    def test_twenty_questions_and_holdouts(self):
        ids = {c["id"] for c in ai_regression.CASES}
        for i in list(range(50, 67)) + [47, 48, 49]:
            self.assertIn(f"R{i}", ids)
        self.assertGreaterEqual(sum(1 for i in ids if i.startswith("V")), 9)

    def test_structural_check(self):
        case = {"card": 186000, "verify": ["calculated"]}
        good = {"verify": {"status": "calculated"}, "cards": [{"type": "calc", "amount": 186000}],
                "q_lang": "en", "a_lang": "en", "stop": "end_turn"}
        self.assertTrue(ai_regression.structural_check(case, good)[0])
        self.assertFalse(ai_regression.structural_check(case, {**good, "stop": "max_tokens"})[0])
        self.assertFalse(ai_regression.structural_check(case, {**good, "a_lang": "roman"})[0])
        self.assertFalse(ai_regression.structural_check(case, {**good, "cards": [good["cards"][0]] * 2})[0])
        self.assertFalse(ai_regression.structural_check({"card_subtitle_not": r"^Salary · "}, {
            **good, "cards": [{"type": "calc", "amount": 1, "subtitle": "Salary · 2026-2027"}]})[0])


class _Msg:
    def __init__(self, stop, blocks):
        from types import SimpleNamespace as N
        self.stop_reason = stop
        self.content = blocks
        self.usage = N(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0)


class _Stream:
    def __init__(self, msg):
        self.msg = msg
        self.text_stream = [b.text for b in msg.content if b.type == "text"]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


class StreamEndToEndTests(TestCase):
    """The chat pipeline with a scripted model: tool call -> answer -> cards + badge."""
    Q = ("A resident individual has Rs. 15 million in taxable business profit, Rs. 5 million in salary and Rs. 2 "
         "million in bank profit. Calculate the total tax for Tax Year 2027.")

    def _run(self, answer):
        import json
        from types import SimpleNamespace as N
        from unittest import mock
        tool = N(type="tool_use", id="t1", name="calculate_tax_profile",
                 input={"tax_year": "2026-2027", "salary_income": 5e6, "business_profit": 15e6, "profit_on_debt": 2e6})
        msgs = iter([_Msg("tool_use", [tool]), _Msg("end_turn", [N(type="text", text=answer)])])
        client = mock.Mock()
        client.messages.stream.side_effect = lambda **k: _Stream(next(msgs))
        with mock.patch.object(ai_views, "_client", return_value=client), \
                mock.patch.object(ai_views.ai_chats, "finish_turn", return_value=1):
            out = "".join(ai_views._stream_agent("sys", [{"role": "user", "content": self.Q}], user_msg=self.Q))
        ev = [json.loads(l[6:]) for l in out.split("\n") if l.startswith("data: ")]
        return next(e for e in ev if e["t"] == "cards")

    def test_before_wrong_total_is_blocked(self):
        c = self._run("**Total tax: Rs 9,299,000** — normal tax Rs 8,090,000, surcharge Rs 809,000 and Rs 400,000 "
                      "on bank profit.")
        self.assertEqual(c["verify"]["status"], "not_verified")
        self.assertFalse([x for x in c["items"] if x.get("amount") == 8_490_000])

    def test_after_correct_total_card_and_badge_agree(self):
        c = self._run("**Total tax liability: Rs 8,490,000.** Normal tax: Rs 1,610,000 + 45% × (Rs 20,000,000 − "
                      "Rs 5,600,000) = Rs 8,090,000 (clause (1), salary 25%). No s.4AB surcharge: FA2026 proviso for "
                      "an individual deriving salary income. s.7B tax on bank profit: 20% × Rs 2,000,000 = Rs 400,000. "
                      "Super tax Rs 0. Rs 8,090,000 + Rs 400,000 = Rs 8,490,000. The balance waits for the "
                      "confirmed s.149 and s.151 deductions.")
        self.assertEqual(c["verify"]["status"], "calculated")
        cards = [x for x in c["items"] if x.get("type") == "calc"]
        self.assertEqual([x["amount"] for x in cards], [8_490_000])
        self.assertEqual(cards[0]["title"], "Individual Income Tax")
        self.assertTrue(cards[0]["subtitle"].startswith("Mixed Income — Non-Salaried Rates"))