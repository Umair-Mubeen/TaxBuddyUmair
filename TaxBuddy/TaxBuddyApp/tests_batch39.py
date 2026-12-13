"""
Batch 39 — fixes from the 40-question retest after Batches 36-38 went live (13 Dec 2026):
  Q10 ✕  "amount not from the calculator: Rs 3,200,000" — the slab limit the answer quoted was not in the
         calculate_tax_profile working. The working now names the slab band, as calculate_income_tax does.
  Q39 ✕  "152A is omitted; cited as if in force" — the answer quoted s.168(3)(cb), which still names
         "sub-section (2) of section 152A". An omitted section named by a statute in force, read in the
         answer, is not cited as if in force.
  Q39 ✕  "the regime table says 153 is minimum, not adjustable" — the sentence was a Roman Urdu condition
         ("Excess sirf wahan adjustable hai jahan law ... kahe"). Roman hedges now count; and a regime word the
         statute uses only in a proviso does not shield a wrong claim from the table.
  Checker reads: in a sales tax answer a bare section is read from the STA; Rules are read only when the answer
         names the Rules ("rule 10" of the Tenth Schedule is not Income Tax Rule 10); limit 12.

    python manage.py test TaxBuddyApp.tests_batch39 --settings=TaxBuddy.settings.local
"""
import inspect

from django.test import SimpleTestCase

from . import ai_evidence, ai_verify, cite_check, tax_profile


def judge(answer):
    tr = cite_check.Tracker()
    extra = cite_check.checker_reads(answer, tr)
    clean, bad = cite_check.check(answer, tr)
    return ai_verify.evaluate(extra, bad, clean), extra


class SlabBandTests(SimpleTestCase):
    def test_profile_names_the_band(self):
        src = inspect.getsource(tax_profile)
        self.assertIn('working.append(f"Slab {band}:', src)

    def test_band_limit_is_allowed(self):
        calls = [("calculate_tax_profile", {"salary_income": 3_000_000},
                  {"result": {"total_tax_liability": 276_000},
                   "working": ["Slab Rs 2,200,001 – Rs 3,200,000: Rs 116,000 + 20% of income above Rs 2,200,000"]})]
        v = ai_verify.evaluate(calls, [], "Rs 2,200,001 – 3,200,000 slab: Rs 116,000 + 20% × Rs 800,000 = Rs 276,000.")
        self.assertNotIn("not from the calculator", v["label"])


class OmittedNamedByStatuteTests(SimpleTestCase):
    def test_s168_3_list(self):
        v = judge("Final tax wale sections s.168(3) ki list mein hain, jaise s.152(1E), s.152A(2), s.154A(2), s.156(3). "
                  "Un par tax credit nahi milta.")[0]
        self.assertEqual(v["status"], "verified")

    def test_bare_omitted_still_flagged(self):
        v = judge("s.152A ke tahat tax final hai.")[0]
        self.assertEqual(v["status"], "not_verified")
        self.assertIn("omitted", v["label"])


class RomanHedgeTests(SimpleTestCase):
    def test_roman_hedges(self):
        for w in ("agar", "jahan", "sirf", "siwaye", "bashart"):
            self.assertTrue(ai_evidence._HEDGE.search(f"Excess {w} adjustable hai"), w)

    def test_conditional_statute_word(self):
        self.assertTrue(ai_evidence._conditional("the excess tax collected shall be adjustable in case the return "
                                                 "is filed", r"\badjustable\b"))
        self.assertFalse(ai_evidence._conditional("(5) The advance tax collected under this section shall be "
                                                  "adjustable: Provided that", r"\badjustable\b"))


class CheckerBookTests(SimpleTestCase):
    def test_sta_context(self):
        v, extra = judge("Sales Tax Act ke tahat s.3(5) extra tax aur s.3(9A) retailer integration ka zikr hai.")
        self.assertEqual([(a["book"], a["number"]) for _n, a, _r in extra], [("sta", "3")])
        self.assertEqual(v["status"], "verified")

    def test_rules_only_when_named(self):
        self.assertEqual([a["book"] for _n, a, _r in judge("s.154A ko rule 10 mustasna karta hai.")[1]], ["ito"])
        self.assertIn("it_rules", [a["book"] for _n, a, _r in judge("Income Tax Rules 2002 ke rule 10 ke mutabiq")[1]])
