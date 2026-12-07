"""
Batch 20 — Tenth Schedule rule 10: no non-ATL increase for the excluded withholding provisions.

Law text (law_texts/ito_2001.txt, ITO as amended by the Finance Act 2026), Tenth Schedule rule 10:
"The provisions of this Schedule shall not apply on tax collectible or deductible in case of the
following sections: (a) 149; (aa) 151B non-resident [FA2026]; (b) 152 other than (2A)(a), (b), (c);
(c) 154; (ca) 154A; (ga) 231AB; (i) 235; (l) 236". Clause (d) (s.155) was omitted by the Finance Act 2021.

    python manage.py test TaxBuddyApp.tests_batch20 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import ai_evidence, ai_regression, ai_views, law_search, tax_engine as E, tax_profile as P
from . import tax_rates_verified as V

SL27 = {"salary": V.SALARY["2026-2027"][0], "business": V.BUSINESS["2026-2027"][0]}


def profile(**kw):
    return P.compute_tax_profile(**{"tax_year": "2026-2027", "slabs": SL27, **kw})


class Rule10HelperTests(SimpleTestCase):
    def test_excluded_sections(self):
        for sec in ("149", "151B", "154", "154A", "231AB", "235", "236", "s.154A"):
            self.assertFalse(E.tenth_schedule_applies(sec)[0], sec)

    def test_rent_and_others_are_increased(self):
        for sec in ("155", "153", "151", "236K", "236C", "231B", "150"):
            self.assertTrue(E.tenth_schedule_applies(sec)[0], sec)

    def test_152_only_2A_abc_increased(self):
        self.assertFalse(E.tenth_schedule_applies("152", "(1)")[0])
        self.assertTrue(E.tenth_schedule_applies("152", "(2A)(a)")[0])

    def test_rule_10_words_are_in_the_law_text(self):
        text = law_search.get_schedule("ito", "Tenth", None, division=None, focus="154A")["text"]
        plain = P._plain(text)
        for words in ("(ca) tax collected or deducted under section 154a",
                      "(c) tax collected or deducted under section 154;", "(a) tax deducted under section 149;"):
            self.assertIn(words, plain)


class ExportsNonAtlTests(SimpleTestCase):
    """R40 / examiner Q: PSEB IT exports Rs 1,000,000, person not on the ATL."""

    def test_bank_deducts_same_rate(self):
        r = profile(export_proceeds=1_000_000, pseb_registered=True, on_atl=False, return_filed=True,
                    wht_statements_filed=True)
        w = r["result"]["withholding"]["exports (s.154A)"]
        self.assertEqual(w["expected"], 2_500)                 # 0.25%, not 0.5%
        self.assertEqual(r["result"]["final_tax"], 2_500)
        self.assertTrue(any("rule 10(ca)" in x for x in r["working"]))
        self.assertIn("Tenth Schedule rule 10(ca)", r["law"])

    def test_non_pseb_non_atl_one_percent(self):
        r = profile(export_proceeds=3_000_000, pseb_registered=False, on_atl=False)
        self.assertEqual(r["result"]["withholding"]["exports (s.154A)"]["expected"], 30_000)

    def test_over_deduction_is_flagged_not_called_tenth_schedule(self):
        r = profile(export_proceeds=1_000_000, pseb_registered=True, on_atl=False, return_filed=True,
                    wht_statements_filed=True, tax_deducted_exports=5_000)
        self.assertEqual(r["result"]["adjustable_credits"], 2_500)
        self.assertFalse(any("s.169(4)" in x for x in r["working"]))

    def test_law_evidence_rule_10_found(self):
        ev = {e["rule"]: e["found"] for e in P.law_evidence()}
        self.assertTrue(ev["Tenth Schedule rule 10(ca): no non-ATL increase for s.154A"])


class PromptAndVerifierTests(SimpleTestCase):
    def test_prompt_no_longer_orders_doubling_for_154A(self):
        p = ai_views.SYSTEM_PROMPT if hasattr(ai_views, "SYSTEM_PROMPT") else ""
        p += getattr(ai_views, "CHAT_PAGE_PROMPT", "")
        self.assertNotIn("Never say the rate is the same for filers and non-filers", p)
        self.assertIn("rule 10(ca)", p)
        self.assertIn("s.155 IS increased", p)

    def test_doubled_rate_not_supported_for_154A_sentence(self):
        self.assertTrue(ai_evidence._NO_TENTH.search("Under s.154A the bank deducts 0.5% from a non-filer."))
        self.assertFalse(ai_evidence._NO_TENTH.search("Under s.155 the rate is doubled."))
        self.assertFalse(ai_evidence._NO_TENTH.search("s.236C advance tax"))

    def test_regression_expectations_revalidated(self):
        cases = {c["id"]: c for c in ai_regression.CASES}
        self.assertIn(r"\b5000\b", cases["R40"]["must_not"])
        self.assertIn("2500", cases["R40"]["must"])
        self.assertIn("R67", cases)
        self.assertIn("810000", cases["R68"]["must"])
