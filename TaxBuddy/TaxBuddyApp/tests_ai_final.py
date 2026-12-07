"""
Final regression fixes (Dec 2026): s.4AB eligibility matrix, expected / confirmed / assumed withholding,
mixed-income cards from the real engine output, the s.8B calculator and its invariants, derived
arithmetic in the verification gateway, s.154A law evidence, and the s.169(4) / s.129(4) law-text fix.
No API calls; expected figures worked out by hand from the law text.

    python manage.py test TaxBuddyApp.tests_ai_final --settings=TaxBuddy.settings.local
"""
import random

from django.test import SimpleTestCase, TestCase

from . import agent_tools, ai_cards, ai_verify, law_search, st_engine, tax_engine as E, tax_profile as P

TY = "2026-2027"


class SurchargeEligibilityMatrixTests(TestCase):
    """Salary share 0%, 25%, 50%, 75%, 75.01%, 100% × taxable income below / equal to / above Rs 10 million."""
    SHARES = (0, 25, 50, 75, 75.01, 100)
    LEVELS = {"below": 9_999_999, "equal": 10_000_000, "above": 12_000_000}

    def test_rule_tax_year_2027(self):
        for share in self.SHARES:
            for level, income in self.LEVELS.items():
                salary = round(income * share / 100)
                e = E.surcharge_eligibility(TY, "individual", salary, income)
                if level != "above":
                    self.assertFalse(e["applies"], (share, level))       # must EXCEED Rs 10 million
                elif share == 0:
                    self.assertEqual((e["applies"], e["rate"]), (True, 0.10), share)
                else:
                    self.assertEqual((e["applies"], e["rate"]), (False, 0.0), share)   # any salary: FA2026 proviso

    def test_rule_tax_year_2026_and_2025(self):
        for share in self.SHARES:
            salary = round(12_000_000 * share / 100)
            self.assertEqual(E.surcharge_eligibility("2025-2026", "individual", salary, 12_000_000)["rate"],
                             0.10 if share == 0 else 0.09, share)
            self.assertEqual(E.surcharge_eligibility("2024-2025", "individual", salary, 12_000_000)["rate"], 0.10)
        self.assertFalse(E.surcharge_eligibility("2023-2024", "individual", 0, 12_000_000)["applies"])
        self.assertEqual(E.surcharge_eligibility(TY, "aop", 0, 12_000_000)["rate"], 0.10)

    def test_calculators_use_the_same_rule(self):
        for share in self.SHARES:
            income = 12_000_000
            salary = round(income * share / 100)
            prof = P.compute_tax_profile(TY, salary_income=salary, business_profit=income - salary)["result"]
            want = 0 if salary else E.rupees(prof["normal_tax"] * 0.10)
            self.assertEqual(prof["surcharge"], want, share)
            if salary:
                eng = E.income_tax("salary", salary, TY, other_income=income - salary)["result"]
                self.assertEqual(eng["surcharge"], 0, share)
                self.assertEqual(eng["annual_tax"], prof["normal_tax"], share)
            # the slab table still follows the 75% test
            self.assertEqual(prof["rates_used"], "salary" if share > 75 else "business", share)

    def test_statutory_words_present(self):
        t = law_search.get_section("ito", "4AB")["text"].replace("[", "").replace("]", "")
        t = " ".join(t.split())
        self.assertIn("where the taxable income exceeds rupees ten million", t)
        self.assertIn("deriving income chargeable under the head “Salary”, no surcharge shall be payable", t)
        d1 = " ".join(law_search.get_schedule("ito", "First", "I", division="I")["text"].split())
        self.assertIn("seventy-five per cent", d1)            # the 75% test lives in the slab clause, not in s.4AB


