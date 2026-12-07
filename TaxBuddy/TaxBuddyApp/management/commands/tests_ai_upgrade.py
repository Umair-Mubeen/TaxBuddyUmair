"""
Legal-accuracy upgrade tests (no API calls). Expected figures are worked out by hand
from the statute text (law_texts/), not taken from AI answers.

    python manage.py test TaxBuddyApp.tests_ai_upgrade --settings=TaxBuddy.settings.local
"""
from datetime import date

from django.test import SimpleTestCase, TestCase

from TaxBuddyApp import ai_cards, ai_facts, cite_check as C, law_search as L, tax_engine as E, tax_profile as P
from TaxBuddyApp import tax_rates_verified as V

SAL27 = V.SALARY["2026-2027"][0]
BUS27 = V.BUSINESS["2026-2027"][0]
SL27 = {"salary": SAL27, "business": BUS27}


def profile(**kw):
    return P.compute_tax_profile(slabs=SL27, **kw)


# ── 1. slab tables, tax years 2021-2027 ──────────────────────────────────────
class SlabBoundaryTests(SimpleTestCase):
    """Tax at every band limit, by hand from the tables in the Ordinance."""

    CASES = {
        ("salary", "2026-2027"): {600_000: 0, 1_200_000: 6_000, 2_200_000: 116_000, 3_200_000: 316_000,
                                  4_100_000: 541_000, 5_600_000: 976_000, 7_000_000: 1_424_000,
                                  10_000_000: 2_474_000},
        ("salary", "2025-2026"): {1_200_000: 6_000, 2_200_000: 116_000, 3_200_000: 346_000, 4_100_000: 616_000,
                                  5_000_000: 931_000},
        ("salary", "2024-2025"): {1_200_000: 30_000, 2_200_000: 180_000, 3_200_000: 430_000, 4_100_000: 700_000},
        ("salary", "2023-2024"): {1_200_000: 15_000, 2_400_000: 165_000, 3_600_000: 435_000, 6_000_000: 1_095_000},
        ("salary", "2022-2023"): {1_200_000: 15_000, 2_400_000: 165_000, 3_600_000: 405_000, 6_000_000: 1_005_000,
                                  12_000_000: 2_955_000},
        ("business", "2026-2027"): {600_000: 0, 1_200_000: 90_000, 1_600_000: 170_000, 3_200_000: 650_000,
                                    5_600_000: 1_610_000, 6_000_000: 1_790_000},
        ("business", "2023-2024"): {800_000: 15_000, 1_200_000: 75_000, 2_400_000: 315_000, 3_000_000: 465_000,
                                    4_000_000: 765_000},
        ("business", "2022-2023"): {800_000: 10_000, 1_200_000: 60_000, 2_400_000: 270_000, 3_000_000: 405_000,
                                    4_000_000: 680_000, 6_000_000: 1_330_000},
    }

    def test_band_limits(self):
        for (kind, year), cases in self.CASES.items():
            rows, _src = V.table(kind, year)
            for income, expect in cases.items():
                self.assertEqual(E.slab_tax(income, rows)[0], expect, f"{kind} {year} at {income:,}")

    def test_one_rupee_above_limit(self):
        self.assertEqual(E.slab_tax(600_001, SAL27)[0], 0)          # 1% of Rs 1, rounded
        self.assertEqual(E.slab_tax(2_200_100, SAL27)[0], 116_020)

    def test_2021_and_2022_not_in_bundled_text(self):
        for y in ("2020-2021", "2021-2022"):
            rows, why = V.table("salary", y)
            self.assertIsNone(rows)
            self.assertIn("not quoted", why)

    def test_tables_are_quoted_in_the_ordinance(self):
        raw = open(L.os.path.join(L.LAW_DIR, "ito_2001.txt"), encoding="utf-8").read().replace(",", "")
        for fixed in (976000, 1424000, 616000, 700000, 1095000, 2955000, 1610000, 765000, 1330000):
            self.assertIn(str(fixed), raw, fixed)


