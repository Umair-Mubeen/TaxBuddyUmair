"""
Batch 36 — loose ends of the 40-question retest (13 Dec 2026):
  1. "s.182A (ATL)" was read as sub-unit (ATL) of s.182A and badged "Not verified". Sub-unit labels are numbers,
     lower-case letters or "Ia" — never an upper-case acronym.
  2. The law writes some amounts in words across a footnote marker and a line break ("exceed [eight]
     million rupees", STA s.2(5AB)); the badge could not find Rs 8,000,000.
  3. The assistant withheld a figure it could give under a stated assumption (Q23), and left out the
     s.168 / s.170 route for tax collected twice (Q24) — two prompt rules and regression case R76.

    python manage.py test TaxBuddyApp.tests_batch36 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import ai_regression as R, ai_verify, ai_views, cite_check, law_search as L


class SubUnitLabelTests(SimpleTestCase):
    def test_acronyms_are_not_sub_units(self):
        for t in ("s.182A (ATL) ke tahat", "s.114 (NTN) holder", "s.153 (AOP) par"):
            self.assertEqual(cite_check.extract_subs(t), [], t)

    def test_real_labels_kept(self):
        self.assertEqual(cite_check.extract_subs("s.153(1)(b) aur s.37(1A)"), [("ito", "153", "1"), ("ito", "37", "1A")])
        self.assertEqual(cite_check.extract_subs("s.10(a)"), [("ito", "10", "a")])
        self.assertEqual(cite_check.extract_subs("rule 81B(6)"), [("it_rules", "81B", "6")])


class WordAmountTests(SimpleTestCase):
    def test_bracketed_word_across_lines(self):
        self.assertEqual(ai_verify.word_amounts("does not exceed [eight]\nmillion rupees"), {8_000_000})

    def test_sta_cottage_industry_limit(self):
        self.assertIn(8_000_000, ai_verify.word_amounts(L._full_text("sta", "2")[1]))


class PromptTests(SimpleTestCase):
    def test_rules(self):
        p = ai_views.CHAT_PAGE_PROMPT
        self.assertIn("never withhold the figure for that alone", p)
        self.assertIn("each is tax paid (s.168(1)(b))", p)

    def test_r76(self):
        case = R.by_id(["R76"])[0]
        self.assertTrue(R.quick_check(case, "s.231B(4) ke baad dobara nahi lena tha; dono s.168 ke tahat credit, "
                                            "zyada raqam s.170 se refund.")[0])
        self.assertFalse(R.quick_check(case, "Nahi, dono claim nahi ho sakti (s.231B(4)).")[0])
