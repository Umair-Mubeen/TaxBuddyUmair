"""
Batch 46 — R55 / R56 (regression 13 Dec 2026): after "What if I am no longer registered with PSEB?" the user says
the bank deducted Rs 30,000 from Rs 3,000,000 of exports. The s.154A tax is deducted by the bank, so its
deduction shows the rate applied: 1% = not PSEB-registered (0.25% would be Rs 7,500). The calculator now flags
a deduction that matches the other rate, and the prompt tells the assistant to use the case it matches.

    python manage.py test TaxBuddyApp.tests_batch46 --settings=TaxBuddy.settings.local
"""
from django.test import TestCase

from . import agent_tools as A, ai_views

BASE = dict(taxpayer="individual", export_proceeds=3_000_000, pseb_registered=True, on_atl=True, return_filed=True,
            wht_statements_filed=True, foreign_tax_credit_claimed=False, tax_year="2026-2027")


class BankRateTests(TestCase):
    def notes(self, deducted, **kw):
        r = A.run_tool("calculate_tax_profile", dict(BASE, tax_deducted_exports=deducted, **kw))
        return [a for a in r.get("assumptions", []) if "bank deducted" in a.lower()], r.get("working", [])

    def test_one_percent_means_not_pseb(self):
        notes, working = self.notes(30_000)
        self.assertTrue(notes and "NOT registered with PSEB" in notes[0])
        self.assertIn("Bank deduction Rs 30,000 matches 1%, not 0.25%", working)

    def test_matching_deduction_is_quiet(self):
        self.assertEqual(self.notes(7_500)[0], [])
        self.assertEqual(self.notes(30_000, pseb_registered=False)[0], [])

    def test_quarter_percent_means_pseb(self):
        notes, _w = self.notes(7_500, pseb_registered=False)
        self.assertTrue(notes and "PSEB-certified" in notes[0])

    def test_prompt(self):
        self.assertIn("s.154A export tax is deducted by the bank", ai_views.CHAT_PAGE_PROMPT)