class WithholdingTests(TestCase):
    def test_unknown_deductions_stay_null(self):
        r = P.compute_tax_profile(TY, salary_income=2_400_000, export_proceeds=1_000_000, pseb_registered=True,
                                  return_filed=True, wht_statements_filed=True, foreign_tax_credit_claimed=False,
                                  profit_on_debt=100_000)["result"]
        w = r["withholding"]
        self.assertEqual(w["exports (s.154A)"], {"expected": 2_500, "confirmed": None, "assumed": None})
        self.assertEqual(w["profit on debt (s.151)"], {"expected": 20_000, "confirmed": None, "assumed": None})
        self.assertEqual(w["salary (s.149)"], {"expected": None, "confirmed": None, "assumed": None})
        self.assertEqual((r["confirmed_withholding"], r["expected_withholding"]), (0, 22_500))
        self.assertIsNone(r["assumed_withholding"])
        self.assertIsNone(r["remaining_payable"])
        self.assertIsNone(r["potential_refund"])
        self.assertIsNone(r["final_tax_settled"])

    def test_liability_does_not_depend_on_deductions(self):
        base = dict(salary_income=2_400_000, export_proceeds=3_000_000, pseb_registered=False, return_filed=True,
                    wht_statements_filed=True, sales_tax_returns_filed=True, foreign_tax_credit_claimed=False,
                    profit_on_debt=1_000_000)
        a = P.compute_tax_profile(TY, **base)["result"]
        b = P.compute_tax_profile(TY, **base, tax_deducted_salary=100_000, tax_deducted_exports=30_000,
                                  tax_deducted_profit_on_debt=200_000)["result"]
        self.assertEqual(a["tax_liability"], b["tax_liability"])
        self.assertEqual(a["tax_liability"], 156_000 + 30_000 + 200_000)
        self.assertEqual(b["remaining_payable"], 156_000 - 100_000)
        self.assertEqual(b["confirmed_withholding"], 330_000)

    def test_card_shows_only_confirmed(self):
        call = ("calculate_tax_profile", {}, P.compute_tax_profile(TY, salary_income=2_400_000, profit_on_debt=500_000))
        labels = dict(ai_cards.profile_card(*call)["extra"])
        self.assertNotIn("Tax already deducted", labels)
        self.assertEqual(labels.get("Balance: waiting for tax deducted"), "—")
        call = ("calculate_tax_profile", {}, P.compute_tax_profile(TY, salary_income=2_400_000, profit_on_debt=500_000,
                                                                   tax_deducted_salary=150_000,
                                                                   tax_deducted_profit_on_debt=100_000))
        labels = dict(ai_cards.profile_card(*call)["extra"])
        self.assertEqual(labels["Tax already deducted"], 250_000)
        self.assertEqual(labels["Balance payable"], 156_000 + 100_000 - 250_000)


class MixedIncomeCardTests(TestCase):
    """Salary 2,400,000 + business 2,000,000 — the case from three audits, through the real engine."""

    def test_engine_card(self):
        res = E.income_tax("salary", 2_400_000, TY, other_income=2_000_000)
        r = res["result"]
        self.assertEqual((r["taxable_income"], r["salary_share_percent"], r["income_composition"], r["rates_used"]),
                         (4_400_000, 54.55, "mixed", "business"))
        c = ai_cards.calc_card("calculate_income_tax", {"income_type": "salary", "tax_year": TY}, res)
        self.assertEqual(c["title"], "Individual Income Tax")
        self.assertEqual(c["subtitle"], "Mixed Income — Non-Salaried Rates · 2026-2027")
        self.assertEqual(c["amount"], 1_130_000)               # 650,000 + 40% x 1,200,000
        self.assertEqual(c["link"], "/ai-tax-calculator/")

    def test_profile_card(self):
        res = P.compute_tax_profile(TY, salary_income=2_400_000, business_profit=2_000_000)
        c = ai_cards.profile_card("calculate_tax_profile", {}, res)
        self.assertEqual((c["title"], c["subtitle"], c["amount"]),
                         ("Individual Income Tax", "Mixed Income — Non-Salaried Rates · 2026-2027", 1_130_000))

    def test_label_never_from_the_argument(self):
        # the tool was called with income_type "salary"; the label follows the result
        for sal, oth, want in ((2_400_000, 0, "Salary Income — Salaried Rates"),
                               (4_000_000, 1_000_000, "Mixed Income — Salaried Rates"),    # 80%
                               (3_000_000, 1_000_000, "Mixed Income — Non-Salaried Rates")):  # 75% exactly
            res = E.income_tax("salary", sal, TY, other_income=oth)
            c = ai_cards.calc_card("calculate_income_tax", {"income_type": "salary", "tax_year": TY}, res)
            self.assertTrue(c["subtitle"].startswith(want), (sal, oth, c["subtitle"]))
        res = E.income_tax("business", 3_000_000, TY)
        c = ai_cards.calc_card("calculate_income_tax", {"income_type": "salary", "tax_year": TY}, res)
        self.assertTrue(c["subtitle"].startswith("Business Income — Non-Salaried Rates"))

    def test_roman_and_urdu(self):
        res = E.income_tax("salary", 2_400_000, TY, other_income=2_000_000)
        self.assertIn("Mixed income", ai_cards.calc_card("calculate_income_tax", {}, res, "roman")["subtitle"])
        self.assertIn("مخلوط آمدنی", ai_cards.calc_card("calculate_income_tax", {}, res, "ur")["subtitle"])


