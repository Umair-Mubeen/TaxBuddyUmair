"""
Claim-level evidence and strict verification (ai_evidence.py, ai_verify._strict).

    python manage.py test TaxBuddyApp.tests_ai_evidence --settings=TaxBuddy.settings.local

Unit tests only: no language model is called. Answers are written by hand; tool results are the real
law text (agent_tools) or small hand-made results where a scenario needs one.
"""
import json

from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase

from . import agent_tools as A
from . import ai_chats, ai_evidence, ai_review, ai_verify, cite_check
from .models import AIConversation, AIMessage

SCHEDULE = ("get_law_schedule", {"book": "ito", "schedule": "first", "part": "III", "division": "III"})


def evaluate(calls, answer, question=""):
    """Run tools that have no hand-made result, then the same checks the chat runs."""
    full = [(n, a, r if r is not None else A.run_tool(n, a)) for n, a, *rest in calls for r in [rest[0] if rest else None]]
    tracker = cite_check.Tracker(question=question)
    for n, a, r in full:
        tracker.add_tool(n, a, r)
    clean, bad = cite_check.check(answer, tracker)
    return ai_verify.evaluate(full, bad, clean, user_text=question)


def claims(v, category=None):
    return [c for c in v["evidence"]["claims"] if category is None or c["category"] == category]


def law(section, text, book="ito"):
    return ("get_law_section", {"book": book, "number": section}, {"section": section, "text": text})


class PrimaryEvidenceTests(SimpleTestCase):
    def test_valid_primary_evidence_is_verified_and_fully_recorded(self):
        v = evaluate([SCHEDULE], "A company in toll manufacturing has tax deducted at 9% of the gross amount "
                                 "(First Schedule, Part III, Division III).")
        self.assertEqual(v["status"], "verified")
        self.assertEqual(v["dimensions"]["legal"]["status"], "verified")
        c = claims(v, "rate")[0]
        self.assertTrue(c["id"].startswith("C") and c["atom"] == "9%" and c["result"] == "supported")
        e = c["evidence"][0]
        self.assertEqual((e["type"], e["relationship"]), ("primary", "supports"))
        src = v["evidence"]["sources"][e["source"]]
        self.assertEqual(src["tool"], "get_law_schedule")
        self.assertEqual(src["document"]["id"], "ito_2001")
        self.assertIn("Finance Act 2026", src["document"]["version"])
        self.assertEqual(src["document"]["consolidated_upto"], "2026-06-30")
        self.assertIsNone(src["effective_date"])                       # not in the text: null, never guessed
        self.assertIsNone(src["url"])
        excerpt = next(x for x in src["excerpts"] if x["eid"] == e["excerpt"])
        self.assertIn("9%", excerpt["text"])
        self.assertGreater(len(excerpt["text"]), 120)                  # the clause, not a bare snippet
        tool = next(t for t in v["evidence"]["tools"] if t["id"] == e["tool"])
        self.assertEqual(tool["tool"], "get_law_schedule")

    def test_no_detected_claim_is_not_proof(self):
        v = evaluate([SCHEDULE], "Withholding on payments for goods and services is explained in the schedule.")
        self.assertNotEqual(v["status"], "verified")
        self.assertEqual(v["dimensions"]["legal"]["status"], "not_established")


class SecondaryEvidenceTests(SimpleTestCase):
    SRO = ("find_sro", {"query": "solar"}, {"source": "TaxBuddy SRO tracker database", "results": [
        {"number": "SRO 1234(I)/2025", "subject": "Reduced rate", "summary": "The rate on solar panels is 6%.",
         "url": "/sros/sro-1234-i-2025/"}]})

    def test_sro_summary_alone_never_verifies(self):
        v = evaluate([self.SRO], "Under SRO 1234(I)/2025 the rate on solar panels is 6%.")
        self.assertNotEqual(v["status"], "verified")
        self.assertEqual(v["status"], "partial")
        rate = claims(v, "rate")[0]
        self.assertEqual(rate["result"], "supported_secondary")
        self.assertEqual(rate["evidence"][0]["type"], "secondary")
        sro = claims(v, "sro_reference")[0]
        self.assertEqual(sro["result"], "supported_secondary")
        self.assertEqual(v["evidence"]["sources"][sro["evidence"][0]["source"]]["url"], "/sros/sro-1234-i-2025/")

    def test_fabricated_sro_number(self):
        v = evaluate([SCHEDULE], "SRO 555(I)/2026 reduced the toll manufacturing rate for companies to 9%.")
        self.assertEqual(v["status"], "not_verified")
        self.assertEqual(claims(v, "sro_reference")[0]["result"], "unsupported")
        self.assertEqual(v["dimensions"]["citation"]["status"], "fail")

    def test_unsupported_exemption(self):
        v = evaluate([law("149", "(1) Every employer paying salary to an employee shall deduct tax.")],
                     "Salary of a government employee is exempt from tax under section 149.")
        ex = claims(v, "exemption")[0]
        self.assertIn(ex["result"], ("unsupported", "supported_secondary"))
        self.assertNotEqual(v["status"], "verified")


