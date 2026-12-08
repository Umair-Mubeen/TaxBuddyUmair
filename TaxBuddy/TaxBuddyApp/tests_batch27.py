"""
Batch 27 — what-if and changed facts are never answered from an old calculation.
R39 / R55 failed in every run: after "What if I am not registered with PSEB?" the answer kept the PSEB
0.25% rate. The engine gives the right figure when the fact reaches it; now the user's own words reach it.

Expected figures (TY2026-27): salary Rs 2,400,000 -> 116,000 + 20% x 200,000 = 156,000 (clause (2)).
s.154A non-PSEB 1% final: Rs 2,000,000 -> 20,000; Rs 3,000,000 -> 30,000.

    python manage.py test TaxBuddyApp.tests_batch27 --settings=TaxBuddy.settings.local
"""
from datetime import datetime, timezone
from unittest import mock

from django.test import SimpleTestCase

from . import ai_cards, ai_context as C, ai_facts as F, ai_verify, tax_engine as E
from . import tax_rates_verified as V

TY = "2026-2027"


def _slabs(rt, ty):
    return (V.SALARY if rt == "salary" else V.BUSINESS)[ty][0]


class ParseTests(SimpleTestCase):
    def test_what_if_pseb(self):
        self.assertEqual(C.fact_changes("What if I am not registered with PSEB?"), ({"pseb_registered": False}, True))
        self.assertEqual(C.fact_changes("agar mera PSEB registration cancel ho jaye to?"),
                         ({"pseb_registered": False}, True))

    def test_status_statements(self):
        self.assertEqual(C.fact_changes("main non-filer hoon")[0], {"on_atl": False})
        self.assertEqual(C.fact_changes("Main ATL mein nahi hoon")[0], {"on_atl": False})
        self.assertEqual(C.fact_changes("I am PSEB registered")[0], {"pseb_registered": True})

    def test_general_questions_change_nothing(self):
        self.assertEqual(C.fact_changes("Is a non-filer's rate doubled under s.153?"), ({}, False))
        self.assertEqual(C.fact_changes("PSEB registration ka kya faida hai?"), ({}, False))

    def test_relative_dates(self):
        now = datetime(2026, 12, 8, tzinfo=timezone.utc)
        self.assertEqual(C.relative_dates("plot 2 saal pehle liya tha", now),
                         ["'2 saal pehle' = about December 2024 (after 1 July 2024)"])
        self.assertIn("before 1 July 2024", C.relative_dates("teen saal pehle kharida", now)[0])

    def test_suffix_carries_change_hint(self):
        s = C.turn_suffix("What if I am not registered with PSEB?", ai_cards.LANG_HINT["en"])
        self.assertIn("pseb_registered = false (a what-if)", s)
        self.assertIn("never reuse an earlier total", s)


@mock.patch.object(E, "_load_slabs", side_effect=_slabs)
class ConversationTests(SimpleTestCase):
    def _turn(self, q, **args):
        F.note_turn(q)
        return F.calculate_tax_profile(**args)

    def test_r39_what_if_applied_even_when_the_model_omits_it(self, _m):
        F.begin(None)
        self._turn("My salary is Rs 2.4 million and I have Rs 1 million of IT exports, PSEB registered.",
                   tax_year=TY, salary_income=2_400_000, export_proceeds=1_000_000, pseb_registered=True,
                   return_filed=True, wht_statements_filed=True)
        self._turn("Now increase my export income to Rs 2 million.", export_proceeds=2_000_000)
        r = self._turn("What if I am not registered with PSEB?")          # model passes nothing
        self.assertEqual(r["result"]["total_tax_liability"], 176_000)
        self.assertTrue(r["scenario"]["hypothetical"])
        self.assertEqual(r["applied_from_message"], {"pseb_registered": False})
        self.assertTrue(F._state()["data"]["scenarios"]["base"]["pseb_registered"]["value"])   # base unchanged

    def test_r55_shape(self, _m):
        F.begin(None)
        self._turn("I am a resident individual. Salary Rs 2.4 million, export proceeds Rs 1 million, PSEB registered.",
                   tax_year=TY, salary_income=2_400_000, export_proceeds=1_000_000, pseb_registered=True,
                   return_filed=True, wht_statements_filed=True)
        self._turn("Now increase my export proceeds to Rs. 3 million and keep everything else unchanged.",
                   export_proceeds=3_000_000)
        r = self._turn("What if I am no longer registered with PSEB but all other conditions are met?")
        self.assertEqual(r["result"]["total_tax_liability"], 186_000)

    def test_explicit_argument_still_wins(self, _m):
        F.begin(None)
        F.note_turn("What if I am not registered with PSEB?")
        r = F.calculate_tax_profile(tax_year=TY, salary_income=2_400_000, export_proceeds=1_000_000,
                                    pseb_registered=True, return_filed=True, wht_statements_filed=True)
        self.assertNotIn("applied_from_message", r)

    def test_confirmed_fact_replaced_is_reported(self, _m):
        F.begin(None)
        self._turn("Meri salary 24 lakh hai", tax_year=TY, salary_income=2_400_000)
        r = self._turn("Meri salary 30 lakh hai", salary_income=3_000_000)
        self.assertEqual(r["facts_replaced"], [{"fact": "salary_income", "was": 2_400_000, "now": 3_000_000}])
        self.assertTrue(any("replaced" in n for n in r["notes"]))


class VerifierTests(SimpleTestCase):
    def test_old_figure_after_a_change_is_not_verified(self):
        v = ai_verify.evaluate([("find_wht_rates", {"query": "154A"}, {"results": []})], [],
                               "Your total stays Rs 158,500.", user_text="What if I am not registered with PSEB?",
                               facts={"salary_income": 2_400_000, "pseb_registered": True})
        self.assertEqual(v["checks"]["facts_change"][0], "fail")
        self.assertEqual(v["status"], "not_verified")