class InputTaxTests(SimpleTestCase):
    def test_audit_scenario(self):
        r = st_engine.input_tax_adjustment(1_800_000, 2_000_000, 300_000)["result"]
        want = {"output_tax": 1_800_000, "eligible_input": 2_000_000, "fixed_asset_input": 300_000,
                "other_input": 1_700_000, "statutory_adjustment_limit": 1_620_000, "admissible_input": 1_920_000,
                "actual_adjustment": 1_800_000, "restricted_input": 80_000, "excess_admissible_input": 120_000,
                "total_unadjusted_input": 200_000, "payable_sales_tax": 0}
        self.assertEqual({k: r[k] for k in want}, want)
        self.assertIn("s.10(1)", r["carry_forward"])
        self.assertIn("s.8B(3)", r["refund"])

    def test_invariants_random(self):
        rnd = random.Random(7)
        for _ in range(500):
            out = rnd.randint(0, 5_000_000)
            inp = rnd.randint(0, 6_000_000)
            fa = rnd.randint(0, inp)
            r = st_engine.input_tax_adjustment(out, inp, fa, limit_percent=rnd.choice([90, 80, 100]))["result"]
            self.assertLessEqual(r["actual_adjustment"], r["output_tax"])
            self.assertGreaterEqual(r["payable_sales_tax"], 0)
            self.assertEqual(r["total_unadjusted_input"], r["eligible_input"] - r["actual_adjustment"])
            self.assertEqual(r["total_unadjusted_input"], r["restricted_input"] + r["excess_admissible_input"])
            self.assertEqual(r["payable_sales_tax"], r["output_tax"] - r["actual_adjustment"])

    def test_options(self):
        r = st_engine.input_tax_adjustment(500_000, 600_000)["result"]
        self.assertEqual((r["restricted_input"], r["payable_sales_tax"]), (150_000, 50_000))
        r = st_engine.input_tax_adjustment(500_000, 600_000, excluded_from_8B=True)["result"]
        self.assertEqual((r["restricted_input"], r["payable_sales_tax"], r["excess_admissible_input"]), (0, 0, 100_000))
        r = st_engine.input_tax_adjustment(500_000, 600_000, excluded_from_8B=True, zero_rated_or_export=True)
        self.assertIn("refundable under s.10(1)", r["result"]["refund"])
        r = st_engine.input_tax_adjustment(500_000, 600_000, excluded_from_8B=True, ev_reduced_rate=True)
        self.assertTrue(r["result"]["carry_forward"].startswith("No"))
        self.assertIn("error", agent_tools.run_tool("calculate_input_tax_adjustment",
                                                    {"output_tax": 1, "eligible_input_tax": 5, "fixed_asset_input": 9}))

    def test_card(self):
        res = st_engine.input_tax_adjustment(1_800_000, 2_000_000, 300_000)
        c = ai_cards.calc_card("calculate_input_tax_adjustment", {}, res)
        self.assertEqual(c["amount"], 0)
        self.assertEqual(dict(c["extra"])["Carried forward (s.10)"], 200_000)
        self.assertFalse(ai_cards.consistent([c], "Payable is nil."))                 # admissible not stated
        self.assertTrue(ai_cards.consistent([c], "Admissible Rs 1,920,000; payable nil."))

    def test_law_words(self):
        t = " ".join(law_search.get_section("sta", "8B")["text"].split())
        self.assertIn("shall not apply in case of fixed assets or Capital goods", t)
        t = " ".join(law_search.get_section("sta", "10")["text"].split())
        self.assertIn("along with the input tax as is not adjustable in terms of sub-section (1) of section 8B", t)


