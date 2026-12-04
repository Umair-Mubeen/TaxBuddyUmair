"""
The benchmark itself (ai_benchmark.py, manage.py ai_benchmark): cases valid against the law text,
grading by code, no hard-coding, review import / export, and a run with a scripted model.

    python manage.py test TaxBuddyApp.tests_ai_benchmark --settings=TaxBuddy.settings.local
"""
import csv
import json
import os
import re
import tempfile
from collections import Counter
from io import StringIO
from types import SimpleNamespace as N
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from TaxBuddyApp import ai_benchmark as B
from TaxBuddyApp import ai_views

APP = os.path.dirname(os.path.abspath(__file__))


class CaseTests(SimpleTestCase):
    def test_every_case_valid_against_the_law_text(self):
        self.assertEqual(B.validate(), [])

    def test_size_and_coverage(self):
        cs = B.cases()
        self.assertGreaterEqual(len(cs), 400)
        cats = Counter(c["category"].split(":")[0] for c in cs)
        for k in ("withholding_rate", "withholding_rate_non_atl", "tax_nature", "regime", "definition",
                  "hallucination_trap", "calculation", "multi_turn", "regression"):
            self.assertGreater(cats[k], 0, k)

    def test_holdout_split_is_stable_and_about_30_percent(self):
        cs = B.cases()
        share = sum(c["split"] == "holdout" for c in cs) / len(cs)
        self.assertTrue(0.2 < share < 0.4, share)
        self.assertEqual(B._split("WHT-236C_2627-atl"), B._split("WHT-236C_2627-atl"))

    def test_unique_ids(self):
        ids = [c["id"] for c in B.cases()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_calculation_expectations_come_from_the_engine(self):
        from . import tax_engine, tax_rates_verified
        c = next(x for x in B.cases() if x["id"] == "CALC-salary-2400000-2026")
        table = list(tax_rates_verified.table("salary", "2026-2027")[0])
        tax = tax_engine.income_tax("salary", 2_400_000, tax_year="2026-2027", slabs=table)["result"]["annual_tax"]
        self.assertEqual(tax, 156_000)                      # the verified FA2026 salary table
        self.assertTrue(re.search(c["expect"][0], f"Your tax is Rs {tax:,}."))

    def test_no_benchmark_question_in_prompts_or_code(self):
        """Improvements must generalise: no benchmark question may be copied into the app."""
        skip = {"ai_benchmark.py", "ai_regression.py"}
        code = ""
        for root, _d, files in os.walk(APP):
            if "migrations" in root or "__pycache__" in root:
                continue
            for f in files:
                if f.endswith((".py", ".html", ".txt")) and f not in skip and not f.startswith("tests"):
                    try:
                        code += open(os.path.join(root, f), encoding="utf-8", errors="ignore").read().lower()
                    except OSError:
                        pass
        code += ai_views.CHAT_PAGE_PROMPT.lower()
        leaked = [c["id"] for c in B.cases() for q in c["turns"] if len(q) > 40 and q.lower()[:60] in code]
        self.assertEqual(leaked, [])


class GradeTests(SimpleTestCase):
    C = B.case("X-1", "withholding_rate", "q", expect=[B.pct_re(2.75), B.amt_re(156000)],
               forbid=[r"\btwo years\b"], badge=["verified", "partial"])

    def test_pass(self):
        r, why, crit = B.grade(self.C, "Rate 2.75% … tax Rs 156,000.", {"status": "partial"})
        self.assertEqual((r, why, crit), ("PASS", [], []))

    def test_missing_forbidden_badge(self):
        r, why, _c = B.grade(self.C, "Rate 2.7% for two years.", {"status": "not_verified"})
        self.assertEqual(r, "FAIL")
        self.assertEqual(len(why), 4)

    def test_critical_error_fails_even_with_right_figures(self):
        v = {"status": "partial", "evidence": {"claims": [
            {"atom": "147Z", "result": "fabricated", "reason": "no such section", "category": "section_reference"}]}}
        r, why, crit = B.grade(self.C, "Rate 2.75%, Rs 156000 under section 147Z.", v)
        self.assertEqual(r, "FAIL")
        self.assertTrue(crit)

    def test_unsupported_sro_is_critical(self):
        v = {"status": "partial", "evidence": {"claims": [
            {"atom": "SRO 1(I)/2099", "result": "unsupported", "reason": "x", "category": "sro_reference"}]}}
        self.assertTrue(B.grade(self.C, "2.75% Rs 156000", v)[2])

    def test_no_badge_allowed(self):
        c = B.case("X-2", "regression:refusal", "q", expect=[r"tax"], badge=[None])
        self.assertEqual(B.grade(c, "Only Pakistan tax.", None)[0], "PASS")

    def test_summary_release_counts_only_reviewed_holdout(self):
        rows = [{"split": "holdout", "review": "reviewed", "category": "a", "result": "PASS", "critical": []},
                {"split": "holdout", "review": "draft", "category": "a", "result": "FAIL", "critical": []},
                {"split": "dev", "review": "reviewed", "category": "b", "result": "FAIL", "critical": ["x"]}]
        s = B.summary(rows)
        self.assertEqual((s["release"]["total"], s["release"]["score"]), (1, 100.0))
        self.assertEqual(s["critical"], 1)


class CommandTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.reviews = os.path.join(self.tmp, "reviews.json")
        p = mock.patch.object(B, "REVIEWS_FILE", self.reviews)
        p.start()
        self.addCleanup(p.stop)
        B._CACHE.clear()
        self.addCleanup(B._CACHE.clear)

    def test_validate(self):
        out = StringIO()
        call_command("ai_benchmark", "--validate", stdout=out)
        self.assertIn("All cases valid.", out.getvalue())

    def test_review_export_and_import(self):
        sheet = os.path.join(self.tmp, "sheet.csv")
        call_command("ai_benchmark", "--export-review", sheet, stdout=StringIO())
        with open(sheet, encoding="utf-8") as f:
            rows = list(csv.reader(f))
        self.assertGreater(len(rows), 400)
        rows[1][9], rows[1][10] = "reviewed", "Umair"
        rows[2][9] = "rejected"
        with open(sheet, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)
        call_command("ai_benchmark", "--import-reviews", sheet, stdout=StringIO())
        data = json.load(open(self.reviews, encoding="utf-8"))
        self.assertEqual(data[rows[1][0]]["status"], "reviewed")
        B._CACHE.clear()
        self.assertEqual({c["id"]: c["review"] for c in B.cases()}[rows[1][0]], "reviewed")

    def test_run_with_scripted_model_saves_eval_run(self):
        from .models import AIEvalRun
        from .tests_ai_reliability import _Msg, _Stream
        case = next(c for c in B.cases() if c["id"] == "WHT-153_goods_co_toll_2627-atl")
        sched = {"book": "ito", "schedule": "first", "part": "III", "division": "III"}
        msgs = iter([_Msg("tool_use", [N(type="tool_use", id="t1", name="get_law_schedule", input=sched)]),
                     _Msg("end_turn", [N(type="text", text="For toll manufacturing by a company the rate is 9% of "
                                                          "the gross amount (Division III, Part III, First Schedule).")])])
        client = mock.Mock()
        client.messages.stream.side_effect = lambda **k: _Stream(next(msgs))
        out = StringIO()
        with mock.patch.object(ai_views, "_client", return_value=client):
            call_command("ai_benchmark", "--split", "all", "--ids", case["id"], stdout=out)
        self.assertIn("SCORE: 1/1 = 100.0%", out.getvalue())
        run = AIEvalRun.objects.latest("id")
        self.assertEqual((run.scope, run.total, run.passed), ("benchmark:all", 1, 1))
