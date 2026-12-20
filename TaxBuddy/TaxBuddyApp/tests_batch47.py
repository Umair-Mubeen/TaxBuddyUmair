"""
Batch 47 — s.154 export of goods (Umair, 13 Dec 2026: the bank deducts this tax too). Read from the law text:
s.154(1) the authorised dealer deducts at realisation of the export proceeds; Division IV of Part III: 1.25%;
s.154(4) minimum tax; Tenth Schedule rule 10(c): no non-ATL increase. Added: tax_regime entry, related reads,
and a prompt rule that keeps goods (s.154) and services (s.154A) apart.

    python manage.py test TaxBuddyApp.tests_batch47 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import agent_tools as A, ai_views, law_search as L


class LawTextTests(SimpleTestCase):
    def test_figures_in_the_law(self):
        s154 = " ".join(L._full_text("ito", "154")[1].split())
        self.assertIn("at the time of realisation of foreign exchange proceeds on account of the export of goods", s154)
        self.assertIn("shall be a [minimum] tax on the income arising from the", s154)
        div4 = A.run_tool("get_law_schedule", {"book": "ito", "schedule": "First", "part": "III", "division": "IV"})["text"]
        self.assertIn("shall be [1.25%] of the proceeds of the export", " ".join(div4.split()))
        r10 = A.run_tool("get_law_schedule", {"book": "ito", "schedule": "Tenth", "clause": "10"})["text"]
        self.assertIn("(c) tax collected or deducted under section 154;", r10)


class RegimeTests(SimpleTestCase):
    def test_regime(self):
        r = A.run_tool("tax_regime", {"provision": "154"})
        self.assertEqual(r["regime"], "minimum")
        self.assertTrue(r["law_evidence"][0]["found"])
        self.assertIn("rule 10(c)", r["rule"])
        self.assertEqual(A.run_tool("tax_regime", {"provision": "154A"})["regime"], "final (conditional)")

    def test_related_and_prompt(self):
        self.assertIn("First Schedule Part III Division IV (rate 1.25%)", A.RELATED[("ito", "154")])
        self.assertIn("s.154 export of GOODS is also deducted by the bank", ai_views.CHAT_PAGE_PROMPT)
