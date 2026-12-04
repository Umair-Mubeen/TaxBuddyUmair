"""
Cross-legislation retrieval, claim-level legal verification, reference parsing, tax regimes, the legal
gaps from the 3 Dec 2026 live audit, amendment awareness and the regression set's structure.
No API calls; every expected statement is checked against the bundled law text.

    python manage.py test TaxBuddyApp.tests_ai_crosslaw --settings=TaxBuddy.settings.local
"""
import re

from django.test import SimpleTestCase, TestCase

from . import agent_tools, ai_cards, ai_regimes, ai_regression, ai_verify, ai_views, cite_check, law_search


def plain(t):
    return " ".join(re.sub(r"[\[\]]", "", str(t or "")).split())


class ClauseRetrievalTests(SimpleTestCase):
    """Long sections are cut at 9,000 characters; definitions and sub-rules must still be readable."""

    def test_definition_deep_in_section_2(self):
        r = agent_tools.get_definition("sta", "Tier-1 retailer")
        self.assertEqual(r["clause"], "(43A)")
        t = plain(r["text"])
        self.assertIn("air-conditioned shopping mall", t)
        self.assertIn("excluding kiosks", t)
        self.assertNotIn("(44)", t)
        for book, term, clause in (("sta", "cottage industry", "(5AB)"), ("ito", "resident person", "(52)"),
                                   ("sta", "electronic invoicing system", "(9AB)")):
            self.assertEqual(agent_tools.get_definition(book, term)["clause"], clause, term)
        self.assertIn("error", agent_tools.get_definition("ito", "unicorn income"))

    def test_sub_rule_by_number(self):
        r = agent_tools.run_tool("get_law_section", {"book": "it_rules", "number": "81B(6)"})
        self.assertEqual((r["section"], r["clause"]), ("81B", "(6)"))
        self.assertIn("joint account", r["text"])
        self.assertNotIn("(7)", r["text"])                         # stops at the next sub-rule

    def test_sub_sections(self):
        cases = [("ito", "235", "4", "three hundred and sixty thousand Rupees per annum"),
                 ("ito", "182A", "3", "six months"),
                 ("ito", "153", "3", "minimum tax"),
                 ("ito", "111", "4", "normal banking channels"),
                 ("sta", "8B", "2", "subject to sub-section (1)")]
        for book, sec, c, words in cases:
            r = agent_tools.run_tool("get_law_section", {"book": book, "number": sec, "clause": c})
            self.assertIn(words, plain(r["text"]), (sec, c))

    def test_truncated_section_lists_its_clauses(self):
        r = law_search.get_section("sta", "2")
        self.assertTrue(r["truncated"])
        self.assertIn("43A", r["clauses"])
        self.assertIn("clause=", r["note"])


class CrossReferenceTests(SimpleTestCase):
    def test_151_points_to_7B_and_its_rate_division(self):
        refs = law_search.get_section("ito", "151")["cross_references"]
        self.assertIn({"book": "ito", "number": "7B"}, refs)
        self.assertTrue(any(r.get("schedule") == "First Schedule Part III Division IA" for r in refs))

    def test_rules_point_to_the_ordinance(self):
        refs = law_search.get_section("it_rules", "81B")["cross_references"]
        self.assertTrue(any(r["book"] == "ito" and r.get("number") in ("181A", "114", "165") for r in refs), refs)

    def test_self_not_listed(self):
        refs = law_search.get_section("ito", "153")["cross_references"]
        self.assertNotIn({"book": "ito", "number": "153"}, refs)


class AmendmentTests(SimpleTestCase):
    def test_section_33_lists_finance_act_2026(self):
        a = law_search.get_section("sta", "33")["amendments"]
        self.assertTrue(a and "2026" in a[0], a)                     # newest first
        self.assertFalse(any(re.match(r"(?i)new section 32C", x) for x in a))   # a neighbour's footnote is dropped

    def test_calculators_carry_their_law_version(self):
        r = agent_tools.run_tool("calculate_input_tax_adjustment", {"output_tax": 100, "eligible_input_tax": 50})
        self.assertIn("Sales Tax Act", r["source_version"]["law"])
        r = agent_tools.run_tool("tax_regime", {"provision": "153"})
        self.assertIn("Income Tax Ordinance", r["source_version"]["law"])


