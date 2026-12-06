"""Batch 12 — Property calculator: verified rental examples, 236C/236K section, links."""
from django.test import TestCase

from . import tax_rates_verified as V
from .models import Property_Business_AOP_Slab


def seed(year="2026-2027", tweak=False):
    for i, (lo, hi, rate, base, tax) in enumerate(V.table("rental", year)[0]):
        Property_Business_AOP_Slab.objects.create(
            year=year, income_min=lo, income_max=hi, base_income=base, base_tax=tax,
            rate=rate + (0.01 if tweak and i == 1 else 0))


class PropertyPageTests(TestCase):
    def test_examples_from_engine_when_slabs_verified(self):
        seed()
        r = self.client.get("/PropertyCalculator/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Tax on rental income 2026-2027: examples")
        # Rs 100,000 a month: 1,200,000 - 20% = 960,000; 15% of 360,000 = 54,000 (matches the page's quick answer)
        rows = {x["monthly"]: x for x in r.context["rent_examples"]}
        self.assertEqual(rows[100_000]["net"], 960_000)
        self.assertEqual(round(rows[100_000]["tax_year"]), 54_000)
        self.assertEqual(round(rows[50_000]["tax_year"]), 0)

    def test_examples_hidden_when_database_differs_from_law(self):
        seed(tweak=True)
        r = self.client.get("/PropertyCalculator/")
        self.assertNotContains(r, "rental income 2026-2027: examples")

    def test_property_section_and_links(self):
        r = self.client.get("/PropertyCalculator/")
        self.assertContains(r, "Advance tax under 236C and 236K")
        for url in ["/capital-gains-tax-calculator/", "/karachi-fmv-calculator/", "/Withholding-Tax-Card/",
                    "/articles/section-236c-exemption-advance-tax-immovable-property/"]:
            self.assertContains(r, f'href="{url}"')

    def test_post_calculation_still_works(self):
        seed()
        r = self.client.post("/PropertyCalculator/", {"gross_rent": "1200000", "income_type": "Yearly",
                                                      "tax_year_1": "2026-2027", "tax_year_2": "2026-2027"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(round(r.context["tax_year_1_result"]["total_tax_with_surcharge"]), 54_000)
