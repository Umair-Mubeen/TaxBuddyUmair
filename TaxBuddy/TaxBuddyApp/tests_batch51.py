"""Batch 51 — the verification badge and the FBR-card rates of Batch 50: a card rate that the rate-card row
marks as differing from the law text is not a "conflict"; it is supported by the FBR card when the answer
also says what the law text reads."""
from django.test import SimpleTestCase

from . import wht_law_audit as W
from .tests_ai_evidence import claims, evaluate, law

ROW = W.CARD_OVER["153_export_svc_2627"]
CARD = ("find_wht_rates", {"query": "153(2) exporters"},
        {"source": "TaxBuddy WHT rate card database, tax year 2026-2027",
         "matches": [{"uid": "153_export_svc_2627", "section": "153(1)(b)", "name": "Export house — stitching",
                      "detail": ROW["sub"], "rate_kind": "percentage", "filer": 1.0, "non_filer": 2.0,
                      "nature": "WHT", "tax_type": "Minimum Tax"}]})
LAW = law("153", "(2) The rate of tax to be deducted under sub-section (2) of section 153 shall be 1.25% of the "
                 "gross amount payable for services of stitching, dyeing, printing, embroidery, washing to exporters.")


def rate(v, pct):
    return next(c for c in claims(v, "rate") if c["atom"].startswith(pct))


class CardRateTests(SimpleTestCase):
    def test_card_rate_with_law_note_is_supported_not_conflict(self):
        v = evaluate([LAW, CARD], "Under s.153(2) tax on stitching services to an exporter is 1% (FBR rate card "
                                  "2026-27); the law text reads 1.25%.")
        c = rate(v, "1%")
        self.assertEqual(c["result"], "supported")
        self.assertIn("FBR WHT rate card", c["reason"])
        self.assertNotEqual(v["dimensions"]["legal"]["status"], "fail")

    def test_card_rate_without_law_note_is_secondary(self):
        v = evaluate([LAW, CARD], "Under s.153(2) tax on stitching services to an exporter is 1%.")
        self.assertEqual(rate(v, "1%")["result"], "supported_secondary")
        self.assertNotEqual(v["dimensions"]["legal"]["status"], "fail")

    def test_other_card_rows_unchanged(self):
        other = ("find_wht_rates", {"query": "x"}, {"matches": [{"uid": "x", "detail": "", "filer": 1.0,
                                                               "non_filer": 2.0}]})
        v = evaluate([other], "The rate is 1% of the gross amount under s.153.")
        self.assertEqual(rate(v, "1%")["result"], "supported_secondary")

    def test_calculate_wht_returns_detail(self):
        import inspect
        from . import agent_tools
        self.assertIn('"detail": r.sub', inspect.getsource(agent_tools.calculate_wht))
