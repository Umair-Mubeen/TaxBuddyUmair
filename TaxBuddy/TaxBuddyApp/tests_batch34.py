"""
Batch 34 — integrity of the four books (ITO 2001, IT Rules 2002, STA 1990, ST Rules 2006), from the audit of
13 Dec 2026:
  1. Headings inserted after the table of contents was printed were dropped: ST Rules 12A (non-active
     taxpayer), 150U (audit), STA 30DDDA (Directorate-General of Law); ST rule 80 has its number on the line
     after its title. Each is now its own unit; only its neighbour's range shrinks.
  2. STA s.2(4)-(5A) — Cargo Tracking System, Chief Commissioner, Commissioner (Appeals), Commissioner, CTIN —
     were removed as a "footnote": a "17" marker line followed by "clause (8) of section 2 of the Income Tax
     Ordinance, 2001" looked like footnote 17. A footnote never opens in lower case before a smaller number.

    python manage.py test TaxBuddyApp.tests_batch34 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import law_search as L


def text(book, n):
    return L.get_section(book, n)["text"]


class InsertedHeadingTests(SimpleTestCase):
    def test_st_rules_12a_non_active_taxpayer(self):
        t = text("st_rules", "12A")
        self.assertIn("non-active taxpayer", t)
        self.assertNotIn("Non-active taxpayer", text("st_rules", "12"))

    def test_st_rules_150u_and_80(self):
        self.assertIn("integrated person shall provide access", text("st_rules", "150U"))
        self.assertIn("liable to attachment and sale", text("st_rules", "80"))
        self.assertNotIn("Lands, houses or other buildings", text("st_rules", "79"))

    def test_sta_30ddda(self):
        self.assertIn("Law Officers", text("sta", "30DDDA"))
        self.assertNotIn("Law Officers", text("sta", "30DDD"))

    def test_no_other_unit_moved(self):
        # the IT Rules appeal rules stay on the current (electronic) version
        self.assertIn("electronically", text("it_rules", "76B"))
        self.assertEqual(L._parse("it_rules")["sections"]["76A"]["title"], "Date of filing of appeal")


class FootnoteStartTests(SimpleTestCase):
    def test_sta_definitions_restored(self):
        t = L._full_text("sta", "2")[1]
        for words in ("Cargo Tracking System", "Chief Commissioner", "Commissioner of Inland Revenue",
                      "common taxpayer identification number"):
            self.assertIn(words, t, words)

    def test_block_start_skips_lowercase_marker(self):
        page = ["body line", "17", "clause (8) of section 2 of the Income Tax Ordinance, 2001;]", "more body",
                "13", "   Clause (2A) substituted by Finance Act, 2008.", "17", "   Clause (4) substituted by Finance Act, 2024."]
        self.assertEqual(L._block_start(page), 4)

    def test_block_start_normal(self):
        page = ["body", "1", "   Substituted by the Finance Act, 2021.", "2", "   Inserted by the Finance Act, 2017."]
        self.assertEqual(L._block_start(page), 1)
