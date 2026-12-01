"""Tests for cite_check.py and the Phase 3 law index.
    python manage.py test TaxBuddyApp.tests_cite_check --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import cite_check as C, law_search as L


class ExtractTests(SimpleTestCase):
    def test_forms(self):
        refs = {(b, n) for b, n, _u, _l in C.extract(
            "Under Section 37(1A) and s.236C, also Sections 114 and 115; Rule 81B. Sales Tax Act section 33.")}
        self.assertEqual(refs, {("ito", "37"), ("ito", "236C"), ("ito", "114"), ("ito", "115"),
                                ("it_rules", "81B"), ("sta", "33")})

    def test_year_is_not_a_rule(self):
        self.assertEqual([n for _b, n, _u, _l in C.extract("Income Tax Rules 2002, Finance Act 2026")], [])

    def test_reference_split_over_lines_in_law_text(self):
        t = C.Tracker()
        t.add_tool("get_law_section", {"book": "ito", "number": "182A"},
                   {"section": "182A", "text": "additional payment under section\n171 shall not be paid"})
        self.assertEqual(C.check("No additional payment (s.171).", t)[1], [])

    def test_not_money_or_schedule_rule(self):
        self.assertEqual(C.extract("Rs. 500 per day; Tenth Schedule, rule 1; 2026-27 rates."), [])


class CheckTests(SimpleTestCase):
    def tracker(self):
        t = C.Tracker()
        t.add_tool("get_law_section", {"book": "ito", "number": "182"}, {"section": "182", "text": "..."})
        t.add_tool("calculate_vehicle_tax", {}, {"law": ["s.231B(1)/(3)", "Tenth Schedule, rule 1, proviso"]})
        return t

    def test_allowed_passes_untouched(self):
        a = "Penalty under Section 182. Vehicle tax s.231B.\n\n**Reference:** Section 182, Income Tax Ordinance 2001"
        self.assertEqual(C.check(a, self.tracker()), (a, []))

    def test_unread_reference_removed_and_flagged(self):
        a = "Penalty under Section 182 and Section 205.\n\n**Reference:** Section 182, ITO 2001; Section 205, ITO 2001"
        clean, bad = C.check(a, self.tracker())
        self.assertEqual([n for _b, n, _e in bad], ["205"])
        self.assertIn("**Reference:** Section 182, ITO 2001", clean)
        self.assertNotIn("Section 205, ITO 2001", clean.split("**Reference:**")[1].split("\n")[0])
        self.assertIn("Section 205 could not be confirmed", clean)

    def test_real_section_only_mentioned_is_not_flagged(self):
        a = "Advance tax under s.236C may also apply; cash purchase s.75A.\n\n**Reference:** Section 182, ITO 2001"
        clean, bad = C.check(a, self.tracker())
        self.assertEqual(clean, a)                                   # no warning shown
        self.assertEqual(sorted(n for _b, n, _e in bad), ["236C", "75A"])   # still logged

    def test_earlier_answer_counts(self):
        t = C.Tracker(["Earlier we read Section 149."])
        self.assertEqual(C.check("As said, Section 149 applies.", t)[1], [])

    def test_section_named_in_question_counts(self):
        t = C.Tracker(question="Agent ne section 153 ka tax kaata lekin deposit nahi kiya")
        self.assertEqual(C.check("Tax deducted under s.153 must be paid.", t)[1], [])

    def test_unknown_section_in_question_still_flagged(self):
        t = C.Tracker(question="What does section 241Z say?")
        self.assertEqual([n for _b, n, _e in C.check("Section 241Z says so.", t)[1]], ["241Z"])


class LawIndexTests(SimpleTestCase):
    def test_current_182_not_repealed_text(self):
        t = L.get_section("ito", "182", focus="fails to furnish a return of income")["text"]
        self.assertIn("0.1% of the tax payable", t)
        self.assertNotIn("two thousand five hundred", t)

    def test_heading_with_footnote_marker(self):
        r = L.get_section("ito", "234")             # "234. 1[Tax on motor vehicles]"
        self.assertIn("motor vehicle tax", r["text"])
        self.assertGreater(len(r["text"]), 500)

    def test_no_other_section_leaks_into_236C(self):
        t = L.get_section("ito", "236C")["text"]
        self.assertNotIn("air ticket", t)
        self.assertIn("2.75%" if "2.75%" in t else "Division X of Part IV", t)

    def test_rules_and_sta(self):
        self.assertIn("Active Taxpayers", L.get_section("it_rules", "81B")["title"])
        self.assertIn("registration", L.get_section("sta", "14")["text"].lower())

    def test_schedule_clause(self):
        r = L.get_schedule("ito", "Second", "III", clause="9A")
        self.assertIn("fifty percent", r["text"])

    def test_roman_urdu_search(self):
        secs = [r["section"] for r in L.search_law("ghar bechne pe advance tax", k=3)]
        self.assertIn("236C", secs)


class OldTextTests(SimpleTestCase):
    """Live text must stay and old (omitted / substituted) text quoted in footnotes must go."""

    def test_114_1_b_clauses_present(self):
        t = " ".join(L.get_section("ito", "114")["text"].split())
        for words in ("charged to tax in respect of any of the two preceding", "claims a loss carried forward",
                      "two thousand square feet", "engine capacity above 1000", "has obtained National Tax Number"):
            self.assertIn(words, t)

    def test_183_is_exemption_not_old_penalty(self):
        t = L.get_section("ito", "183")["text"]
        self.assertIn("Exemption from penalty", t)
        self.assertNotIn("Penalty for non-payment of tax", t)

    def test_216_clause_p_kept(self):
        t = " ".join(L.get_section("ito", "216")["text"].split())
        self.assertIn("as may be required by any officer or department of the Federal", t)

    def test_155_rates_without_old_table(self):
        t = " ".join(L.get_schedule("ito", "First", "III", division="V")["text"].split())
        self.assertIn("Rs.155,000 plus 25 per", t)
        self.assertIn("15% of the gross amount of rent", t)
        self.assertNotIn("Rs.1,110,000", t)
        self.assertNotIn("Rs.210,000 plus 20", t)

    def test_no_old_division_vi_property_rates(self):
        r = L.get_schedule("ito", "First", "I", division="V")
        self.assertNotIn("Rs.12,500 plus 7.5", " ".join((r or {}).get("text", "").split()))


class HistoryTests(SimpleTestCase):
    def test_7e_omitted_by_fa2026(self):
        h = L.history("ito", "7E")
        self.assertIn("Section 7E omitted by the Finance Act, 2026.", h)

    def test_tool_reports_omitted(self):
        from . import agent_tools
        r = agent_tools.get_law_section("ito", "7E")
        self.assertTrue(r.get("omitted"))

    def test_65e_without_old_65d_text(self):
        t = L.get_section("ito", "65E")["text"]
        self.assertNotIn("65D. Tax credit for newly established", t)

    def test_153_without_old_section_text(self):
        self.assertNotIn("fifty million rupees or above in tax", " ".join(L.get_section("ito", "153")["text"].split()))
        self.assertIn("making the payment, deduct tax from the gross amount", " ".join(L.get_section("ito", "153")["text"].split()))