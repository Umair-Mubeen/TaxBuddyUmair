"""
Fixes from the shared-chat review (1 Dec 2026), no API calls:
law cards / source chips only for sections the answer cites, omitted section labelled with its book,
duplicate calc cards, salary + other income card label, English questions detected as English,
cut-off answer recovery, and the s.39(3) / s.7B / s.153 settled points.

    python manage.py test TaxBuddyApp.tests_ai_review3 --settings=TaxBuddy.settings.local
"""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, TestCase

from . import agent_tools, ai_cards, ai_views


class CitedCardTests(SimpleTestCase):
    ANSWER = ("1. Exemption\n2. Deductible allowance under s.60D\nRs 200,000 exempt.\n"
              "Reference: Sections 9, 10, 53, 60D, 61 and 63, Income Tax Ordinance 2001")

    def test_bare_number_is_not_a_citation(self):
        self.assertFalse(ai_cards.section_cited("Section 2", self.ANSWER))
        for ref in ("Section 61", "Section 63", "Section 60D", "Section 9"):
            self.assertTrue(ai_cards.section_cited(ref, self.ANSWER), ref)
        self.assertTrue(ai_cards.section_cited("First Schedule Part I Division I", "x"))

    def test_consistent_drops_uncited_law_card(self):
        cards = [{"type": "law", "ref": "Section 2"}, {"type": "law", "ref": "Section 61"}]
        self.assertEqual([c["ref"] for c in ai_cards.consistent(cards, self.ANSWER)], ["Section 61"])

    def test_source_chip(self):
        self.assertFalse(ai_views._source_cited({"label": "Section 2, Income Tax Ordinance, 2001"}, self.ANSWER))
        self.assertTrue(ai_views._source_cited({"label": "Rule 81B, Income Tax Rules, 2002"}, "Rule 81B(2) says"))

    def test_omitted_section_has_book(self):
        r = agent_tools.get_law_section("ito", "62")
        self.assertTrue(r.get("omitted"))
        self.assertEqual(r["book"], "Income Tax Ordinance, 2001")
        chips = ai_views._tool_sources("get_law_section", {"book": "ito", "number": "62"}, r)
        self.assertNotIn("None", " ".join(c["label"] for c in chips))


class CardTests(TestCase):
    def test_same_tool_twice_one_card(self):
        res = {"result": {"super_tax": 0, "rate_percent": 0}, "tax_nature": {"type": "separate tax"}}
        calls = [("calculate_super_tax", {"income": 22000000}, res)] * 2
        cards = [c for c in ai_cards.build(calls) if c["type"] == "calc"]
        self.assertLessEqual(len(cards), 1)

    def test_salary_plus_other_income_label(self):
        from . import tax_engine
        res = tax_engine.income_tax("salary", 3_000_000, "2026-2027", other_income=2_000_000)   # real engine output
        c = ai_cards.calc_card("calculate_income_tax", {"income_type": "salary", "tax_year": "2026-2027"}, res)
        self.assertEqual(c["title"], "Individual Income Tax")
        self.assertTrue(c["subtitle"].startswith("Mixed Income — Non-Salaried Rates"))


class LanguageTests(SimpleTestCase):
    def test_english_with_me_and_to(self):
        q = ("My tax consultant told me that all foreign remittances are exempt from income tax under Section "
             "111(4). Therefore, I do not need to declare my foreign freelance income. Is this legally correct?")
        self.assertEqual(ai_cards.detect_lang(q), "en")

    def test_roman_still_roman(self):
        for q in ("Main Karachi mein software development services provide karta hoon. Mujhe registration "
                  "karwani hai ya nahi?", "salary 1 lakh hai tax kitna", "kya filer ho",
                  "Agar main non filer hoon to property tax kitna lagega 1 crore ki"):
            self.assertEqual(ai_cards.detect_lang(q), "roman", q)


class _Stream:
    def __init__(self, text, stop):
        self.text_stream = [text]
        self._msg = SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)],
                                    usage=SimpleNamespace(input_tokens=1, output_tokens=1,
                                                          cache_read_input_tokens=0, cache_creation_input_tokens=0))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self._msg


class CutOffAnswerTests(SimpleTestCase):
    def test_max_tokens_answer_is_completed(self):
        full = "Bottom line: payable sales tax is nil.\n\nWorking: ... complete ...\n\nReference: Section 8B, Sales Tax Act 1990"
        client = mock.Mock()
        client.messages.stream.return_value = _Stream("Bottom line: payable sales tax is nil.\n\n**Working", "max_tokens")
        client.messages.create.return_value = SimpleNamespace(
            content=[SimpleNamespace(type="text", text=full)],
            usage=SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0,
                                  cache_creation_input_tokens=0))
        with mock.patch.object(ai_views, "_client", return_value=client), \
                mock.patch.object(ai_views.ai_chats, "finish_turn", return_value=1) as fin:
            out = "".join(ai_views._stream_agent("sys", [{"role": "user", "content": "q"}]))
        self.assertIn('"t": "fix"', out)
        self.assertIn("complete", fin.call_args[0][1])

    def test_alternate_merges_same_roles(self):
        m = ai_views._alternate([{"role": "user", "content": "a"}, {"role": "user", "content": "b"},
                                 {"role": "assistant", "content": "c"}])
        self.assertEqual([x["role"] for x in m], ["user", "assistant"])
        self.assertEqual(len(m[0]["content"]), 2)


class SettledLawTests(SimpleTestCase):
    def test_prompt_has_new_points(self):
        p = ai_views.CHAT_PAGE_PROMPT
        for words in ("that reverses the section", "s.151(3)(b)", "working independently", "400,000"):
            self.assertIn(words, p)

    def test_law_text_backs_them(self):
        from . import law_search as L
        t = " ".join(L.get_section("ito", "39")["text"].split())
        self.assertIn("otherwise than by a crossed cheque drawn on a bank or through a banking channel", t)
        self.assertIn("from a person holding a National Tax Number", t)
        t = " ".join(L.get_section("ito", "151")["text"].split())
        self.assertIn("profit on debt is taxable under section 7B", t)
        t = " ".join((L.get_schedule("ito", "First", "III", division="III") or {})["text"].split())
        self.assertIn("software engineers or developers, working independently", t)