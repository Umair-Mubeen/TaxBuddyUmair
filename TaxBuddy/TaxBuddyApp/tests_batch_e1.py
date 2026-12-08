"""
Batch E1 — reliable regression runs: judge retry, UNGRADED cases kept out of the score,
tool calls saved with their arguments. No API calls (the model and the judge are mocked).

    python manage.py test TaxBuddyApp.tests_batch_e1 --settings=TaxBuddy.settings.local
"""
import json
import os
import tempfile
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from . import ai_regression as R
from .management.commands import ai_test as T


def _reply(text):
    return mock.Mock(content=[mock.Mock(text=text)], stop_reason="end_turn")


class _Judge:
    """Judge whose replies come from a list (one per call); '' = empty reply."""
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0
        outer = self

        class _M:
            @staticmethod
            def create(**k):
                outer.calls += 1
                return _reply(outer.replies.pop(0) if outer.replies else "")
        self.messages = _M()


PASS = '{"result": "PASS", "reason": "ok"}'


class ParseAndRetryTests(SimpleTestCase):
    def test_empty_or_unreadable_is_ungraded_not_fail(self):
        self.assertEqual(T._parse_verdict("")[0], "UNGRADED")
        self.assertEqual(T._parse_verdict("no idea")[0], "UNGRADED")
        self.assertEqual(T._parse_verdict('{"result": "FAIL", "reason": "x"}')[0], "FAIL")

    def test_judge_retries_then_passes(self):
        judge = _Judge(["", "", PASS])
        va = T._Case(R.by_id(["R01"])[0])
        verdict, reason = T.Command()._judge(judge, va, "x", "Tax Rs 410,000")
        self.assertEqual((verdict, judge.calls), ("PASS", 3))
        self.assertIn("judge retry 2", reason)

    def test_judge_gives_up_as_ungraded(self):
        judge = _Judge(["", "", ""])
        va = T._Case(R.by_id(["R01"])[0])
        verdict, reason = T.Command()._judge(judge, va, "x", "Tax Rs 410,000")
        self.assertEqual((verdict, judge.calls), ("UNGRADED", 1 + T.JUDGE_RETRIES))
        self.assertIn("after 3 tries", reason)

    def test_call_summary(self):
        s = T._call_summary(("calculate_tax_profile", {"pseb_registered": False}, {"result": 1}))
        self.assertIn('calculate_tax_profile {"pseb_registered": false} -> ok', s)
        self.assertIn("-> error", T._call_summary(("get_law_section", {"section": "999A"}, {"error": "not found"})))


class RunTests(TestCase):
    def run_cmd(self, judge, *extra):
        def fake_agent(prompt, msgs, info=None, **k):
            if info is not None:
                info["calls"] = [("calculate_income_tax", {"income": 3000000}, {"result": {"tax": 410000}})]
            return "Taxable 24 lakh, tax Rs 410,000. 0% up to Rs 10 million, so tax Rs 0.", ["calculate_income_tax"]
        out = StringIO()
        with mock.patch("TaxBuddyApp.ai_views._run_agent", side_effect=fake_agent), \
                mock.patch("TaxBuddyApp.ai_views._client", return_value=judge):
            call_command("ai_test", "--set", "regression", "--ids", "R01", "R09", *extra, stdout=out)
        return out.getvalue()

    def test_ungraded_kept_out_of_score_and_listed(self):
        from .models import AIEvalRun
        judge = _Judge([PASS] + [""] * 3)             # R01 graded PASS, R09 judge empty 3 times
        out = self.run_cmd(judge)
        self.assertIn("SCORE: 1/1 graded = 100.0%", out)
        self.assertIn("ungraded (judge unreadable after retries): 1", out)
        self.assertIn("UNGRADED (not in the score): #R09", out)
        run = AIEvalRun.objects.first()
        self.assertEqual((run.total, run.passed, run.score), (1, 1, 100.0))
        self.assertIn("ungraded 1", run.note)
        d = {x["no"]: x for x in json.loads(run.details)}
        self.assertEqual(d["R09"]["result"], "UNGRADED")
        self.assertIn('calculate_income_tax {"income": 3000000} -> ok', d["R01"]["calls"])

    def test_excel_has_tool_arguments_and_ungraded(self):
        from openpyxl import load_workbook
        path = os.path.join(tempfile.mkdtemp(), "r.xlsx")
        self.run_cmd(_Judge([PASS] + [""] * 3), "--out", path)
        wb = load_workbook(path)
        ws = wb["AI Test"]
        self.assertEqual(ws.cell(1, 11).value, "Tool calls (arguments)")
        self.assertIn("calculate_income_tax", ws.cell(2, 11).value)
        self.assertEqual(wb["Score"]["B3"].value, 1)           # ungraded count
        self.assertEqual(wb["Score"]["A4"].value, "Score % (of graded)")

    def test_ungraded_not_reported_as_newly_failing(self):
        self.run_cmd(_Judge([PASS, PASS]))                       # both PASS
        out = self.run_cmd(_Judge([PASS] + [""] * 3))            # R09 now UNGRADED
        self.assertNotIn("Newly FAILING", out)
