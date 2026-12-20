"""
Batch 48 — live check after Batch 47 (20 Dec 2026): "garments export, bank deducted Rs 62,500 on Rs 50 lakh".
The answer was right (s.154, 1.25%, minimum tax), but the assistant had first run calculate_tax_profile, whose
export_proceeds are s.154A SERVICES exports: a 0.25% card (Rs 12,500) stayed under the answer and the badge
showed Not Verified. The profile now keeps goods exports out (exports_are_goods) and lists them as NOT INCLUDED;
the schema and the prompt say export_proceeds is services only.

    python manage.py test TaxBuddyApp.tests_batch48 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import ai_views, tax_profile as T


class GoodsExportTests(SimpleTestCase):
    def test_goods_not_taxed_as_services(self):
        r = T.compute_tax_profile(taxpayer="individual", export_proceeds=5_000_000, exports_are_goods=True, on_atl=True)
        self.assertEqual(r["result"]["total_tax_liability"], 0)
        self.assertIn("goods_exports_s154", " ".join(r["warnings"]))
        self.assertNotIn("12,500", " ".join(r.get("working", [])))

    def test_schema_and_prompt(self):
        props = T.SCHEMA["input_schema"]["properties"]
        self.assertIn("SERVICES only", props["export_proceeds"]["description"])
        self.assertIn("exports_are_goods", props)
        self.assertIn("export_proceeds is s.154A services only", ai_views.CHAT_PAGE_PROMPT)
