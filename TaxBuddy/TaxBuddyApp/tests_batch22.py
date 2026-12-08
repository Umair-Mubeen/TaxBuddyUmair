"""
Batch 22 — law text reaches the model without blind truncation.
Seen live (7 Dec 2026, Q5): "I could not retrieve rule 10 in this session". The Tenth Schedule is 9,778
characters and rule 10 (the non-ATL exceptions) started at 8,566, past the old 9,000 cut.

    python manage.py test TaxBuddyApp.tests_batch22 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import agent_tools, law_search as L, tax_profile as P


def _full_section(num):
    b = L._parse("ito")
    s = b["sections"][num]
    return "\n".join(b["lines"][s["start"]:s["end"]])


class WholeUnitTests(SimpleTestCase):
    def test_tenth_schedule_whole_with_rule_10(self):
        r = L.get_schedule("ito", "Tenth")
        self.assertFalse(r["truncated"])
        plain = P._plain(r["text"])
        for words in ("(ca) tax collected or deducted under section 154a", "(i) tax deducted under section 235"):
            self.assertIn(words, plain)

    def test_rule_1_read_alone_carries_rule_10(self):
        r = agent_tools.get_law_schedule("ito", "Tenth", clause="1")
        self.assertIn("rule_10_exceptions", r)
        self.assertIn("154A", r["rule_10_exceptions"])


class PagingTests(SimpleTestCase):
    def test_long_section_pages_lose_nothing(self):
        full = _full_section("2")
        pages = L._paginate(full)
        self.assertGreater(len(pages), 1)
        self.assertEqual("".join(pages), full)
        self.assertTrue(all(len(p) <= L.SOFT_MAX_CHARS for p in pages))

    def test_pages_start_at_a_numbered_unit(self):
        for p in L._paginate(_full_section("2"))[1:]:
            self.assertRegex(p[:12], r"^\W{0,6}(?:\d{1,3}[A-Z]{0,3}\.|\(\d{1,3}[A-Z]{0,4}\))")

    def test_result_lists_other_pages_and_page_param_works(self):
        r1 = L.get_section("ito", "2")
        self.assertTrue(r1["truncated"])
        self.assertEqual((r1["page"], r1["pages"]), (1, len(L._paginate(_full_section("2")))))
        self.assertTrue(any(x.startswith("page 2:") for x in r1["other_pages"]))
        self.assertIn("before saying the law is silent", r1["note"])
        r2 = agent_tools.get_law_section("ito", "2", page=2)
        self.assertEqual(r2["page"], 2)
        self.assertNotEqual(r1["text"], r2["text"])

    def test_page_out_of_range_is_clamped(self):
        r = L.get_section("ito", "2", page=99)
        self.assertEqual(r["page"], r["pages"])

    def test_short_section_unchanged(self):
        r = L.get_section("ito", "15A")
        self.assertFalse(r["truncated"])
        self.assertNotIn("pages", r)

    def test_tool_schemas_offer_page(self):
        names = {t["name"]: t for t in agent_tools.TOOLS}
        for n in ("get_law_section", "get_law_schedule"):
            self.assertIn("page", names[n]["input_schema"]["properties"])
