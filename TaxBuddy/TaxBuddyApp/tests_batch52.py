"""Batch 52 — the FBR card's remaining s.152 rows: s.152(1) royalty / technical fees, s.152(1C) offshore
digital services (card 10%, law text 15%: card rate with a note), s.152(1DB) non-resident sukuk."""
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from . import wht_law_audit as W
from .models import WHTRate, WithholdingTaxRate


class Section152Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_wht_calc_2026", stdout=StringIO())

    def r(self, uid):
        x = WHTRate.objects.get(uid=uid, is_active=True)
        return float(x.filer), float(x.non_filer), x.tax_type, x.sub

    def test_royalty_15_no_non_atl_increase(self):
        self.assertEqual(self.r("152_1_2627")[:2], (15, 15))

    def test_offshore_digital_card_rate_with_law_note(self):
        f, nf, _, sub = self.r("152_1C_2627")
        self.assertEqual((f, nf), (10, 10))
        self.assertIn("15%", sub)
        self.assertIn("152_1C_2627", W.CARD_OVER)

    def test_non_resident_sukuk_final(self):
        self.assertEqual(self.r("152_1DB_co_2627")[:3], (25, 25, "Final Tax"))
        self.assertEqual(self.r("152_1DB_lo_2627")[:2], (10, 10))

    def test_evidence_and_audit(self):
        uids = [x[0] for x in W.B52_ROWS]
        for uid in uids:
            self.assertEqual([w for w, ok in W.evidence(uid) if not ok], [], uid)
        for res in W.audit(WHTRate.objects.filter(uid__in=uids)):
            self.assertEqual(res["problems"], [], res["uid"])

    def test_rate_card_page(self):
        call_command("seed_wht_2026", stdout=StringIO())
        q = WithholdingTaxRate.objects.filter(is_active=True)
        self.assertTrue(q.filter(section="Section 152(1)", filer_rate="15%").exists())
        self.assertTrue(q.filter(section="Section 152(1C)", filer_rate="10%").exists())
        self.assertEqual(q.filter(section="Section 152(1DB)").count(), 3)