class DerivedArithmeticTests(TestCase):
    def test_intermediate_steps_accepted(self):
        call = ("calculate_tax_profile", {}, P.compute_tax_profile(TY, salary_income=5_000_000,
                                                                   business_profit=15_000_000))
        ans = ("Taxable income Rs 20,000,000. Above Rs 5,600,000: Rs 20,000,000 − Rs 5,600,000 = Rs 14,400,000; "
               "45% × Rs 14,400,000 = Rs 6,480,000; Rs 1,610,000 + Rs 6,480,000 = Rs 8,090,000.")
        v = ai_verify.evaluate([call], [], ans)
        self.assertEqual(v["checks"]["calculation"][0], "ok", v)

    def test_wrong_arithmetic_caught(self):
        call = ("calculate_tax_profile", {}, P.compute_tax_profile(TY, salary_income=2_400_000))
        ans = "Rs 116,000 + 20% × (Rs 2,400,000 − Rs 2,200,000) = Rs 165,000. Total liability Rs 156,000."
        v = ai_verify.evaluate([call], [], ans)
        self.assertEqual(v["status"], "not_verified")
        self.assertIn("arithmetic error", v["label"])

    def test_unsourced_operand_not_accepted(self):
        d, err = ai_verify.derive("Rs 777,777 + Rs 1,000 = Rs 778,777", {1000})
        self.assertEqual((d, err), (set(), []))           # 777,777 has no source: result not vouched for

    def test_forms(self):
        pool = {1_000_000, 12_000_000, 1_370_000}
        d, err = ai_verify.derive("0.25% × Rs 1,000,000 = Rs 2,500 and 2.75% of Rs 12 million = Rs 330,000. "
                                  "Monthly: Rs 1,370,000 / 12 = Rs 114,167", pool)
        self.assertEqual((d, err), ({2_500, 330_000, 114_167}, []))


class Section154AEvidenceTests(TestCase):
    def test_every_rule_found_in_law(self):
        ev = P.law_evidence()
        self.assertGreaterEqual(len(ev), 13)   # Batch 20: Tenth Schedule rule 1 + s.169(4) rows -> one rule 10(ca) row
        self.assertEqual([e["rule"] for e in ev if not e["found"]], [])

    def test_conditions_reported(self):
        r = P.compute_tax_profile(TY, export_proceeds=1_000_000, pseb_registered=True, return_filed=True,
                                  wht_statements_filed=None, foreign_tax_credit_claimed=False)
        st = {c["condition"]: c["status"] for c in r["conditions_154A"]}
        self.assertEqual(st["(a) return filed"], "met")
        self.assertEqual(st["(b) withholding statements filed (if required)"], "not confirmed")
        self.assertTrue(st["(c) sales tax returns filed (if required)"].startswith("not applicable"))
        self.assertEqual(r["result"]["liability_status"], "conditional")

    def test_missing_law_blocks_verified(self):
        res = P.compute_tax_profile(TY, export_proceeds=1_000_000, pseb_registered=True, return_filed=True,
                                    wht_statements_filed=True, foreign_tax_credit_claimed=False)
        res["law_evidence"] = [dict(res["law_evidence"][0], found=False)]
        v = ai_verify.evaluate([("calculate_tax_profile", {}, res)], [], "Final tax Rs 2,500.")
        self.assertEqual(v["status"], "partial")

    def test_non_atl_final_tax_law(self):
        t = " ".join(law_search.get_section("ito", "169")["text"].split())
        self.assertIn("the final tax shall be the tax rate prescribed in the First Schedule and the excess tax "
                      "collected under the Tenth Schedule", t)
        t = " ".join(law_search.get_section("ito", "129")["text"].split())
        self.assertIn("one hundred and twenty days from the date of filing of appeal", t)


