"""
Batch 25 — today's date and the governing law for informal questions.
Live failures (7 Dec 2026): "return ki last date" hedged ("if the date has passed"); "fiverr se dollar,
ntn nahi" doubled the s.154A rate; "bhai ne Dubai se 30 lakh bheje" never read s.111(4).

    python manage.py test TaxBuddyApp.tests_batch25 --settings=TaxBuddy.settings.local
"""
from datetime import datetime, timezone

from django.test import SimpleTestCase

from TaxBuddyApp import agent_tools, ai_cards, ai_context as C, ai_verify


class DateTests(SimpleTestCase):
    def test_today_line(self):
        line = C.today_line(datetime(2026, 12, 8, 5, 0, tzinfo=timezone.utc))
        for part in ("Tuesday 8 December 2026", "Current tax year: 2026-27", "tax year 2027",
                     "last completed tax year is 2026", "s.118(3)"):
            self.assertIn(part, line)

    def test_tax_year_boundary_in_pakistan_time(self):
        # 30 June 2026 20:00 UTC is already 1 July 2026 in Pakistan
        self.assertEqual(C.tax_year_of(C.now_pkt(datetime(2026, 6, 30, 20, 0, tzinfo=timezone.utc)))[0], "2026-27")
        self.assertEqual(C.tax_year_of(C.now_pkt(datetime(2026, 6, 30, 10, 0, tzinfo=timezone.utc)))[0], "2025-26")


class IntentTests(SimpleTestCase):
    CASES = {
        "fiverr se dollar aate hain mere account me, tax lagega kya? ntn nahi hai mera": "freelancer / IT export",
        "mere bhai ne dubai se 30 lakh bheje hain ghar banane ke liye": "foreign remittance",
        "میرے ابو کو 80 ہزار ماہانہ پنشن ملتی ہے": "pension",
        "plot bechna hai 2 saal pehle 50 lakh ka liya tha": "property sale",
        "return ki last date kya hai abhi file kar sakta hun?": "filing deadline / late return",
        "bhai meri salary 85000 hai kitna tax katega": "salary",
    }

    def test_informal_questions_map_to_their_law(self):
        for q, name in self.CASES.items():
            self.assertIn(name, [i[0] for i in C.intents(q)], q)

    def test_no_false_remittance(self):
        self.assertEqual(C.intents("maine FBR ko email bheja hai"), [])

    def test_turn_suffix_keeps_language_hint_first(self):
        s = C.turn_suffix("fiverr se dollar aate hain", ai_cards.LANG_HINT["roman"])
        self.assertTrue(s.startswith("\n\n[Reply in Roman Urdu.]"))
        self.assertIn("Today is", s)
        self.assertIn("rule 10(ca)", s)
        self.assertIn("ito 154A", s)


class GoverningLawCheckTests(SimpleTestCase):
    Q = "mere bhai ne dubai se 30 lakh bheje hain, tax lagega?"

    def _law(self, num):
        return ("get_law_section", {"book": "ito", "number": num}, agent_tools.get_law_section("ito", num))

    def test_missing_s111_is_flagged(self):
        self.assertEqual(C.missing_reads(self.Q, [self._law("39")]), [("foreign remittance", "s.111")])
        self.assertEqual(C.missing_reads(self.Q, [self._law("111")]), [])

    def test_verifier_marks_partial(self):
        answer = ("Yeh 30 lakh income ho sakte hain. Section 39(3) ke tahat bank se aaye gift ke liye dene wale ka "
                  "NTN zaroori hai.\nReference: Section 39(3), Income Tax Ordinance 2001.")
        v = ai_verify.evaluate([self._law("39")], [], answer, user_text=self.Q)
        self.assertEqual(v["checks"]["governing_law"][0], "fail")
        self.assertEqual(v["status"], "partial")
        self.assertIn("s.111", v["checks"]["governing_law"][1])

    def test_no_intent_no_check(self):
        v = ai_verify.evaluate([self._law("39")], [], "Section 39 covers other sources.", user_text="what is s.39")
        self.assertEqual(v["checks"]["governing_law"][0], "na")
