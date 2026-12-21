"""Batch 54 — fixes from the 45-question rate audit (20 Dec 2026).

  * s.149(1A) pension: final tax (s.12(2A)(i)), nil at age 70+, slab rates if still working for the former
    employer (s.12(2A)(ii)); the FBR card's 10% surcharge shown beside the law figure (s.4AB proviso: none).
  * False ✕ badges: "s.155 (rent)" read as a sub-section (Q42, Q43); a worked example "8% x Rs 600 million =
    Rs 48 million" read as a stray calculator amount (Q31, Q32).
  * find_wht_rates returns the s.231B(2A) rows after the s.231B ones (Q19).
  * Prompt rules for Q16, Q18, Q20, Q32, Q41.
The answer texts below are the live answers captured in the audit."""
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from . import agent_tools, ai_verify, ai_views, cite_check, tax_engine as T, wht_law_audit as W
from .models import WHTRate, WithholdingTaxRate

Q31 = ("Working ka asool: Threshold cross hone par rate poori s.4C income par lagti hai, sirf excess par nahi. "
       "Maslan other person ki income Rs 600 million ho to 8% x Rs 600 million = Rs 48 million super tax. "
       "Reference: Section 4C, Income Tax Ordinance 2001; First Schedule Part I Division IIB.")
Q32 = ("Bottom line: super tax on Rs 100 million is nil (Rs 0) for tax year 2026-27. If the total of these is "
       "Rs 100 million, the result is Rs 0. For example, if total s.4C income were Rs 600 million (other person), "
       "the rate would be 8% of the whole Rs 600 million, which is Rs 48 million. Reference: Section 4C.")
Q42 = ("Ahem nukta: rule 10 ki list mein s.155 (rent) shamil nahi hai, is liye landlord non-ATL ho to rent ka tax "
       "barhta hai. s.231B (vehicles) par rule 1 ki proviso 200% barhotri lagati hai.")
Q43 = ("Increase nahi hota (rule 10): s.149 (salary) s.151B (non-resident ko payment) s.154 (goods ki exports) "
       "s.235 (bijli ke bill) s.236 (telephone / internet) Increase hota hai: jaise s.155 (rent).")


class PensionEngineTests(SimpleTestCase):
    def test_final_tax_and_card_surcharge(self):
        r = T.income_tax("pension", 12_000_000)
        self.assertEqual(r["result"]["annual_tax"], 100_000)                 # law figure unchanged
        self.assertEqual(r["result"]["surcharge_per_fbr_card"], 10_000)
        self.assertEqual(r["result"]["total_per_fbr_card"], 110_000)
        self.assertEqual(r["tax_nature"]["type"], "final tax")
        self.assertIn("s.4AB proviso", " ".join(r["working"]))

    def test_age_70_not_taxed(self):
        r = T.income_tax("pension", 12_000_000, pensioner_age=72)
        self.assertEqual(r["result"]["annual_tax"], 0)
        self.assertIn("s.12(2A)(i)", " ".join(r["working"]))

    def test_still_working_goes_to_slabs(self):
        r = T.income_tax("pension", 12_000_000, works_for_former_employer=True)
        self.assertEqual(r["result"]["liability_status"], "conditional")
        self.assertIn("s.12(2A)(ii)", " ".join(r["working"]))

    def test_below_threshold_unchanged(self):
        r = T.income_tax("pension", 1_500_000)
        self.assertEqual(r["result"]["annual_tax"], 0)
        self.assertNotIn("total_per_fbr_card", r["result"])

    def test_surcharge_total_is_a_calculator_amount(self):
        res = agent_tools.run_tool("calculate_income_tax", {"income_type": "pension", "annual_taxable_income": 12_000_000})
        v = ai_verify.evaluate([("calculate_income_tax", {"income_type": "pension", "annual_taxable_income": 12_000_000},
                                 res)], [], "Tax Rs 100,000 plus the FBR card's 10% surcharge Rs 10,000: total Rs 110,000.")
        self.assertNotEqual(v["checks"]["calculation"][0], "fail")


class PensionRowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_wht_calc_2026", stdout=StringIO())

    def test_rows_final_tax_with_age_note(self):
        for uid in ("149P_s1_2627", "149P_s2_2627"):
            r = WHTRate.objects.get(uid=uid)
            self.assertEqual(r.tax_type, "Final Tax", uid)
        self.assertIn("below 70", WHTRate.objects.get(uid="149P_s2_2627").sub)

    def test_calculate_wht_shows_card_surcharge(self):
        res = agent_tools.calculate_wht("149P_s2_2627", 12_000_000, tax_year="2026-2027")
        self.assertEqual((res["tax"], res["total_per_fbr_card"]), (100_000, 110_000))
        self.assertIn("s.4AB proviso", res["surcharge_note"])

    def test_audit_clean(self):
        for res in W.audit(WHTRate.objects.filter(uid__startswith="149P_")):
            self.assertEqual(res["problems"], [], res["uid"])
            self.assertEqual(res["evidence_missing"], [], res["uid"])

    def test_231B_search_reaches_2A_rows(self):
        uids = [m["uid"] for m in agent_tools.find_wht_rates("231B vehicle")["matches"]]
        self.assertTrue(any(u.startswith("231B2A_") for u in uids), uids)

    def test_rate_card_page_pension_note(self):
        call_command("seed_wht_2026", stdout=StringIO())
        r = WithholdingTaxRate.objects.get(section="Section 149(1A)", description__icontains="above Rs 10 million")
        self.assertIn("final tax", r.threshold)
        self.assertIn("s.4AB", r.threshold)


class BadgeTests(SimpleTestCase):
    def test_label_in_brackets_is_not_a_subsection(self):
        for text in (Q42, Q43):
            self.assertNotIn("rent", [s for _b, _n, s in cite_check.extract_subs(text)])

    def test_real_subsections_still_read(self):
        subs = cite_check.extract_subs("s.153(1)(b), s.151 (aa), s.149 (iii), s.235 (ab), s.4C (5A)")
        self.assertEqual([s for _b, _n, s in subs], ["1", "aa", "iii", "ab", "5A"])

    def test_worked_example_not_stray(self):
        call = ("calculate_super_tax", {"income_under_4c": 100_000_000},
                agent_tools.run_tool("calculate_super_tax", {"income_under_4c": 100_000_000}))
        for text in (Q31, Q32):
            v = ai_verify.evaluate([call], [], text)
            self.assertNotEqual(v["checks"]["calculation"][0], "fail", text[:40])

    def test_unexplained_amount_still_flagged(self):
        call = ("calculate_super_tax", {"income_under_4c": 100_000_000},
                agent_tools.run_tool("calculate_super_tax", {"income_under_4c": 100_000_000}))
        v = ai_verify.evaluate([call], [], "Super tax on Rs 100 million is Rs 7,000,000.")
        self.assertEqual(v["checks"]["calculation"][0], "fail")

    def test_example_without_arithmetic_not_accepted(self):
        self.assertEqual(ai_verify.example_amounts("For example, the tax is Rs 48 million."), set())


class PromptTests(SimpleTestCase):
    def test_rules(self):
        p = ai_views.SYSTEM_PROMPT
        for words in ("s.12(2A)(i)", "statute prevails",   # B58: law figure first "8% of the whole income once it exceeds Rs 500 million",
                      "10.5% / 14.5% / 18.5%", "never the payer", "s.231B(2A) fixed advance tax",
                      "never \"verify first\"", "never call a card-only figure law text", "s.65F"):
            self.assertIn(words, p)