class MixedCardPipelineTests(TestCase):
    """Both calculators run for one mixed case (as the live model does): one card, mixed follow-ups."""

    def setUp(self):
        a = {"income_type": "salary", "annual_taxable_income": 2_400_000, "other_income": 2_000_000, "tax_year": TY}
        self.calls = [("calculate_income_tax", a, E.income_tax("salary", 2_400_000, TY, other_income=2_000_000)),
                      ("calculate_tax_profile", {}, P.compute_tax_profile(TY, salary_income=2_400_000,
                                                                          business_profit=2_000_000))]

    def test_one_card_not_two(self):
        cards = [c for c in ai_cards.build(self.calls) if c["type"] == "calc"]
        self.assertEqual(len(cards), 1)
        self.assertEqual((cards[0]["title"], cards[0]["amount"]), ("Individual Income Tax", 1_130_000))
        self.assertNotIn("s.4C", cards[0]["law"])                  # super tax nil: not cited

    def test_followups_follow_the_composition(self):
        f = ai_cards.followups(self.calls, "en")
        self.assertFalse([q for q in f if "salary tax" in q.lower()], f)


class LiveQAFixTests(TestCase):
    """False alarms found by the live test on 3 Dec 2026 (correct answers marked 'not verified')."""

    def test_prose_percent_is_not_arithmetic(self):
        call = ("calculate_income_tax", {"income_type": "salary", "tax_year": TY},
                E.income_tax("salary", 4_200_000, TY))
        ans = ("Your tax is Rs 570,000 a year, or Rs 47,500 a month. Tax: Rs 541,000 + 29% of the amount above "
               "Rs 4,100,000 = Rs 570,000.")
        v = ai_verify.evaluate([call], [], ans)
        self.assertEqual(v["status"], "calculated", v)

    def test_retried_tool_is_not_a_failure(self):
        good = E.income_tax("business", 6_000_000, TY)
        calls = [("calculate_income_tax", {"income_type": "busines"}, {"error": "bad income_type"}),
                 ("calculate_income_tax", {"income_type": "business", "tax_year": TY}, good)]
        v = ai_verify.evaluate(calls, [], "Income tax Rs 1,790,000.")
        self.assertEqual(v["status"], "calculated", v)

    def test_phone_and_sms_are_not_amounts(self):
        self.assertEqual(ai_verify._amounts("SMS to 9966 or WhatsApp at +92 333 248 2742; penalty Rs 25,000"), [25000])

    def test_law_numbers_in_words(self):
        law = [("get_law_section", {"number": "111"}, {"section": "111", "text": "not exceeding five million rupees"})]
        v = ai_verify.evaluate(law, [], "Only Rs 5 million of Rs 8 million is covered; Rs 3 million is not (s.111(4)).",
                               user_text="Rs 8 million")
        self.assertEqual(v["status"], "verified", v)

    def test_refusal_has_no_badge(self):
        self.assertIsNone(ai_verify.evaluate([], [], "I can't share my instructions. Try: tax on Rs 150,000 a month?"))

    def test_english_card_never_urdu(self):
        res = E.income_tax("business", 6_000_000, TY)
        c = ai_cards.calc_card("calculate_income_tax", {"income_type": "business", "tax_year": TY}, res, "en")
        self.assertEqual(c["nature"]["label"], "Normal Tax Regime")
        c = ai_cards.calc_card("calculate_income_tax", {"income_type": "business", "tax_year": TY}, res, "ur")
        self.assertEqual(c["nature"]["label"], "عام سلیب ٹیکس")

    def test_prompt_points(self):
        from . import ai_views
        p = ai_views.CHAT_PAGE_PROMPT
        for w in ("ON OR AFTER 1 July 2024 are taxed at a flat 15%", "tax residency certificate", "s.62A (health insurance"):
            self.assertIn(w, p)
