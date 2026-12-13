"""
Batch 38 — the checker reads the law itself (fewer "Partially verified" badges, judged claim by claim).

40-question retest of 13 Dec 2026: most "!" badges said "provision exists but its text was not read",
"cited in the Reference line without reading its text" or "(6) exists in 114 but the text was not read" —
the answer named the right provision, but the model had not fetched it. The checker now reads every provision
the answer cites (from the bundled law text, no AI call) and judges each statement against it:
  - a correct statement that names its provision → supported by the statute;
  - a wrong figure stays unsupported; a regime word the statute uses only under a condition
    ("shall be adjustable in case ...", s.169) is not taken as support;
  - "Tenth Schedule rule 10(a)" is no longer read as s.10 / Rule 10;
  - Roman Urdu conditions ("10 din ke andar ... to", "agar", "shart") count as conditions mentioned.

    python manage.py test TaxBuddyApp.tests_batch38 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import ai_verify, cite_check


def judge(answer, checker=True):
    tr = cite_check.Tracker()
    extra = cite_check.checker_reads(answer, tr) if checker else []
    clean, bad = cite_check.check(answer, tr)
    return ai_verify.evaluate(extra, bad, clean), extra


class CheckerReadsTests(SimpleTestCase):
    def test_cited_but_unread_now_verified(self):
        a = ("Return s.114(6) ke tahat revise ho sakti hai, aur s.121 best judgment assessment ka provision hai.\n\n"
             "Reference: s.114(6), s.121")
        self.assertEqual(judge(a, checker=False)[0]["status"], "insufficient")
        v, extra = judge(a)
        self.assertEqual(v["status"], "verified")
        self.assertEqual([x[1]["number"] for x in extra], ["114", "121"])
        self.assertIn("checker", extra[0][2]["title"])

    def test_sales_tax_book(self):
        v, extra = judge("Sales Tax Act ki s.23 ke tahat tax invoice zaroori hai aur input tax s.7 ke tahat adjust "
                         "hota hai.\n\nReference: Sales Tax Act 1990, s.23, s.7")
        self.assertEqual({x[1]["book"] for x in extra}, {"sta"})
        self.assertEqual(v["status"], "verified")

    def test_settled_point_section_is_read(self):
        v, extra = judge("Under s.168 the tax collected is treated as tax paid; excess is refundable under s.170.\n\n"
                         "Reference: s.168, s.170")
        self.assertIn("168", [x[1]["number"] for x in extra])
        self.assertEqual(v["status"], "verified")

    def test_wrong_figure_not_verified(self):
        self.assertNotEqual(judge("Sales Tax Act s.3 ke tahat standard rate 17% hai.")[0]["status"], "verified")
        self.assertNotEqual(judge("Sales Tax Act s.3(1A) ke tahat further tax 3% hai.")[0]["status"], "verified")

    def test_conditional_regime_word(self):
        v = judge("Under s.169 of the Ordinance the tax is adjustable.")[0]
        self.assertEqual(v["status"], "partial")
        self.assertIn("only under a condition", v["label"])
        self.assertEqual(judge("Under s.169 the tax deducted is final tax.")[0]["status"], "verified")

    def test_roman_condition_words(self):
        v = judge("Sales Tax Act s.33 ke tahat return late par Rs 50,000 penalty hai; 10 din ke andar file ho to "
                  "Rs 2,000 roz.")[0]
        self.assertEqual(v["status"], "verified")

    def test_nonexistent_and_fetched_not_reread(self):
        self.assertEqual(judge("s.999 ke tahat penalty Rs 5,000 hai.")[1], [])
        tr = cite_check.Tracker()
        tr.add_tool("get_law_section", {"book": "ito", "number": "114"}, {"section": "114", "text": "x"})
        self.assertEqual(cite_check.checker_reads("s.114 aur s.121", tr)[0][1]["number"], "121")
        self.assertEqual(len(cite_check.checker_reads("s.114 aur s.121", tr)), 0)

    def test_limit_and_definitions(self):
        tr = cite_check.Tracker()
        many = " ".join(f"s.{n}" for n in ("2", "111", "114", "116", "118", "120", "121", "122", "127", "128", "129",
                                            "130", "131", "132", "133", "134"))
        got = cite_check.checker_reads(many, tr)
        self.assertEqual(len(got), cite_check.CHECKER_LIMIT)
        self.assertNotIn("2", [x[1]["number"] for x in got])


class ScheduleRuleTests(SimpleTestCase):
    def test_tenth_schedule_rule_is_not_rule_10(self):
        self.assertEqual(cite_check.extract_subs("Tenth Schedule rule 10(a) ka exception"), [])
        self.assertEqual(cite_check.extract_subs("Tenth Schedule, rule 10(a)"), [])
        self.assertEqual(cite_check.extract_subs("Tenth Schedule rule 10(a) aur Rule 81B(6)"),
                         [("it_rules", "81B", "6")])