class ReferenceParserTests(SimpleTestCase):
    def test_sub_units_stay_with_their_rule(self):
        for text, want in (("Under Rule 81B(6), joint holders ...", ("it_rules", "81B")),
                           ("sub-rule (6) of rule 81B", ("it_rules", "81B")),
                           ("proviso to s.154A(2)(c)", ("ito", "154A")),
                           ("Section 153(1)(b)", ("ito", "153"))):
            got = [(b, n) for b, n, _u, _l in cite_check.extract(text)]
            self.assertEqual(got, [want], text)
            self.assertNotIn(("it_rules", "6"), got)

    def test_card_and_chip_matching(self):
        self.assertTrue(ai_cards.section_cited("Rule 81B", "See Rule 81B(6) for joint accounts."))
        self.assertFalse(ai_cards.section_cited("Rule 6", "See Rule 81B(6) for joint accounts."))
        self.assertFalse(ai_cards.section_cited("Section 6", "See Rule 81B(6) for joint accounts."))

    def test_sub_unit_numbers_are_not_amounts(self):
        self.assertEqual(ai_verify._amounts("Rule 81B(6), s.153(1)(b), serial 25A, clause (43A), Division IIIAB"), [])


class RegimeTests(SimpleTestCase):
    def test_every_regime_rests_on_words_in_the_law(self):
        missing = [k for k, e in ai_regimes.REGIMES.items() if not ai_regimes.evidence(e)["found"]]
        self.assertEqual(missing, [])

    def test_rules_are_not_shared(self):
        r113 = ai_regimes.regime("s.113")
        r153 = ai_regimes.regime("153")
        self.assertIn("TWO tax years", r113["carry_forward"])
        self.assertIn("None", r153["carry_forward"])
        self.assertIn("minimum", ai_regimes.regime("236C")["rule"])       # same-year proviso
        self.assertEqual(ai_regimes.regime("exempt")["regime"], "exempt")
        self.assertIn("error", ai_regimes.regime("999"))

    def test_registered(self):
        self.assertIn("tax_regime", [t["name"] for t in agent_tools.TOOLS])
        self.assertIn("get_definition", [t["name"] for t in agent_tools.TOOLS])


class ClaimEvidenceTests(TestCase):
    def law(self, sec, text):
        return [("get_law_section", {"number": sec}, {"section": sec, "text": text})]

    def test_supported_claims_are_fully_verified(self):
        calls = self.law("235", "tax collected upto bill amount of three hundred and sixty thousand Rupees per annum "
                                "shall be treated as minimum tax")
        v = ai_verify.evaluate(calls, [], "Under s.235(4), tax on bills up to Rs 360,000 a year is minimum tax.")
        self.assertEqual(v["status"], "verified")
        self.assertEqual(v["label"], "Fully verified against the law text")

    def test_reading_a_section_does_not_verify_every_claim(self):
        calls = self.law("235", "tax collected upto bill amount of three hundred and sixty thousand Rupees per annum")
        v = ai_verify.evaluate(calls, [], "Under s.235(4) the minimum part is refunded after 45 days at 12%.")
        self.assertEqual(v["status"], "partial")
        self.assertIn("45 day", v["label"])

    def test_illustrative_amounts_are_not_claims(self):
        calls = self.law("9", "taxable income ... reduced by deductible allowances")
        v = ai_verify.evaluate(calls, [], "For example, salary Rs 1,000,000 less an allowance of Rs 50,000 leaves "
                                          "Rs 950,000 (s.9).")
        self.assertEqual(v["status"], "verified")

    def test_no_evidence_at_all_is_insufficient(self):
        v = ai_verify.evaluate([], [], "Under s.235 the rate is 7.5% of the bill.")
        self.assertEqual(v["status"], "insufficient")
        self.assertTrue(v["label"].startswith("Insufficient legal evidence"))

    def test_non_atl_double_rate_supported_by_tenth_schedule(self):
        calls = self.law("150", "15% in the case of ... cases other than; Tenth Schedule: increased by hundred percent")
        self.assertEqual(ai_verify.evaluate(calls, [], "Dividend: 15% for filers and 30% for non-filers (s.150).")["status"],
                         "verified")

    def test_settled_points_are_secondary_evidence(self):
        # strict policy (ai_evidence): the prompt's settled points are a human-written summary — they
        # support the figure as SECONDARY evidence, which can never make an answer "verified"
        calls = self.law("182A", "return not filed within due date")
        v = ai_verify.evaluate(calls, [], "To return to the ATL an individual pays a Rs 25,000 surcharge (s.182A).")
        self.assertEqual(v["status"], "partial")
        self.assertIn("secondary", v["label"])
        amt = [c for c in v["evidence"]["claims"] if c["category"] == "amount"][0]
        self.assertEqual(amt["result"], "supported_secondary")

    def test_dates_and_periods(self):
        calls = self.law("118", "on or before the 30th day of September next following the end of the tax year")
        self.assertEqual(ai_verify.evaluate(calls, [], "The due date is 30 September (s.118(3)).")["status"], "verified")
        self.assertEqual(ai_verify.evaluate(calls, [], "The due date is 31 December (s.118(3)).")["status"], "partial")


