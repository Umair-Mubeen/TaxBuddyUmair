"""Tests for ai_cards.py.
    python manage.py test TaxBuddyApp.tests_ai_cards --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import ai_cards as C, tax_engine as T


class LangTests(SimpleTestCase):
    def test_detect(self):
        self.assertEqual(C.detect_lang("Meri salary 2 lakh hai, kitna tax banega?"), "roman")
        self.assertEqual(C.detect_lang("What is the tax on a salary of 2 lakh?"), "en")
        self.assertEqual(C.detect_lang("میری تنخواہ پر کتنا ٹیکس ہے؟"), "ur")
        self.assertEqual(C.detect_lang("Super tax?"), "en")


class CardTests(SimpleTestCase):
    def calls(self):
        a1 = {"kind": "registration", "engine_cc": 1800, "value": 9_000_000, "on_atl": False}
        a2 = dict(a1, on_atl=True)
        return [("calculate_vehicle_tax", a1, T.run("calculate_vehicle_tax", a1)),
                ("calculate_vehicle_tax", a2, T.run("calculate_vehicle_tax", a2)),
                ("get_law_section", {"book": "ito", "number": "231B"},
                 {"unit": "Section", "section": "231B", "title": "Advance tax on purchase of motor vehicles",
                  "book": "Income Tax Ordinance, 2001", "text": "231B. ... (1) Every motor vehicle registering authority ..."})]

    def test_compare_and_law(self):
        cards = C.build(self.calls(), "roman")
        self.assertEqual([c["type"] for c in cards], ["compare", "law"])
        cmp = cards[0]
        self.assertEqual(cmp["rows"][0][1], 270_000)       # filer 3%
        self.assertEqual(cmp["rows"][1][1], 810_000)       # non-filer 9%
        self.assertEqual(cmp["saving"], 540_000)
        self.assertEqual(cards[1]["ref"], "Section 231B")

    def test_calc_card_numbers_come_from_engine(self):
        a = {"side": "purchase", "amount": 40_000_000, "on_atl": False}
        c = C.build([("calculate_property_advance_tax", a, T.run("calculate_property_advance_tax", a))])[0]
        self.assertEqual((c["type"], c["amount"], c["nature"]["type"]), ("calc", 4_200_000, "adjustable"))
        self.assertIn("s.236K", c["law"])

    def test_errors_make_no_card(self):
        self.assertEqual(C.build([("calculate_super_tax", {}, {"error": "bad"})]), [])

    def test_followups_language(self):
        self.assertTrue(C.followups(self.calls(), "roman")[0].startswith("Is gaari"))
        self.assertTrue(C.followups(self.calls(), "en")[0].startswith("What is"))
        self.assertEqual(C.followups([], "en"), [])

    def test_followups_urdu_and_no_repeat(self):
        self.assertTrue(C.followups(self.calls(), "ur")[0].startswith("اس گاڑی"))
        tok = {"kind": "token", "engine_cc": 1800}
        calls = [("calculate_vehicle_tax", tok, T.run("calculate_vehicle_tax", tok))]
        fu = C.followups(calls, "roman", "Is gaari ka saalana token tax kitna hai?")
        self.assertNotIn("Is gaari ka saalana token tax kitna hai?", fu)
        self.assertEqual(len(fu), 2)


class ScriptTests(SimpleTestCase):
    def test_hindi_letters_in_roman_word(self):
        self.assertEqual(C.fix_script("value **sालana Rs 2,50,000**", "roman"), "value **saalana Rs 2,50,000**")

    def test_urdu_letter_glued_to_roman_word(self):
        self.assertEqual(C.fix_script("tenant ne jo tax kaatا hai", "roman"), "tenant ne jo tax kaata hai")

    def test_urdu_answer_untouched(self):
        t = "نان فائلر ہوں تو s.236C کا ٹیکس"
        self.assertEqual(C.fix_script(t, "ur"), t)
        self.assertEqual(C.fix_script("Urdu: ٹیکس ok", "roman"), "Urdu: ٹیکس ok")


class FollowupByIncomeTypeTests(SimpleTestCase):
    def test_rental_followups_not_salary(self):
        f = C.followups([("calculate_income_tax", {"income_type": "rental"}, {"result": {}})], "roman")
        self.assertTrue(f and not any("Salary" in q or "rent ki income bhi" in q for q in f))

    def test_pension_followups(self):
        f = C.followups([("calculate_income_tax", {"income_type": "pension"}, {"result": {}})], "en")
        self.assertIn("Is commuted (lump-sum) pension taxable?", f)


class UrduCardTests(SimpleTestCase):
    def test_urdu_calc_card_labels(self):
        res = T.income_tax("salary", 2_400_000, slabs=[(0, 600_000, 0, 0, 0), (600_001, None, .1, 600_000, 0)])
        c = C.calc_card("calculate_income_tax", {"income_type": "salary"}, res, "ur")
        self.assertEqual((c["title"], c["label"]), ("انفرادی انکم ٹیکس", "سالانہ ٹیکس"))
        self.assertIn("تنخواہ کی آمدنی", c["subtitle"])
        self.assertIn("ماہانہ", [e[0] for e in c["extra"]])


class Phase7FixTests(SimpleTestCase):
    def test_no_rent_followup_when_rent_already_asked(self):
        f = C.followups([("calculate_income_tax", {"income_type": "salary"}, {"result": {}})], "roman",
                        asked="Salary 40 lakh saalana aur kiraya 6 lakh saalana. Total tax?")
        self.assertFalse(any("rent" in q.lower() for q in f))

    def test_omitted_section_card(self):
        c = C.law_card("get_law_section", {"number": "7E"},
                       {"section": "7E", "omitted": True, "history": ["Section 7E omitted by the Finance Act, 2026."]})
        self.assertEqual(c["title"], "Omitted — not in force")
        self.assertIn("2026", c["excerpt"])