# ── 2. regimes, 75% test, receipts vs profit ─────────────────────────────────
class RegimeTests(SimpleTestCase):
    def test_salary_75_percent_boundary(self):
        exactly_75 = profile(salary_income=3_000_000, business_profit=1_000_000)       # 75.0%
        self.assertEqual(exactly_75["result"]["rates_used"], "business")
        self.assertEqual(exactly_75["result"]["normal_tax"], 650_000 + round(.40 * 800_000))   # 970,000
        above = profile(salary_income=3_000_100, business_profit=1_000_000)            # 75.002%
        self.assertEqual(above["result"]["rates_used"], "salary")

    def test_receipts_are_not_profit(self):
        r = profile(salary_income=2_400_000, business_receipts=1_000_000)
        self.assertEqual(r["result"]["status"], "conditional")
        self.assertTrue(any("expenses" in m for m in r["missing"]))
        r2 = profile(salary_income=2_400_000, business_receipts=1_000_000, business_expenses=400_000)
        self.assertEqual(r2["result"]["normal_taxable_income"], 3_000_000)   # 80% salary → salaried rates
        self.assertEqual(r2["result"]["rates_used"], "salary")
        self.assertEqual(r2["result"]["normal_tax"], 116_000 + round(.20 * 800_000))   # 276,000

    def test_final_tax_income_stays_out(self):
        r = profile(salary_income=2_400_000, export_proceeds=1_000_000, pseb_registered=True, on_atl=True,
                    return_filed=True, wht_statements_filed=True, foreign_tax_credit_claimed=False,
                    tax_deducted_salary=156_000, tax_deducted_exports=2_500)
        res = r["result"]
        self.assertEqual(res["normal_taxable_income"], 2_400_000)
        self.assertEqual((res["normal_tax"], res["final_tax"], res["total_tax_liability"]), (156_000, 2_500, 158_500))
        self.assertEqual(res["balance_payable"], 0)
        self.assertEqual(res["status"], "exact")

    def test_surcharge_none_for_salaried_individual(self):
        r = profile(salary_income=12_000_000)
        self.assertEqual(r["result"]["surcharge"], 0)
        r = profile(business_profit=12_000_000)
        self.assertEqual(r["result"]["surcharge"], round(.10 * r["result"]["normal_tax"]))


# ── 3. s.154A ────────────────────────────────────────────────────────────────
class Section154ATests(SimpleTestCase):
    def test_pseb_and_other_rates(self):
        self.assertEqual(profile(export_proceeds=1_000_000, pseb_registered=True)["result"]["final_tax"], 2_500)
        self.assertEqual(profile(export_proceeds=1_000_000, pseb_registered=False)["result"]["final_tax"], 10_000)

    def test_pseb_rate_only_up_to_2029(self):
        r = P.compute_tax_profile(tax_year="2029-2030", export_proceeds=1_000_000, pseb_registered=True,
                                  slabs=SL27)
        self.assertEqual(r["result"]["final_tax"], 10_000)

    def test_not_on_atl_double_deduction_final_stays(self):
        # Batch 20 (re-validated): Tenth Schedule rule 10(ca) — no non-ATL increase for s.154A
        r = profile(export_proceeds=1_000_000, pseb_registered=True, on_atl=False, return_filed=True)
        res = r["result"]
        self.assertEqual(res["withholding"]["exports (s.154A)"]["expected"], 2_500)   # rule 10(ca), was 5,000
        self.assertIsNone(res["export_tax_deducted"])              # not confirmed: never treated as deducted
        self.assertEqual(res["final_tax"], 2_500)
        self.assertEqual(res["adjustable_credits"], 0)
        res = profile(export_proceeds=1_000_000, pseb_registered=True, on_atl=False, return_filed=True,
                      tax_deducted_exports=5_000)["result"]
        self.assertEqual((res["final_tax"], res["adjustable_credits"]), (2_500, 2_500))   # over-deduction credited
        self.assertIn("Tenth Schedule rule 10(ca)", r["law"])

    def test_condition_c_not_for_pseb(self):
        r = profile(export_proceeds=1_000_000, pseb_registered=True, sales_tax_returns_filed=False)
        self.assertEqual(r["result"]["final_tax"], 2_500)
        r = profile(export_proceeds=1_000_000, pseb_registered=False, sales_tax_returns_filed=False,
                    export_expenses=0)
        self.assertEqual(r["result"]["final_tax"], 0)              # not final: normal regime
        self.assertEqual(r["result"]["normal_taxable_income"], 1_000_000)

    def test_return_not_filed_or_opt_out_is_normal(self):
        for kw in ({"return_filed": False}, {"opt_out_154A": True}):
            r = profile(salary_income=2_400_000, export_proceeds=1_000_000, pseb_registered=True,
                        export_expenses=0, tax_deducted_exports=2_500, **kw)
            res = r["result"]
            self.assertEqual(res["final_tax"], 0)
            self.assertEqual(res["normal_taxable_income"], 3_400_000)
            self.assertEqual(res["rates_used"], "business")       # salary 70.6% ≤ 75%
            self.assertEqual(res["normal_tax"], 730_000)
            self.assertEqual(res["adjustable_credits"], 2_500)    # the bank's 0.25% becomes adjustable

    def test_pseb_unknown_is_conditional(self):
        r = profile(export_proceeds=1_000_000)
        self.assertEqual(r["result"]["status"], "conditional")
        self.assertEqual(r["result"]["alternatives"], {"if_pseb": 2_500, "if_not_pseb": 10_000})