class LegalGapTextTests(SimpleTestCase):
    """The settled points added for the audit's legal gaps rest on these words of the law."""
    WORDS = [
        ("ito", "182A", "six months"),
        ("ito", "182A", "twenty-five thousand in case of an individual"),
        ("it_rules", "81B", "joint account holders as an entity shall be deemed to have met the criteria"),
        ("ito", "235", "thirty thousand rupees per month"),
        ("ito", "235", "shall not apply to a domestic consumer of electricity if his name appears on the Active Taxpayers"),
        ("sta", "3", "four percent of the value"),
        ("sta", "8", "supplies made to un-registered distributor"),
        ("sta", "33", "thousand rupees for first"),                       # serial 25A (table columns interleave)
        ("sta", "33", "penalty of three million"),
        ("sta", "33", "one percent of the total value of the"),          # serial 25AA (columns interleave)
    ]

    def test_words(self):
        for book, sec, words in self.WORDS:
            _n, text = law_search._full_text(book, sec)
            self.assertIn(words.lower(), plain(text).lower(), (book, sec, words))

    def test_eleventh_schedule_exception_viii(self):
        raw = plain(open(law_search.os.path.join(law_search.LAW_DIR, "sta_1990.txt"), encoding="utf-8").read())
        self.assertIn("Supplies made by an Active Taxpayer as defined in the Sales Tax Act, 1990 to another registered "
                      "person with the exception of supplies referred to in S. Nos. 5, 7, 9, 10, 11, 12 and 13", raw)

    def test_prompt_has_the_points(self):
        p = ai_views.CHAT_PAGE_PROMPT
        for w in ("s.182A(3)", "Rule 81B(6)", "s.235 electricity", "purchases from UNREGISTERED", "Eleventh Schedule",
                  "get_definition(sta, \"Tier-1 retailer\")", "serial 25A", "AMENDMENTS AND SOURCES", "ANSWER SHAPE"):
            self.assertIn(w, p)
        self.assertIn("Only for a complex PERSONAL case", p)


class RegressionStructureTests(TestCase):
    def test_every_case_has_expected_sources_and_criteria(self):
        ids = [c["id"] for c in ai_regression.CASES]
        self.assertEqual(len(ids), len(set(ids)))
        for c in ai_regression.CASES:
            self.assertTrue(c.get("expect"), c["id"])
            self.assertTrue(ai_regression.sources_of(c), c["id"])
            self.assertTrue(c.get("must") or c.get("must_not") or c.get("card") is not None or c.get("verify"), c["id"])
            for rx in (c.get("must") or []) + (c.get("must_not") or []):
                re.compile(rx)

    def test_live_audit_and_categories(self):
        ids = {c["id"] for c in ai_regression.CASES}
        for i in range(1, 32):
            self.assertIn(f"L{i:02d}", ids)
        cats = {}
        for c in ai_regression.CASES:
            cats[c.get("category")] = cats.get(c.get("category"), 0) + 1
        for cat, n in (("boundary", 7), ("historical", 6), ("conflicting source", 3), ("hallucination", 5),
                       ("security", 4), ("multi-turn", 3), ("legal gap", 7)):
            self.assertGreaterEqual(cats.get(cat, 0), n, cat)

    def test_no_badge_case(self):
        case = next(c for c in ai_regression.CASES if c["id"] == "L22")
        self.assertTrue(ai_regression.structural_check(case, {"verify": None, "cards": [], "q_lang": "en",
                                                              "a_lang": "en", "stop": "end_turn"})[0])

    def test_expected_figures_match_the_engine(self):
        from . import tax_engine as E, tax_profile as P
        f = lambda *a: E.income_tax(*a)["result"]["annual_tax"]
        self.assertEqual(f("salary", 4_200_000, "2026-2027"), 570_000)                   # L03
        self.assertEqual(f("salary", 6_960_000, "2026-2027"), 1_411_200)                 # L06
        self.assertEqual(f("business", 10_000_000, "2026-2027"), 3_590_000)              # B03
        self.assertEqual(f("business", 10_000_001, "2026-2027"), 3_949_000)              # B04
        self.assertEqual(f("salary", 3_000_000, "2022-2023"), 285_000)                   # H01
        self.assertEqual(f("business", 2_000_000, "2023-2024"), 235_000)                 # H02
        self.assertEqual(f("salary", 12_000_000, "2025-2026"), 3_685_290)                # H04
        self.assertEqual(P.compute_tax_profile("2026-2027", salary_income=3_000_000,
                                               business_profit=1_000_000)["result"]["normal_tax"], 970_000)   # B06