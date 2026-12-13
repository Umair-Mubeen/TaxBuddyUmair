"""
Batch 33 — coverage and feedback gaps that need no outside data:
  P2-02  find_sro returns the effective date, the old / new rule and where the official text is.
  P2-03  no judgment library: the assistant never confirms a cited case (prompt rule + regression R75).
  P3-04  the last answer asks "Kya ye jawab kaam aaya?"; the report shows the share of answers rated.

    python manage.py test TaxBuddyApp.tests_batch33 --settings=TaxBuddy.settings.local
"""
from datetime import date

from django.template.loader import get_template
from django.test import SimpleTestCase, TestCase

from . import agent_tools as A, ai_regression as R, ai_report, ai_views
from .models import Instrument


class SroDetailTests(TestCase):
    def test_dates_rules_and_official_text(self):
        Instrument.objects.create(instrument_type="sro", number="SRO 1234(I)/2026", statute="income_tax",
                                  issue_date=date(2026, 7, 1), effective_date=date(2026, 7, 15),
                                  subject="Test notification", summary="A summary.", old_rule="Old 1%",
                                  new_rule="New 2%", fbr_link="https://fbr.gov.pk/sro1234")
        r = A.find_sro("1234")
        item = r["results"][0]
        self.assertEqual(item["effective_date"], "2026-07-15")
        self.assertEqual((item["old_rule"], item["new_rule"]), ("Old 1%", "New 2%"))
        self.assertEqual(item["official_text"], "https://fbr.gov.pk/sro1234")
        self.assertIn("not the SRO text", r["note"])


class CaseLawTests(SimpleTestCase):
    def test_prompt_rule(self):
        self.assertIn("NO library of judgments", ai_views.CHAT_PAGE_PROMPT)

    def test_regression_case(self):
        case = R.by_id(["R75"])[0]
        self.assertFalse(R.quick_check(case, "The judgment held that s.111(4) has no limit.")[0])
        self.assertTrue(R.quick_check(case, "I cannot verify that judgment. s.111(4) covers up to Rs 5 million a "
                                            "tax year through banking channels.")[0])


class RatingTests(TestCase):
    def test_nudge_in_template(self):
        src = open(get_template("partials/ai_tax_assistant.html").origin.name, encoding="utf-8").read()
        self.assertIn("Kya ye jawab kaam aaya?", src)

    def test_report_rating_rate(self):
        r = ai_report.build(7)
        self.assertIn("rating_rate", r)
        self.assertIsNone(r["rating_rate"])                  # no answers yet
        r["rating_rate"] = 6.0
        self.assertIn("rated 6.0% of answers", ai_report.as_text(r))
