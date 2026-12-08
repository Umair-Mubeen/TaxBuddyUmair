"""
Phase 7 tests: the regression set and `ai_test --set regression` (no API calls).
    python manage.py test TaxBuddyApp.tests_ai_regression --settings=TaxBuddy.settings.local
"""
import re
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from . import ai_regression as R


class CaseListTests(SimpleTestCase):
    def test_ids_unique_and_patterns_compile(self):
        ids = [c["id"] for c in R.CASES]
        self.assertEqual(len(ids), len(set(ids)))
        for c in R.CASES:
            self.assertTrue(c["q"] and c["expect"], c["id"])
            for p in c.get("must", []) + c.get("must_not", []):
                re.compile(p)

    def test_numbers_match_any_grouping(self):
        case = {"must": [r"410000"]}
        for txt in ("Tax Rs 410,000", "tax 4,10,000 banega", "Rs 410000"):
            self.assertTrue(R.quick_check(case, txt)[0], txt)

    def test_must_not(self):
        ok, why = R.quick_check(R.by_id(["R09"])[0], "Pension 15 lakh par tax Rs 39,000 hai. 10 million tak 0%")
        self.assertFalse(ok)
        self.assertIn("should not say", why)

    def test_missing(self):
        ok, why = R.quick_check(R.by_id(["R01"])[0], "Tax Rs 590,000 banega")
        self.assertFalse(ok)
        self.assertIn("missing", why)


class _Judge:
    class messages:
        @staticmethod
        def create(**k):
            return mock.Mock(content=[mock.Mock(text='{"result": "PASS", "reason": "ok"}')])


class CommandTests(TestCase):
    def test_regression_run_saved(self):
        from .models import AIEvalRun
        answers = {"R01": "Taxable 24 lakh, tax Rs 410,000.", "R09": "0% up to Rs 10 million, so tax Rs 0."}

        def fake_agent(prompt, msgs, **k):
            q = msgs[-1]["content"].split("\n\n[Reply in")[0]       # ai_test adds the reply-language hint
            hit = next(c["id"] for c in R.CASES if (c["q"] if isinstance(c["q"], str) else c["q"][-1]) == q)
            return answers.get(hit, "no idea"), ["calculate_income_tax"]

        out = StringIO()
        with mock.patch("TaxBuddyApp.ai_views._run_agent", side_effect=fake_agent), \
                mock.patch("TaxBuddyApp.ai_views._client", return_value=_Judge()):
            call_command("ai_test", "--set", "regression", "--ids", "R01", "R09", "R03", stdout=out)
        run = AIEvalRun.objects.first()
        self.assertEqual((run.total, run.passed, run.scope), (3, 2, "regression"))
        self.assertIn("missing", out.getvalue())          # R03 failed the quick check


class JudgeParseTests(SimpleTestCase):
    def test_formats(self):
        from .management.commands.ai_test import _parse_verdict as P
        self.assertEqual(P('{"result": "PASS", "reason": "ok"}')[0], "PASS")
        self.assertEqual(P('```json\n{"result": "FAIL", "reason": "wrong rate"}\n```'), ("FAIL", "wrong rate"))
        self.assertEqual(P('{"result": "PASS", "reason": "The answer correctly gives Rs 5 million and the bank cer')[0], "PASS")
        self.assertEqual(P("sorry")[0], "UNGRADED")      # E1: unreadable judge reply is not a FAIL

    def test_urdu_digits_and_hint(self):
        self.assertTrue(R.quick_check({"must": [r"111600"]}, "ٹیکس ۱۱۱,۶۰۰ روپے")[0])
        self.assertIn("answer has: 590000", R.quick_check({"must": [r"410000"]}, "Rs 590,000")[1])