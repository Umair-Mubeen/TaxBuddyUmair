"""Batch 12 / 12b — Property calculator: rental examples from the verified clause (1) table,
236C/236K/155 section, links, withholding-agent wording."""
from django.test import TestCase

from . import tax_rates_verified as V
from .models import Property_Business_AOP_Slab


def seed(year="2026-2027", tweak=False):
    for i, (lo, hi, rate, base, tax) in enumerate(V.table("rental", year)[0]):
        Property_Business_AOP_Slab.objects.create(
            year=year, income_min=lo, income_max=hi, base_income=base, base_tax=tax,
            rate=rate + (0.01 if tweak and i == 1 else 0))


class PropertyPageTests(TestCase):
    def test_examples_from_verified_table(self):
        r = self.client.get("/PropertyCalculator/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Tax on rental income 2026-2027: examples")
        rows = {x["monthly"]: x for x in r.context["rent_examples"]}
        # net = annual - 20%; clause (1) table, Finance Act 2024
        self.assertEqual(rows[50_000]["tax_year"], 0)              # 480,000
        self.assertEqual(rows[100_000]["tax_year"], 54_000)         # 960,000: 15% of 360,000
        self.assertEqual(rows[150_000]["tax_year"], 138_000)        # 1,440,000: 90,000 + 20% of 240,000
        self.assertEqual(rows[250_000]["tax_year"], 410_000)        # 2,400,000: 170,000 + 30% of 800,000
        self.assertEqual(rows[500_000]["tax_year"], 1_290_000)      # 4,800,000: 650,000 + 40% of 1,600,000

    def test_examples_do_not_depend_on_database_slabs(self):
        seed(tweak=True)
        r = self.client.get("/PropertyCalculator/")
        rows = {x["monthly"]: x for x in r.context["rent_examples"]}
        self.assertEqual(rows[100_000]["tax_year"], 54_000)

    def test_property_section_links_and_wording(self):
        r = self.client.get("/PropertyCalculator/")
        self.assertContains(r, "Advance tax under 236C and 236K")
        for url in ["/capital-gains-tax-calculator/", "/karachi-fmv-calculator/", "/Withholding-Tax-Card/",
                    "/articles/section-236c-exemption-advance-tax-immovable-property/"]:
            self.assertContains(r, f'href="{url}"')
        self.assertNotContains(r, "tenant")
        self.assertContains(r, "withholding agent")

    def test_post_calculation_unchanged(self):
        seed()
        r = self.client.post("/PropertyCalculator/", {"gross_rent": "1200000", "income_type": "Yearly",
                                                      "tax_year_1": "2026-2027", "tax_year_2": "2026-2027"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(round(r.context["tax_year_1_result"]["total_tax_with_surcharge"]), 54_000)


class PropertyResultDisplayTests(TestCase):
    def test_result_shows_gross_rent_not_net(self):
        seed()
        r = self.client.post("/PropertyCalculator/", {"gross_rent": "100000", "income_type": "Monthly",
                                                      "tax_year_1": "2026-2027", "tax_year_2": "2026-2027"})
        html = r.content.decode()
        self.assertIn("Rs. 100,000</td>", html)      # monthly gross rent
        self.assertIn("Rs. 1,200,000</td>", html)    # annual gross rent
        self.assertIn("Rs. 960,000</td>", html)      # net taxable rent
        self.assertNotIn("Rs. 80,000</td>", html)    # net/12 is no longer shown as 'Monthly Rent'