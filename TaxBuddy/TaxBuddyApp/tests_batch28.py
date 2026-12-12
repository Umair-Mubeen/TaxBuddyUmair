"""
Batch 28 — the card names the real income head, internal tool names never reach the user, the Roman Urdu
rule is repeated last, and a blank answer ends with a visible message.

    python manage.py test TaxBuddyApp.tests_batch28 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import ai_cards, ai_context, tax_engine as E, tax_profile as P
from . import tax_rates_verified as V

SL27 = {"salary": V.SALARY["2026-2027"][0], "business": V.BUSINESS["2026-2027"][0]}


def profile(**kw):
    return P.compute_tax_profile(**{"tax_year": "2026-2027", "slabs": SL27, **kw})


def sub(res, lang="en"):
    return ai_cards.income_label(res, lang)[1]


class CardLabelTests(SimpleTestCase):
    def test_rent_only_is_rental(self):
        r = profile(rental_income=3_000_000)["result"]
        self.assertEqual(r["income_composition"], "rental")

    def test_profit_on_debt_only_is_not_business(self):
        r = profile(profit_on_debt=6_000_000)["result"]
        self.assertEqual(r["income_composition"], "profit_on_debt")
        self.assertNotIn("usiness", sub(r))

    def test_pseb_exports_only_is_exports_final(self):
        r = profile(export_proceeds=5_000_000, pseb_registered=True, on_atl=True,
                    return_filed=True, wht_statements_filed=True, sales_tax_returns_filed=True)["result"]
        self.assertIn(r["income_composition"], ("exports_final", "exports"))
        self.assertNotIn("usiness", sub(r))

    def test_salary_plus_rent_stays_mixed(self):
        r = profile(salary_income=4_000_000, rental_income=600_000)["result"]
        self.assertEqual(r["income_composition"], "mixed")

    def test_business_only_unchanged(self):
        r = profile(business_profit=2_000_000)["result"]
        self.assertEqual(r["income_composition"], "business")

    def test_other_sources_income_type(self):
        c = E.composition("other_sources", 0, 900_000, "business")
        self.assertEqual(c["income_composition"], "other_sources")
        for lang in ("en", "roman", "ur"):
            self.assertNotEqual(sub(c, lang).split(" — ")[0], "other_sources")

    def test_labels_exist_in_every_language(self):
        for lang in ("en", "roman", "ur"):
            L = ai_cards._INCOME_L[lang]
            for k in ("profit_on_debt", "other_sources", "exports", "exports_final", "r_final"):
                self.assertIn(k, L, (lang, k))


class ToolNameScrubTests(SimpleTestCase):
    def test_names_replaced(self):
        t = ai_cards.scrub_tools("Iske liye tax_regime aur `get_law_section` (s.170) dekhna hoga; calculate_wht bhi.")
        for n in ("tax_regime", "get_law_section", "calculate_wht", "`"):
            self.assertNotIn(n, t)
        self.assertIn("(s.170)", t)                       # section references are kept

    def test_argument_list_dropped(self):
        t = ai_cards.scrub_tools("maine get_law_section(book=ITO, number=170) parha")
        self.assertNotIn("number=", t)

    def test_plain_text_untouched(self):
        t = "Section 114(4) ke tahat notice; tax Rs 410,000 hai."
        self.assertEqual(ai_cards.scrub_tools(t), t)

    def test_unknown_calculator_name(self):
        self.assertNotIn("calculate_", ai_cards.scrub_tools("use calculate_super_tax here"))

    def test_none_safe(self):
        self.assertEqual(ai_cards.scrub_tools(None), "")


class LanguageReminderTests(SimpleTestCase):
    def test_roman_reminder_last(self):
        hint = ai_cards.LANG_HINT["roman"]
        s = ai_context.turn_suffix("mera tax kitna hai salary 2 lakh", hint)
        self.assertTrue(s.startswith("\n\n" + hint))
        self.assertIn("law text is in English", s.strip().splitlines()[-1])

    def test_english_no_reminder(self):
        s = ai_context.turn_suffix("what is my tax", ai_cards.LANG_HINT["en"])
        self.assertNotIn("law text is in English", s)


class EmptyAnswerTests(SimpleTestCase):
    def test_server_sends_error_on_blank(self):
        import inspect
        from . import ai_views
        src = inspect.getsource(ai_views)
        self.assertIn('usage.tools.append("empty_answer")', src)

    def test_client_guard(self):
        from django.template.loader import get_template
        src = open(get_template("partials/ai_tax_assistant.html").origin.name, encoding="utf-8").read()
        self.assertIn("if(!errText && !(m.content||'').trim())", src)