class HallucinationTests(SimpleTestCase):
    def test_fabricated_section(self):
        v = evaluate([SCHEDULE], "Under section 147Z, tax at 9% applies to toll manufacturing, subject to conditions.")
        sec = [c for c in claims(v, "section_reference") if c["atom"] == "147Z"][0]
        self.assertEqual(sec["result"], "fabricated")
        self.assertEqual(sec["evidence"][0]["relationship"], "contradicts")
        self.assertEqual(v["status"], "not_verified")

    def test_fabricated_subsection(self):
        v = evaluate([("get_law_section", {"book": "ito", "number": "153"})],
                     "Section 153(9) requires the deduction, subject to conditions.")
        sub = claims(v, "subsection_reference")[0]
        self.assertEqual((sub["atom"], sub["result"]), ("153(9)", "fabricated"))
        self.assertEqual(v["status"], "not_verified")

    def test_regime_contradicted_by_regime_table(self):
        v = evaluate([("tax_regime", {"provision": "153"})],
                     "Tax deducted under section 153 on services is final tax.")
        reg = claims(v, "regime")[0]
        self.assertEqual(reg["result"], "contradicted")
        self.assertEqual(v["status"], "not_verified")

    def test_regime_supported_by_statutory_words(self):
        v = evaluate([("tax_regime", {"provision": "153"}), ("get_law_section", {"book": "ito", "number": "153"})],
                     "Under section 153 the tax deducted is minimum tax, except for a listed company.")
        reg = claims(v, "regime")[0]
        self.assertEqual(reg["result"], "supported")
        self.assertEqual(reg["evidence"][0]["type"], "primary")


class TaxYearTests(SimpleTestCase):
    def test_current_text_is_not_evidence_for_an_earlier_year(self):
        v = evaluate([SCHEDULE], "In tax year 2024-25 a company in toll manufacturing paid 9% of the gross amount.",
                     question="What was the toll manufacturing rate for tax year 2024-25?")
        c = claims(v, "rate")[0]
        self.assertEqual(c["result"], "not_applicable_year")
        self.assertEqual(v["dimensions"]["tax_year"]["status"], "partial")
        self.assertEqual(v["status"], "partial")
        self.assertEqual(v["evidence"]["tax_year"]["asked"], "2024-25")


class CalculationVsLawTests(SimpleTestCase):
    ENGINE = ("calculate_super_tax", {"income": 1_000_000, "tax_year": "2026-2027"},
              {"result": {"income": 1_000_000, "tax": 120_000, "tax_year": "2026-2027"}})

    def test_correct_arithmetic_with_unsupported_rate(self):
        v = evaluate([self.ENGINE], "Tax = 12% × Rs 1,000,000 = Rs 120,000.")
        self.assertEqual(v["dimensions"]["calculation"]["status"], "ok")
        self.assertEqual(claims(v, "rate")[0]["result"], "unsupported")
        self.assertEqual(v["status"], "partial")                       # maths right, law not shown

    def test_wrong_rate_against_the_law_text(self):
        v = evaluate([SCHEDULE, self.ENGINE], "A company in toll manufacturing pays 12% of the gross amount, "
                                              "so Rs 1,000,000 x 12% = Rs 120,000.")
        self.assertNotEqual(v["status"], "verified")
        self.assertEqual(claims(v, "rate")[0]["result"], "unsupported")

    def test_calculator_alone_never_makes_the_law_verified(self):
        v = evaluate([self.ENGINE], "Your super tax is Rs 120,000 for tax year 2026-27.")
        self.assertEqual(v["status"], "calculated")
        self.assertNotEqual(v["dimensions"]["legal"]["status"], "verified")


