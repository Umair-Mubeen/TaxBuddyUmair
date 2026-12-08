"""
Batch 23a — verification false negatives seen in the 20-question examination (7 Dec 2026):
  * an OMITTED provision cited as omitted is not "does not exist" (s.7E, s.15(6));
  * an omitted provision cited as current law is still flagged;
  * the regime table does not override a sentence about a proviso / condition, or statute words read;
  * statutory thresholds written in words (s.155 "one and a half million") are not "not from the calculator".
Omission footnotes checked in law_texts/ito_2001.txt: "Section 7E omitted by the Finance Act, 2026."

    python manage.py test TaxBuddyApp.tests_batch23a --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import agent_tools, ai_evidence, ai_regimes, ai_verify, cite_check, law_search


def _law(book, num):
    return ("get_law_section", {"book": book, "number": num}, agent_tools.get_law_section(book, num))


def _regime(p):
    return ("tax_regime", {"provision": p}, ai_regimes.regime(p))


def _claims(answer, calls):
    return ai_evidence.build(calls, [], answer)["claims"]


def _by_atom(claims):
    return {c["atom"]: c for c in claims if c["category"] in ("section_reference", "subsection_reference")}


Q7 = ("Section 7E: s.236C(2A) refers to a s.7E tax-discharge certificate. Section 7E was omitted by the "
      "Finance Act 2026, so that requirement is no longer in force.\n"
      "Reference: Sections 236C(1), 236C(2A), Income Tax Ordinance 2001.")


class OmittedTests(SimpleTestCase):
    def test_note_found_only_for_omitted(self):
        self.assertIn("omitted by the Finance Act, 2026", law_search.omitted_note("ito", "7E"))
        self.assertIsNone(law_search.omitted_note("ito", "236C"))
        self.assertIsNone(law_search.omitted_note("ito", "999A"))

    def test_q7_omitted_section_cited_as_omitted_is_supported(self):
        c = _by_atom(_claims(Q7, [_law("ito", "236C")]))["7E"]
        self.assertEqual(c["result"], "supported", c["reason"])
        self.assertIn("omitted", c["reason"])

    def test_q7_no_reference_warning(self):
        tracker = cite_check.Tracker()
        tracker.add_tool(*_law("ito", "236C"))
        _clean, bad = cite_check.check(Q7, tracker)
        self.assertNotIn("7E", [n for _b, n, _e in bad])

    def test_omitted_section_used_as_current_law_is_flagged(self):
        answer = "Under s.7E you pay 1% deemed income tax on your second house.\nReference: Section 7E."
        c = _by_atom(_claims(answer, [_law("ito", "15")]))["7E"]
        self.assertEqual(c["result"], "contradicted")
        self.assertIn("omitted", c["reason"])

    def test_q8_omitted_sub_section(self):
        answer = ("Rent is taxed at normal slab rates. There is no separate property rate since the Finance Act "
                  "2021 (s.15(6) and Division VIA omitted).\nReference: Section 15, Section 15A.")
        c = _by_atom(_claims(answer, [_law("ito", "15"), _law("ito", "15A")]))["15(6)"]
        self.assertNotEqual(c["result"], "fabricated", c["reason"])
        self.assertEqual(c["result"], "supported")

    def test_missing_provision_still_fabricated(self):
        answer = "Section 999A gives a 5% rate.\nReference: Section 999A."
        self.assertEqual(_by_atom(_claims(answer, [_law("ito", "15")]))["999A"]["result"], "fabricated")


def _regime_claims(claims):
    return [c for c in claims if c.get("result") == "contradicted" and "regime table" in (c.get("reason") or "")]


class RegimeTests(SimpleTestCase):
    def test_q5_proviso_sentence_not_contradicted(self):
        answer = ("Adjustable cases (s.153(3) provisos): goods sold by a manufacturer company or a listed "
                  "public company, and contracts paid to a listed public company, are adjustable.")
        claims = _claims(answer, [_regime("153"), _law("ito", "153")])
        self.assertEqual(_regime_claims(claims), [])

    def test_q2_conditional_sentence_not_contradicted(self):
        answer = ("If the conditions fail or you opt out, the s.154A deduction is not final: it is adjustable "
                  "and credited under s.168(2).")
        self.assertEqual(_regime_claims(_claims(answer, [_regime("154A")])), [])

    def test_plain_wrong_regime_still_contradicted(self):
        answer = "Tax deducted under s.153 is adjustable for every supplier."
        hits = _regime_claims(_claims(answer, [_regime("153")]))
        self.assertTrue(hits and hits[0]["result"] == "contradicted")


class ThresholdTests(SimpleTestCase):
    def test_statutory_thresholds_allowed(self):
        pool = ai_verify.allowed_amounts([("calculate_income_tax", {"income": 5_000_000}, {"result": {"tax": 1}})])
        for v in (1_500_000, 75_000, 30_000, 50_000, 25_000):
            self.assertIn(v, pool)
