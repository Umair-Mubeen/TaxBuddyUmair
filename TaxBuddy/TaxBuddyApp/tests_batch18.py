"""Batch 18 — citation book attribution: Sales Tax Act references in lists and table rows are
checked against the STA, not reported as non-existent ITO sections. Existence alone never
makes a claim "supported"; a provision that exists in neither law stays "fabricated"."""
from django.test import SimpleTestCase

from . import agent_tools, ai_evidence, cite_check

Q6_ANSWER = """Bottom line: No input tax is restricted. Sales tax payable is Rs 150,000.

Output tax: Rs 1,000,000
90% limit under s.8B(1): 90% × Rs 1,000,000 = Rs 900,000
Carry-forward: under the first proviso to s.10(1), excess input is carried forward.

Reference: Section 8B(1), 8B(2), 10(1) and its first proviso, Sales Tax Act 1990, as amended up to Finance Act 2026; read with Sections 7, 8 and 73."""

Q9_ROW = ("Charge\t18% of the value of a taxable supply (s.3(1)(a), as read)\t"
          "Income tax on the seller's receipt for the sale of goods (s.153(1)(a))\n"
          "Reference: Section 153(1)(a), Income Tax Ordinance 2001; Section 3(1), Sales Tax Act 1990.")


def _calls(*pairs):
    out = []
    for book, num in pairs:
        out.append(("get_law_section", {"book": book, "number": num}, agent_tools.get_law_section(book, num)))
    return out


def _claims(answer, calls):
    led = ai_evidence.build(calls, [], answer)
    return {c["atom"]: c for c in led["claims"] if c["category"] in ("section_reference", "subsection_reference")}


class ExtractTests(SimpleTestCase):
    def test_list_takes_the_book_named_at_its_end(self):
        line = Q6_ANSWER.splitlines()[-1]
        self.assertEqual({(b, n) for b, n, _u, _l in cite_check.extract(line)},
                         {("sta", "8B"), ("sta", "10"), ("sta", "7"), ("sta", "8"), ("sta", "73")})
        self.assertEqual(cite_check.extract_subs(line), [("sta", "8B", "1"), ("sta", "8B", "2"), ("sta", "10", "1")])

    def test_mixed_reference_line_keeps_each_book(self):
        books = {(b, n) for b, n, _u, _l in cite_check.extract(Q9_ROW.splitlines()[1])}
        self.assertIn(("ito", "153"), books)
        self.assertIn(("sta", "3"), books)

    def test_prose_mention_of_the_act_does_not_capture_an_ito_reference(self):
        line = "Under s.39(3) the gift is income, unlike the Sales Tax Act rules on supplies."
        self.assertEqual(cite_check.extract(line)[0][:2], ("ito", "39"))


class EvidenceTests(SimpleTestCase):
    def test_q6_sta_sections_are_not_fabricated(self):
        claims = _claims(Q6_ANSWER, _calls(("sta", "8B"), ("sta", "10")))
        for atom in ("8B", "10", "8B(1)", "10(1)"):
            self.assertIn(atom, claims)
            self.assertNotEqual(claims[atom]["result"], "fabricated", (atom, claims[atom]["reason"]))
        self.assertEqual(claims["8B"]["result"], "supported")          # its text was read in this answer

    def test_q9_table_row_sub_unit_goes_to_sta(self):
        claims = _claims(Q9_ROW, _calls(("sta", "3"), ("ito", "153")))
        self.assertNotEqual(claims["3(1)"]["result"], "fabricated", claims["3(1)"]["reason"])
        self.assertEqual(claims["153(1)"]["result"], "supported")

    def test_existence_alone_is_not_support(self):
        # STA 8B exists, but no text read in this answer contains or names it
        claims = _claims(Q6_ANSWER, _calls(("sta", "3")))
        self.assertEqual(claims["8B"]["result"], "unsupported")
        self.assertIn("not read", claims["8B"]["reason"])

    def test_provision_in_neither_law_stays_fabricated(self):
        answer = "Under s.8Z of the Sales Tax Act 1990 input is refunded.\nReference: Section 8Z, Sales Tax Act 1990."
        claims = _claims(answer, _calls(("sta", "8B")))
        self.assertEqual(claims["8Z"]["result"], "fabricated")

    def test_ito_answer_without_sta_context_is_unchanged(self):
        answer = "Section 8B does not apply.\nReference: Section 8B, Income Tax Ordinance 2001."
        claims = _claims(answer, _calls(("ito", "153")))
        self.assertEqual(claims["8B"]["result"], "fabricated")       # no ITO s.8B, and the answer is not about the STA