class ConflictAndProvisoTests(SimpleTestCase):
    def test_secondary_conflicting_with_primary(self):
        card = ("find_wht_rates", {"query": "236K"}, {"source": "TaxBuddy WHT rate card database", "matches": [
            {"uid": "236K_x", "section": "236K", "filer": 5.0, "non_filer": 10.0, "tax_type": "Adjustable"}]})
        v = evaluate([law("236K", "(1) Every person responsible for registering a transfer shall collect "
                                  "advance tax at the rate of 3% of the fair market value."), card],
                     "Under section 236K the buyer pays 5% advance tax.")
        c = claims(v, "rate")[0]
        self.assertEqual(c["result"], "conflict")
        rels = {e["relationship"] for e in c["evidence"]}
        self.assertEqual(rels, {"supports", "contradicts"})
        self.assertEqual(v["status"], "not_verified")

    PROVISO = law("233", "(1) Every person paying brokerage or commission shall deduct tax at the rate of "
                         "12% of the gross amount. Provided that no tax shall be deducted where the "
                         "amount does not exceed fifty thousand rupees.\n(2) Tax deducted is final.")

    def test_missing_proviso_downgrades(self):
        v = evaluate([self.PROVISO], "Tax on commission is deducted at 12% (section 233).")
        c = claims(v, "rate")[0]
        self.assertEqual(c["result"], "exceptions_not_addressed")
        src = v["evidence"]["sources"][c["evidence"][0]["source"]]
        self.assertTrue(any("Provided that" in p for x in src["excerpts"] for p in x["exceptions"]))
        self.assertEqual(v["status"], "partial")

    def test_proviso_addressed_passes(self):
        v = evaluate([self.PROVISO], "Tax on commission is deducted at 12% (section 233), except where the "
                                     "amount does not exceed Rs 50,000.")
        self.assertEqual(claims(v, "rate")[0]["result"], "supported")
        self.assertEqual(v["status"], "verified")

    def test_mixed_claims(self):
        v = evaluate([SCHEDULE], "A company in toll manufacturing pays 9% of the gross amount. A retailer pays 17%.")
        results = {c["atom"]: c["result"] for c in claims(v, "rate")}
        self.assertEqual(results, {"9%": "supported", "17%": "unsupported"})
        self.assertEqual(v["status"], "partial")
        self.assertIn("17%", v["label"])


class RedactionTests(SimpleTestCase):
    def test_sensitive_inputs_and_outputs(self):
        self.assertEqual(ai_evidence.sanitize_input("check_atl", {"ntn_or_cnic": "4210112345671"}),
                         {"ntn_or_cnic": "[redacted]"})
        self.assertEqual(ai_evidence.sanitize_output("check_atl", {"found": True, "name": "ALI KHAN", "ntn": "1234567"}),
                         {"found": True})
        s = ai_evidence.sanitize_input("calculate_tax_profile", {"salary": 2_400_000, "employee_name": "Ali",
                                                                 "note": "my cnic 42101-1234567-1, call 0300 1234567"})
        self.assertEqual(s["salary"], 2_400_000)
        self.assertEqual(s["employee_name"], "[redacted]")
        self.assertNotIn("1234567-1", s["note"])
        self.assertNotIn("1234567", s["note"].replace("[cnic]", ""))

    def test_claim_text_masked(self):
        v = evaluate([SCHEDULE], "For CNIC 42101-1234567-1, a company in toll manufacturing pays 9% of the gross amount.")
        self.assertNotIn("1234567", json.dumps(v["evidence"]))

    def test_ledger_stays_small(self):
        answer = " ".join(f"Rate {i}% applies." for i in range(1, 60))
        v = evaluate([SCHEDULE], answer)
        self.assertLessEqual(len(json.dumps(v["evidence"]).encode()), ai_evidence.MAX_LEDGER_BYTES)
        self.assertLessEqual(len(v["evidence"]["claims"]), ai_evidence.MAX_CLAIMS)


class PersistenceTests(TestCase):
    def setUp(self):
        self.conv = AIConversation.objects.create(owner="o", cid="evid1", title="t", share_token="ShareTok_evid12345")
        AIMessage.objects.create(conversation=self.conv, role="user", content="toll rate?")

    def _save(self):
        v = evaluate([SCHEDULE], "A company in toll manufacturing pays 9% of the gross amount.")
        saved = {"status": v["status"], "label": v["label"], "dimensions": v["dimensions"]}
        mid = ai_chats.finish_turn(self.conv, "A company in toll manufacturing pays 9% of the gross amount.", [],
                                   "ok", verify=saved, evidence=v["evidence"])
        return mid, v

    def test_evidence_persisted_and_retrieved(self):
        mid, v = self._save()
        data = json.loads(AIMessage.objects.get(pk=mid).sources)
        self.assertEqual(data["evidence"]["v"], ai_evidence.LEDGER_VERSION)
        self.assertEqual(data["verify"]["dimensions"]["legal"]["status"], "verified")
        d = ai_review.detail(mid)
        self.assertFalse(d["legacy"])
        self.assertEqual(len(d["groups"]["supported"]), 1)
        self.assertIn("9%", d["groups"]["supported"][0]["evidence"][0]["excerpt_text"])

    def test_browser_and_shared_link_get_only_the_badge(self):
        mid, _v = self._save()
        m = ai_chats._msg_dict(AIMessage.objects.get(pk=mid))
        self.assertEqual(set(m["verify"]), {"status", "label"})
        self.assertNotIn("evidence", m)
        html = self.client.get("/ai-chat/s/ShareTok_evid12345/").content.decode()
        self.assertNotIn("excerpts", html)
        self.assertNotIn("toll manufacturing], —", html)

    def test_historical_formats_still_load_and_are_not_relabelled(self):
        old_list = AIMessage.objects.create(conversation=self.conv, role="assistant", content="old",
                                            sources=json.dumps([{"label": "s.149", "url": "/x"}]))
        old_dict = AIMessage.objects.create(conversation=self.conv, role="assistant", content="old2",
                                            sources=json.dumps({"chips": [], "verify": {"status": "verified",
                                                                                        "label": "Fully verified"}}))
        broken = AIMessage.objects.create(conversation=self.conv, role="assistant", content="old3", sources="{not json")
        self.assertEqual(ai_chats._msg_dict(old_list)["sources"][0]["label"], "s.149")
        self.assertEqual(ai_chats._msg_dict(old_dict)["verify"]["status"], "verified")      # kept as stored
        self.assertIsNone(ai_chats._msg_dict(broken)["verify"])
        d = ai_review.detail(old_dict.id)
        self.assertTrue(d["legacy"])
        self.assertEqual(d["claims"], [])
        self.assertTrue(ai_review.detail(broken.id)["legacy"])


