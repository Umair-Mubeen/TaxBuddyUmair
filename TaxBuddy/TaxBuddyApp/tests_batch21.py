"""
Batch 21 (part 1) — old text quoted in a footnote that runs on to the next page is no longer read as live law.

Rule: a live footnote marker ("3[and 6% of the") points to a footnote printed on the same page. Run-on old
text keeps the markers of the page it came from. Below a 2+ blank-line gap under a mid-sentence line, a block
with 2+ such orphan markers and none of this page's markers is old text. Found in ITO 2001 (law_texts):
  * First Schedule Part II (s.148): pre-FA2020 table — pulses 2%, coal 4%, ship breakers 4.5%, plastics 1.75% / 4.5%.
  * First Schedule Part I Division VII (s.37A): pre-FA2024 table rows 4-5 and the mutual fund provisos.
  * Second Schedule Part IV: omitted clause (72B) provisos (IRIS-issued exemption certificate, 125% cap).

    python manage.py test TaxBuddyApp.tests_batch21 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import law_search as L


def text(*a, **k):
    return L.get_schedule("ito", *a, **k).get("text", "")


class OldTableNotLiveTests(SimpleTestCase):
    def test_s148_old_plastics_table_gone(self):
        t = text("first", part="II")
        for old in ("Persons importing pulses", "Persons importing coal", "1.75%", "Ship breakers on import"):
            self.assertNotIn(old, t, old)

    def test_s148_current_table_kept(self):
        t = text("first", part="II")
        self.assertIn("Part I of the", t)
        self.assertIn("Part III of", t)
        self.assertIn("6% of the", t)
        self.assertIn("S.R.O 1125(I)/2011", t)          # current proviso (a): 1%
        self.assertIn("pharmaceutical products", t)      # current proviso (b): 4%

    def test_cgt_old_rows_gone(self):
        full = "\n".join(L._parse("ito")["lines"])
        self.assertNotIn("Future 0% 0% 5% 5% 5% 5%", full)
        self.assertNotIn("cash settled derivatives traded on the stock\nexchange shall be 5% for the tax years 2018", full)

    def test_omitted_72B_provisos_gone(self):
        full = "\n".join(L._parse("ito")["lines"])
        self.assertNotIn("automatically processed and issued by IRIS upon expiry", full)

    def test_other_books_unchanged_by_rule(self):
        # the rule only moves blocks with orphan markers; these books had none
        for b in ("sta", "it_rules", "st_rules"):
            self.assertTrue(L._parse(b)["lines"])


class RuleUnitTests(SimpleTestCase):
    PAGE_BODY = ["live text 1[and 3.5% of the", "", "", "",
                 "2. Old row", "3", "[3A old coal 4%", "7. old 6%]", "plastic 3[ ] 1.75%"]

    def test_orphans_moved(self):
        block = ["1", "  The expression added by the Finance Act, 2022."]
        body, blk = L._drop_orphan_old_text(list(self.PAGE_BODY), list(block))
        self.assertEqual(body[0], "live text 1[and 3.5% of the")
        self.assertNotIn("[3A old coal 4%", body)
        self.assertIn("[3A old coal 4%", blk)

    def test_live_marker_blocks_move(self):
        block = ["3", "  Substituted by the Finance Act, 2020."]       # footnote 3 IS on this page
        body, _blk = L._drop_orphan_old_text(list(self.PAGE_BODY), list(block))
        self.assertIn("[3A old coal 4%", body)

    def test_no_footnotes_no_change(self):
        body, _ = L._drop_orphan_old_text(list(self.PAGE_BODY), [])
        self.assertEqual(body, self.PAGE_BODY)


# ── part 2: old versions for a past tax year ──────────────────────────────────────────────────────
from datetime import datetime, timezone  # noqa: E402

from . import agent_tools, ai_context, ai_evidence  # noqa: E402

NOW = datetime(2026, 12, 12, 10, tzinfo=timezone.utc)


class TaxYearEndTests(SimpleTestCase):
    def test_forms(self):
        for v, want in (("2019-2020", 2020), ("2019-20", 2020), ("TY2020", 2020), (2020, 2020), ("", None)):
            self.assertEqual(L.tax_year_end(v), want, v)


class OldVersionTests(SimpleTestCase):
    def test_s148_old_table_for_ty2020(self):
        r = L.get_schedule("ito", "first", part="II", tax_year="2019-2020")
        self.assertEqual(r["as_of_tax_year"], "2019-2020")
        first = r["older_versions"][0]
        self.assertEqual(first["year"], 2020)
        self.assertIn("Finance Act, 2020", first["by"])
        self.assertIn("1.75%", first["old_text"])      # joined from the next page
        self.assertIn("CURRENT law", r["history_note"])
        self.assertNotIn("1.75%", r["text"])           # the live text stays clean

    def test_current_year_adds_nothing(self):
        r = L.get_schedule("ito", "first", part="II", tax_year="2026-2027")
        self.assertNotIn("older_versions", r)
        self.assertNotIn("older_versions", L.get_schedule("ito", "first", part="II"))

    def test_later_acts_only(self):
        r = L.get_schedule("ito", "first", part="II", tax_year="2022-2023")
        self.assertTrue(all(o["year"] >= 2023 for o in r["older_versions"]))

    def test_section_tax_year(self):
        r = L.get_section("ito", "37A", tax_year="2022-2023")
        self.assertIn("as_of_tax_year", r)

    def test_cgt_division_vii_ty2024(self):
        r = L.get_schedule("ito", "first", part="I", division="VII", tax_year="2023-2024")
        self.assertTrue(any(o["year"] == 2024 and "Division VII" in o["change"] for o in r["older_versions"]))

    def test_tool_passes_tax_year(self):
        r = agent_tools.get_law_schedule("ito", "First", part="II", tax_year="2019-2020")
        self.assertTrue(r["older_versions"])
        names = {t["name"]: t for t in agent_tools.TOOLS}
        for n in ("get_law_section", "get_law_schedule"):
            self.assertIn("tax_year", names[n]["input_schema"]["properties"])


class PastYearHintTests(SimpleTestCase):
    def test_named_past_year(self):
        for q in ("tax year 2019-20 mein plastic import par 148 rate?", "TY2020 ka rate", "2018-2019 ka return"):
            self.assertIn("Past tax year asked", ai_context.past_year_hint(q, NOW), q)

    def test_current_or_none(self):
        self.assertEqual(ai_context.past_year_hint("tax year 2026-27 ka rate", NOW), "")
        self.assertEqual(ai_context.past_year_hint("mera tax kitna hai", NOW), "")
        self.assertEqual(ai_context.past_year_hint("Rs 2019 ka bill", NOW), "")


class EvidenceTests(SimpleTestCase):
    def test_old_text_is_secondary_only(self):
        res = L.get_schedule("ito", "first", part="II", tax_year="2019-2020")
        srcs, _tools = ai_evidence._sources([("get_law_schedule", {"book": "ito", "schedule": "First", "part": "II",
                                                                  "tax_year": "2019-2020"}, res)], "")
        old = [s for s in srcs if "1.75%" in s.text]
        self.assertTrue(old)
        self.assertTrue(all(s.type == "secondary" for s in old))

    def test_no_tax_year_no_old_source(self):
        res = L.get_schedule("ito", "first", part="II")
        srcs, _tools = ai_evidence._sources([("get_law_schedule", {"book": "ito", "schedule": "First", "part": "II"},
                                              res)], "")
        self.assertFalse([s for s in srcs if "1.75%" in s.text])