# ── 4. conversation state ────────────────────────────────────────────────────
class CaseFactsTests(TestCase):          # empty test DB → verified statute tables
    def test_export_change_then_pseb_change_keeps_exports(self):
        ai_facts.begin(None)
        ai_facts.calculate_tax_profile(salary_income=2_400_000, export_proceeds=1_000_000, pseb_registered=True)
        ai_facts.calculate_tax_profile(export_proceeds=2_000_000)
        r = ai_facts.calculate_tax_profile(pseb_registered=False)
        self.assertEqual(r["facts_used"]["export_proceeds"], 2_000_000)
        self.assertEqual(r["facts_used"]["salary_income"], 2_400_000)
        self.assertEqual(r["result"]["final_tax"], 20_000)
        self.assertEqual(r["result"]["total_tax_liability"], 176_000)

    def test_update_and_clear(self):
        ai_facts.begin(None)
        ai_facts.update_case_facts(set={"salary_income": 1, "on_atl": True, "junk_key": 5})
        r = ai_facts.update_case_facts(clear=["on_atl"])
        self.assertEqual(r["facts"], {"salary_income": {"value": 1, "status": "confirmed"}})
        self.assertIn("salary_income: 1 [confirmed", ai_facts.summary())

    def test_hypothetical_branch_and_back_to_original(self):
        ai_facts.begin(None)
        ai_facts.calculate_tax_profile(salary_income=2_400_000, export_proceeds=1_000_000, pseb_registered=True)
        ai_facts.calculate_tax_profile(export_proceeds=2_000_000)                      # confirmed change
        what_if = ai_facts.calculate_tax_profile(pseb_registered=False, hypothetical=True)
        self.assertTrue(what_if["scenario"]["hypothetical"])
        self.assertEqual(what_if["scenario"]["hypothetical_facts"], ["pseb_registered"])
        self.assertEqual(what_if["result"]["final_tax"], 20_000)
        self.assertEqual(ai_facts.current("base")["pseb_registered"], True)            # real facts untouched
        back = ai_facts.calculate_tax_profile(switch_to="original")
        self.assertEqual(back["facts_used"]["export_proceeds"], 2_000_000)
        self.assertEqual(back["result"]["final_tax"], 5_000)                           # PSEB, 2M
        self.assertFalse(back["scenario"]["hypothetical"])

    def test_confirmed_change_inside_branch_also_updates_base(self):
        ai_facts.begin(None)
        ai_facts.update_case_facts(set={"salary_income": 2_400_000})
        ai_facts.update_case_facts(set={"pseb_registered": False}, hypothetical=True)
        ai_facts.update_case_facts(set={"tax_year": "2025-2026"})                     # user corrects a real fact
        self.assertEqual(ai_facts.current("base")["tax_year"], "2025-2026")
        self.assertEqual(ai_facts.current()["tax_year"], "2025-2026")

    def test_amounts_in_pakistani_units(self):
        ai_facts.begin(None)
        r = ai_facts.calculate_tax_profile(salary_income="24 lakh", export_proceeds="1 million",
                                           pseb_registered=True)
        self.assertEqual(r["result"]["normal_taxable_income"], 2_400_000)
        self.assertEqual(r["result"]["final_tax"], 2_500)


class CaseFactsDbTests(TestCase):
    def test_saved_on_the_chat(self):
        from TaxBuddyApp.models import AIConversation
        conv = AIConversation.objects.create(owner="o", cid="c1")
        ai_facts.begin(conv)
        ai_facts.update_case_facts(set={"export_proceeds": 2_000_000})
        ai_facts.begin(AIConversation.objects.get(pk=conv.pk))     # next turn
        self.assertEqual(ai_facts.current(), {"export_proceeds": 2_000_000})

    def test_no_leak_between_chats(self):
        from TaxBuddyApp.models import AIConversation
        a = AIConversation.objects.create(owner="user-a", cid="c1")
        b = AIConversation.objects.create(owner="user-b", cid="c1")
        ai_facts.begin(a)
        ai_facts.update_case_facts(set={"salary_income": 9_999_999})
        ai_facts.begin(AIConversation.objects.get(pk=b.pk))
        self.assertEqual(ai_facts.current(), {})

    def test_old_flat_format_is_read(self):
        from TaxBuddyApp.models import AIConversation
        conv = AIConversation.objects.create(owner="o", cid="c2", facts='{"salary_income": 100}')
        ai_facts.begin(conv)
        self.assertEqual(ai_facts.current(), {"salary_income": 100})


