"""
Phase 8 tests: FBR notice helper (no API calls).
    python manage.py test TaxBuddyApp.tests_ai_notice --settings=TaxBuddy.settings.local
"""
import re
from datetime import date

from django.test import SimpleTestCase

from . import agent_tools, ai_cards, ai_notice as N, law_search as L


class NoticeDataTests(SimpleTestCase):
    def test_every_section_to_read_exists(self):
        for key, n in N.NOTICES.items():
            for book, sec in n["read"]:
                self.assertTrue(L.get_section(book, sec), f"{key}: {book} {sec} not in the law text")

    def test_cited_subsections_are_in_the_law(self):
        # every "(s.X(n))" in the limits points to text that exists in that section
        for (book, _sec), n in N.NOTICES.items():
            for line in n["limits"]:
                for num, sub in re.findall(r"s\.(\d+[A-Z]*)\((\d+[A-Z]?)\)", line):
                    t = L.get_section(book, num)
                    self.assertTrue(t and f"({sub})" in t["text"], f"{book} {num}({sub}) missing — {line}")

    def test_key_time_limits(self):
        self.assertIn("30 days from service", " ".join(N.NOTICES[("ito", "114(4)")]["limits"]))
        self.assertIn("1 year of the show cause", " ".join(N.NOTICES[("ito", "122(9)")]["limits"]))
        self.assertIn("180 days", " ".join(N.NOTICES[("ito", "120(3)")]["limits"]))
        self.assertIn("60 days", " ".join(N.NOTICES[("ito", "170")]["limits"]))


class NoticeToolTests(SimpleTestCase):
    def test_aliases(self):
        self.assertEqual(N.notice_guide("ito", "122")["section"], "122(9)")
        self.assertEqual(N.notice_guide("ito", "section 114(4)")["section"], "114(4)")
        self.assertEqual(N.notice_guide("sta", "11")["section"], "11E")
        self.assertIn("error", N.notice_guide("ito", "999"))

    def test_days_left_and_overdue(self):
        r = N.notice_guide("ito", "177", compliance_date="10-12-2026", today=date(2026, 12, 1))
        self.assertEqual(r["dates"]["days_left"], 9)
        r = N.notice_guide("ito", "177", compliance_date="2026-11-20", today=date(2026, 12, 1))
        self.assertLess(r["dates"]["days_left"], 0)
        self.assertIn("passed", r["dates"]["status"])

    def test_30_days_from_service(self):
        r = N.notice_guide("ito", "137", service_date="01-11-2026", today=date(2026, 11, 15))
        self.assertEqual(r["dates"]["30_days_from_service"], "2026-12-01")
        self.assertEqual(r["dates"]["days_left"], 16)

    def test_bad_date(self):
        r = N.notice_guide("ito", "176", compliance_date="next week")
        self.assertIn("note", r["dates"])

    def test_registered_as_agent_tool(self):
        self.assertIn("notice_guide", [t["name"] for t in agent_tools.TOOLS])
        self.assertEqual(agent_tools.run_tool("notice_guide", {"law": "ito", "section": "176"})["section"], "176")


class NoticeCardTests(SimpleTestCase):
    def test_card(self):
        res = N.notice_guide("ito", "114(4)", compliance_date="2026-12-10", today=date(2026, 12, 1))
        c = ai_cards.notice_card("notice_guide", {}, res, "roman")
        self.assertEqual(c["type"], "notice")
        self.assertIn(["Din baqi", "9"], c["extra"])
        self.assertIn(["Jawab ki tareekh", "10-12-2026"], c["extra"])
        self.assertFalse(c["overdue"])
        cards = ai_cards.build([("notice_guide", {}, res)], "roman")
        self.assertEqual(cards[0]["type"], "notice")

    def test_followups(self):
        f = ai_cards.followups([("notice_guide", {}, {"section": "177"})], "en")
        self.assertIn("Can I ask for more time to reply?", f)
