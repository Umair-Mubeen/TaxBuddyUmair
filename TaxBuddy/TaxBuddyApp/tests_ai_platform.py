"""
Platform tests: answer verification status, connected provisions, feedback categories,
access control between browsers, share pages (no API calls).

    python manage.py test TaxBuddyApp.tests_ai_platform --settings=TaxBuddy.settings.local
"""
import json

from django.test import SimpleTestCase, TestCase


from TaxBuddyApp import agent_tools, ai_chats, ai_views
from TaxBuddyApp.models import AIConversation,AIMessage


class VerificationStatusTests(SimpleTestCase):
    def test_statuses(self):
        V = ai_views.verification_status
        self.assertIsNone(V([], [], "Only tax questions."))
        law = [("get_law_section", {"number": "149"}, {"section": "149", "text": "..."})]
        self.assertEqual(V(law, [], "s.149 ...")["status"], "verified")
        cond = [("calculate_tax_profile", {}, {"result": {"status": "conditional"}, "regime_decisions": []})]
        self.assertEqual(V(cond, [], "...")["status"], "conditional")
        self.assertEqual(V(law, [("ito", "241Z", False)], "...")["status"], "partial")
        notice = [("notice_guide", {}, {"section": "177"})]
        self.assertEqual(V(notice, [], "...")["status"], "review")
        failed = [("calculate_income_tax", {}, {"error": "No slabs"})]
        self.assertEqual(V(failed, [], "...")["status"], "not_verified")

    def test_source_chip_only_when_cited(self):
        chip = {"label": "Section 2, Income Tax Ordinance, 2001", "url": None}
        self.assertFalse(ai_views._source_cited(chip, "Final tax: s.169; minimum tax: s.113."))
        self.assertTrue(ai_views._source_cited(chip, "Defined in section 2(22)."))
        self.assertTrue(ai_views._source_cited({"label": "FBR withholding tax rate card 2026-2027"}, "x"))

    def test_prompt_version_and_coverage_rules(self):
        self.assertTrue(ai_views.PROMPT_VERSION)
        p = ai_views.CHAT_PAGE_PROMPT
        for words in ("NOT in it", "HYPOTHETICAL", "never double 0.25% or 1% for s.154A",   # Batch 20: rule 10(ca) replaced the old doubling rule
                      
                      "two tax years", "does not by itself make the input admissible"):
            self.assertIn(words.lower(), p.lower(), words)


class RelatedProvisionTests(SimpleTestCase):
    def test_154A_brings_rates_final_and_non_atl(self):
        r = agent_tools.get_law_section("ito", "154A")
        joined = " ".join(r["related"])
        for words in ("Division IVA", "s.169", "Tenth Schedule"):
            self.assertIn(words, joined)

    def test_related_schedules_exist(self):
        from . import law_search as L
        for p, d in (("III", "IVA"), ("III", "III"), ("III", "V"), ("I", "IX"), ("I", "IIB"), ("I", "VIII"),
                     ("IV", "XVIII")):
            self.assertTrue(L.get_schedule("ito", "First", p, division=d), f"Part {p} Division {d}")


class AccessAndFeedbackTests(TestCase):
    def setUp(self):
        self.a = self.client_class()
        self.b = self.client_class()
        self.a.cookies[ai_chats.COOKIE] = "A" * 30
        self.b.cookies[ai_chats.COOKIE] = "B" * 30
        owner_a = ai_chats.ai_guard._hash("uid:" + "A" * 30)
        self.conv = AIConversation.objects.create(owner=owner_a, cid="abc123chat", title="mine",
                                                  facts=json.dumps({"salary_income": 2400000}))
        self.msg = AIMessage.objects.create(conversation=self.conv, role="assistant", content="answer", status="ok")

    def test_other_browser_cannot_read_chat_or_give_feedback(self):
        self.assertEqual(self.a.get("/api/ai/chats/abc123chat/").status_code, 200)
        self.assertEqual(self.b.get("/api/ai/chats/abc123chat/").status_code, 404)
        r = self.b.post(f"/api/ai/messages/{self.msg.id}/feedback/", data=json.dumps({"value": -1}),
                        content_type="application/json")
        self.assertEqual(r.status_code, 404)

    def test_case_facts_not_in_chat_api(self):
        body = self.a.get("/api/ai/chats/abc123chat/").content.decode()
        self.assertNotIn("2400000", body)

    def test_feedback_category_saved(self):
        r = self.a.post(f"/api/ai/messages/{self.msg.id}/feedback/",
                        data=json.dumps({"value": -1, "category": "rate", "note": "1% hai"}),
                        content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.msg.refresh_from_db()
        self.assertEqual(self.msg.feedback_note, "[rate] 1% hai")
        self.a.post(f"/api/ai/messages/{self.msg.id}/feedback/",
                    data=json.dumps({"value": -1, "category": "<script>", "note": "x"}), content_type="application/json")
        self.msg.refresh_from_db()
        self.assertEqual(self.msg.feedback_note, "x")

    def test_share_page_noindex_and_revocable(self):
        self.conv.share_token = "tok123456789012345678"
        self.conv.save()
        page = self.client.get("/ai-chat/s/tok123456789012345678/")
        self.assertEqual(page.status_code, 200)
        self.assertIn('name="robots" content="noindex', page.content.decode())
        self.conv.share_token = None
        self.conv.save()
        self.assertEqual(self.client.get("/ai-chat/s/tok123456789012345678/").status_code, 404)

    def test_verify_saved_with_answer(self):
        mid = ai_chats.finish_turn(self.conv, "ok", [], "ok", verify={"status": "verified", "label": "x"})
        d = ai_chats._msg_dict(AIMessage.objects.get(pk=mid))
        self.assertEqual(d["verify"]["status"], "verified")