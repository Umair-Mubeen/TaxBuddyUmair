"""Tests for Phase 6: model routing, cost with routed prices, weekly report.
    python manage.py test TaxBuddyApp.tests_ai_phase6 --settings=TaxBuddy.settings.local
"""
from django.core.cache import caches
from django.test import TestCase, SimpleTestCase, override_settings

from . import ai_guard, ai_report, ai_router as R


_LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
           "ai": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "route-test"}}


@override_settings(CACHES=_LOCMEM)
class RouterTests(SimpleTestCase):
    def setUp(self):
        self.saved = (R.ROUTE_MODEL, R.DAILY_LIMIT)

    def tearDown(self):
        R.ROUTE_MODEL, R.DAILY_LIMIT = self.saved

    def test_off_by_default(self):
        R.ROUTE_MODEL = ""
        self.assertEqual(R.pick("appeal against section 122 order", True, "haiku")[0], "haiku")

    def test_hard_questions(self):
        self.assertTrue(R.is_hard("x", has_files=True)[0])
        self.assertTrue(R.is_hard("Mujhe section 122(9) ka show cause notice aya hai")[0])
        self.assertTrue(R.is_hard("Section 114 aur section 182 dono ka kya taluq hai?")[0])
        self.assertFalse(R.is_hard("Salary 2 lakh pe kitna tax hai?")[0])
        self.assertFalse(R.is_hard("1300cc gaari ka token tax?")[0])

    def test_daily_limit(self):
        R.ROUTE_MODEL, R.DAILY_LIMIT = "big", 2
        caches["ai"].clear()
        picks = [R.pick("appeal before tribunal", False, "haiku")[0] for _ in range(3)]
        self.assertEqual(picks.count("big"), 2)
        self.assertEqual(picks[-1], "haiku")


class UsagePriceTests(SimpleTestCase):
    def test_routed_price_used(self):
        u = ai_guard.Usage("big", price_in=2, price_out=10)
        u.input, u.output = 1_000_000, 100_000
        self.assertAlmostEqual(u.cost_usd, 2 + 1.0)


class ReportTests(TestCase):
    def test_build_counts(self):
        from .models import AIUsage
        AIUsage.objects.create(endpoint="chat_stream", model="m", tools="calculate_income_tax,cite_bad:205", cost_usd=0.001)
        AIUsage.objects.create(endpoint="chat_stream", model="big", tools="routed:document_attached,get_law_section")
        AIUsage.objects.create(endpoint="chat_stream", model="m", tools="")
        AIUsage.objects.create(endpoint="chat_stream", model="m", status="error")
        r = ai_report.build(7)
        self.assertEqual((r["answers"], r["errors"], r["cite_bad"], r["no_tool"], r["routed"]), (4, 1, 1, 1, 1))
        self.assertEqual(r["cite_bad_sections"], [("205", 1)])
        self.assertIn("Answers 4", ai_report.as_text(r))