# ── 5. minimum tax, CGT, input tax: law text and engine ─────────────────────
class LawPointTests(SimpleTestCase):
    def text(self, book, sec):
        return " ".join(L.get_section(book, sec)["text"].split())

    def test_113_two_years_and_153_has_no_carry_forward(self):
        self.assertIn("[two] tax years immediately succeeding", self.text("ito", "113"))
        t153 = self.text("ito", "153")
        self.assertIn("shall be [minimum] tax", t153)
        self.assertNotIn("carried forward", t153)

    def test_sales_tax_input_rules(self):
        self.assertIn("ninety per cent of the output tax", self.text("sta", "8B"))
        self.assertIn("shall not apply in case of fixed assets", self.text("sta", "8B"))
        self.assertIn("fifty thousand rupees", self.text("sta", "73"))
        self.assertIn("fake invoices", self.text("sta", "8"))

    def test_cgt_acquisition_date_boundary(self):
        old = E.cgt_property("plot", "2024-06-30", 15_000_000, 10_000_000, disposal_date="2026-11-01")
        new = E.cgt_property("plot", "2024-07-01", 15_000_000, 10_000_000, disposal_date="2026-11-01")
        self.assertEqual(old["result"]["rate_percent"], 10)      # plot, held 2-3 years
        self.assertEqual(new["result"]["rate_percent"], 15)      # on/after 1 July 2024, ATL
        self.assertEqual(new["result"]["cgt"], 750_000)

    def test_cgt_property_types(self):
        for ptype, rate in (("plot", 10), ("constructed", 7.5), ("flat", 0)):
            r = E.cgt_property(ptype, "2022-01-01", 2, 1, disposal_date="2024-06-01")   # 2-3 years
            self.assertEqual(r["result"]["rate_percent"], rate, ptype)


# ── 6. citations and cards ───────────────────────────────────────────────────
class CitationTests(SimpleTestCase):
    def test_reference_must_be_retrieved_not_just_named_in_another_section(self):
        t = C.Tracker()
        t.add_tool("get_law_section", {"book": "ito", "number": "2"},
                   {"section": "2", "text": "(22) “final tax” means tax under section 169 and minimum tax s.113"})
        body_only = "Minimum tax is explained in section 113."
        self.assertEqual(C.check(body_only, t)[0], body_only)                     # mention: fine
        ans = "Minimum tax ...\n\n**Reference:** Section 113, Income Tax Ordinance 2001"   # (169 is a settled point)
        clean, bad = C.check(ans, t)
        self.assertIn("113", [n for _b, n, _e in bad])
        self.assertIn("could not be confirmed", clean)

    def test_non_existent_section_flagged(self):
        clean, bad = C.check("Tax under Section 241Z is ...", C.Tracker())
        self.assertIn("could not be confirmed", clean)

    def test_calc_card_must_match_answer(self):
        card = {"type": "calc", "amount": 366000}
        self.assertEqual(ai_cards.consistent([card], "Total tax Rs 158,500."), [])
        self.assertEqual(ai_cards.consistent([card], "Opt-out route: Rs 3,66,000."), [card])

    def test_law_card_only_when_cited(self):
        card = {"type": "law", "ref": "Section 2"}
        self.assertEqual(ai_cards.consistent([card], "See s.169 and s.113."), [])
        self.assertEqual(ai_cards.consistent([card], "Defined in section 2(22)."), [card])

    def test_profile_card(self):
        r = profile(salary_income=2_400_000, export_proceeds=1_000_000, pseb_registered=True)
        c = ai_cards.profile_card("calculate_tax_profile", {}, r, "en")
        self.assertEqual(c["amount"], 158_500)
        self.assertTrue(c["conditional"])


class RoundingAndAmountTests(SimpleTestCase):
    def test_half_rupee_rounds_up(self):
        self.assertEqual(E.slab_tax(600_050, SAL27)[0], 1)      # 1% of 50 = 0.50 → 1 (round() gives 0)

    def test_amount_words(self):
        for text, value in (("2.4 lakh", 240_000), ("1.5 crore", 15_000_000), ("500k", 500_000),
                            ("Rs. 2,400,000/-", 2_400_000), ("24,00,000", 2_400_000), ("10 lac", 1_000_000),
                            ("PKR 3.6M", 3_600_000)):
            self.assertEqual(E.parse_amount(text), value, text)
        with self.assertRaises(ValueError):
            E.parse_amount("two lakh")

    def test_zero_and_negative(self):
        self.assertEqual(profile(salary_income=0)["result"]["total_tax_liability"], 0)
        with self.assertRaises(E.EngineError):
            profile(salary_income=-5)