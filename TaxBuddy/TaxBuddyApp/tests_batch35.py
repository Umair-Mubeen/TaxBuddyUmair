"""
Batch 35 — defects from the 40-question single-chat test of 13 Dec 2026 (report: "TaxBuddy AI — 40 Sawal
Test Report"):
  1. A worked example about someone else ("Ek salaried person ki salary ...") used the chat's saved facts:
     Q12's bank profit reached Q23's calculator (Rs 336,000 instead of Rs 236,000).
  2. Badge: Roman Urdu negation after the word ("minimum tax nahi hai", "tax-free nahi hoti").
  3. Badge: a Roman Urdu "exempt" sentence found no English law text; STA s.7 / s.8 read as ITO sections.
  4. Badge: today's date called "no source"; an SRO named in the statute called "not returned by any tool".
  5. UI: the blinking caret stayed after the answer (a late repaint); Urdu-script words inside Roman Urdu;
     "the law text se" from the tool-name scrub.

    python manage.py test TaxBuddyApp.tests_batch35 --settings=TaxBuddy.settings.local
"""
from django.template.loader import get_template
from django.test import SimpleTestCase, TestCase

from . import ai_cards, ai_context, ai_evidence as E, ai_facts
from .tests_ai_evidence import evaluate


class StandaloneExampleTests(TestCase):
    def test_detection(self):
        for q in ("Ek salaried person ki salary Rs. 2.8 million hai.", "Ek person ko bank se Rs. 500,000 profit mila.",
                  "Ek individual ne property Rs. 10 million mein purchase ki", "A taxpayer has salary of 3 million."):
            self.assertTrue(ai_context.is_example(q), q)
        for q in ("Meri salary 28 lakh hai", "Main ek freelancer hoon, 30 lakh export", "Mera bhai Dubai se paise bhejta hai",
                  "Tax Year 2026 aur 2027 mein kya difference hai?"):
            self.assertFalse(ai_context.is_example(q), q)

    def test_earlier_figures_do_not_reach_a_new_example(self):
        ai_facts.begin()
        ai_facts.note_turn("Meri bank profit 5 lakh hai")
        ai_facts.calculate_tax_profile(tax_year="2026-2027", profit_on_debt=500_000)
        ai_facts.note_turn("Ek salaried person ki salary Rs. 2.8 million hai. Employer ne Rs. 236,000 tax deduct kiya.")
        r = ai_facts.calculate_tax_profile(tax_year="2026-2027", salary_income=2_800_000, tax_deducted_salary=236_000)
        self.assertEqual(r["result"]["total_tax_liability"], 236_000)
        self.assertNotIn("profit_on_debt", r["facts_used"])
        self.assertTrue(any("STANDALONE EXAMPLE" in n for n in r["notes"]))
        # the user's own saved facts are untouched
        self.assertEqual(ai_facts.current().get("profit_on_debt"), 500_000)

    def test_example_is_not_saved(self):
        ai_facts.begin()
        ai_facts.note_turn("Ek person ko bank se Rs. 500,000 profit on debt receive hua.")
        out = ai_facts.update_case_facts(set={"profit_on_debt": 500_000})
        self.assertFalse(out["saved"])
        self.assertNotIn("profit_on_debt", ai_facts.current())


class RomanNegationTests(SimpleTestCase):
    def test_regime(self):
        self.assertIsNone(E._first_regime("Ye deduction minimum tax nahi hai (s.151(3)(b))."))
        self.assertEqual(E._first_regime("Ye deduction minimum tax hai.").group(1), "minimum tax")

    def test_exempt(self):
        self.assertIsNone(E._first_exempt("Foreign remittance automatically tax-free nahi hoti."))
        self.assertIsNotNone(E._first_exempt("Exempt supply pe sales tax nahi lagta."))   # asserts an exemption


class BadgeSourceTests(TestCase):
    def test_sro_named_in_statute(self):
        v = evaluate([("get_law_schedule", {"book": "ito", "schedule": "First", "part": "II"})],
                     "SRO 1125(I)/2011 wale manufacturers par 1% rate hai.")
        c = [c for c in v["evidence"]["claims"] if c["category"] == "sro_reference"][0]
        self.assertEqual(c["result"], "supported")

    def test_roman_exempt_sentence_finds_sta_text(self):
        v = evaluate([("get_law_section", {"book": "sta", "number": "13"})],
                     "Sales Tax Act mein exempt supply pe sales tax nahi lagta (s.13).")
        c = [c for c in v["evidence"]["claims"] if c["category"] == "exemption"][0]
        self.assertNotEqual(c["result"], "unsupported")

    def test_today_is_not_a_claim(self):
        now = ai_context.now_pkt()
        v = evaluate([("get_law_section", {"book": "ito", "number": "147"})],
                     f"Aaj {now.day} {now.strftime('%B')} {now.year} hai; s.147 ki qist 15 December ko due hai.")
        self.assertFalse([c for c in v["evidence"]["claims"] if c.get("atom") == f"{now.day} {now.strftime('%B')}"
                          and c["result"] == "unsupported"])


class TextTests(SimpleTestCase):
    def test_urdu_word_in_roman_line(self):
        self.assertEqual(ai_cards.fix_script("Application teen saal ke andar di جائے۔ Aap", "roman"),
                         "Application teen saal ke andar di jaye. Aap")
        self.assertEqual(ai_cards.fix_script("یہ پورا اردو جملہ ہے۔", "roman"), "یہ پورا اردو جملہ ہے۔")

    def test_scrub_roman(self):
        self.assertEqual(ai_cards.scrub_tools("Section get_law_section se parhein", "roman"),
                         "Section law text se parhein")
        self.assertIn("the law text", ai_cards.scrub_tools("Read it with get_law_section", "en"))

    def test_caret_fix_in_template(self):
        src = open(get_template("partials/ai_tax_assistant.html").origin.name, encoding="utf-8").read()
        self.assertIn("ended=true; if(paint){ cancelAnimationFrame(paint)", src)
