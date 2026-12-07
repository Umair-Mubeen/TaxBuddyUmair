"""Batch 16 — /atl-check/: ATL status title, Form ATL-U and late-filer consequences from section 182A."""
import re

from django.test import SimpleTestCase, TestCase

LAW = open(__import__("pathlib").Path(__file__).resolve().parent / "law_texts" / "ito_2001.txt",
           encoding="utf-8", errors="ignore").read()
P = " ".join(LAW.split())


class Section182AWordsTests(SimpleTestCase):
    def test_page_claims_rest_on_the_law(self):
        for words in ("shall not purchase, acquire, or otherwise obtain ownership or beneficial interest in any property",
                      "for a period of six months",
                      "furnishes an undertaking before the Commissioner",
                      "not be allowed, for that tax year, to carry forward any loss",
                      "not be issued refund during the period the person is not included in the active taxpayers",
                      "twenty-five] thousand in case of an individual"):
            self.assertIn(words, P, words)


class AtlPageTests(TestCase):
    def test_page_has_atl_u_section(self):
        r = self.client.get("/atl-check/")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("<title>ATL Status Check Online", html)
        self.assertIn('id="atl-u"', html)
        self.assertIn("six months", html)
        self.assertIn("section 182A(3)", html)
        self.assertIn('href="/withholding-tax-rates/"', html)
        self.assertEqual(len(re.findall(r"<h1[ >]", html)), 1)
