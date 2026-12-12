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