class AdminAuditPageTests(TestCase):
    def setUp(self):
        u = get_user_model().objects.create_superuser("adm", "adm@example.com", "x")
        self.client.force_login(u)
        conv = AIConversation.objects.create(owner="o", cid="evid2", title="t")
        AIMessage.objects.create(conversation=conv, role="user", content="rates?")
        v = evaluate([SCHEDULE], "A company in toll manufacturing pays 9% of the gross amount. A retailer pays 17%.")
        self.mid = ai_chats.finish_turn(conv, "answer", [], "ok",
                                        verify={"status": v["status"], "label": v["label"],
                                                "dimensions": v["dimensions"]}, evidence=v["evidence"])

    def test_detail_page_shows_claims_and_evidence(self):
        html = self.client.get(f"/admin/TaxBuddyApp/aiusage/review/{self.mid}/").content.decode()
        for words in ("Verification decision", "Missing or insufficient evidence", "17%", "Supported by applicable",
                      "9%", "Income Tax Ordinance, 2001", "legal"):
            self.assertIn(words, html)

    def test_queue_lists_audit_and_claim_counts(self):
        html = self.client.get("/admin/TaxBuddyApp/aiusage/review/?kind=audit").content.decode()
        self.assertIn(f"Audit #{self.mid}", html)
        self.assertIn("1 missing", html)
        csv_text = self.client.get("/admin/TaxBuddyApp/aiusage/review/?kind=audit&format=csv").content.decode()
        self.assertIn("claims_missing", csv_text)

    def test_unknown_message_404(self):
        self.assertEqual(self.client.get("/admin/TaxBuddyApp/aiusage/review/999999/").status_code, 404)


class StreamPersistenceTests(TestCase):
    """The real chat pipeline (scripted model): the ledger is saved with the answer; the browser gets the badge only."""

    def test_stream_saves_ledger_and_sends_badge_only(self):
        from types import SimpleNamespace as N
        from unittest import mock
        from . import ai_views
        from .tests_ai_reliability import _Msg, _Stream
        conv = AIConversation.objects.create(owner="o", cid="evid3", title="t")
        AIMessage.objects.create(conversation=conv, role="user", content="q")
        tool = N(type="tool_use", id="t1", name="get_law_schedule", input=SCHEDULE[1])
        answer = "A company in toll manufacturing has tax deducted at 9% of the gross amount. A retailer pays 17%."
        msgs = iter([_Msg("tool_use", [tool]), _Msg("end_turn", [N(type="text", text=answer)])])
        client = mock.Mock()
        client.messages.stream.side_effect = lambda **k: _Stream(next(msgs))
        with mock.patch.object(ai_views, "_client", return_value=client):
            out = "".join(ai_views._stream_agent("sys", [{"role": "user", "content": "q"}], conv=conv, user_msg="q"))
        events = [json.loads(l[6:]) for l in out.split("\n") if l.startswith("data: ")]
        badge = next(e for e in events if e["t"] == "cards")["verify"]
        self.assertEqual(set(badge), {"status", "label"})
        self.assertEqual(badge["status"], "partial")
        self.assertNotIn("\"claims\"", out)          # the ledger never goes to the browser
        self.assertNotIn("\"dimensions\"", out)
        m = AIMessage.objects.filter(conversation=conv, role="assistant").latest("id")
        data = json.loads(m.sources)
        self.assertEqual(data["verify"]["status"], "partial")
        self.assertEqual(data["verify"]["dimensions"]["legal"]["status"], "partial")
        results = {c["atom"]: c["result"] for c in data["evidence"]["claims"]}
        self.assertEqual(results, {"9%": "supported", "17%": "unsupported"})
