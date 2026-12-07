"""Batch 17 — AI Assistant privacy: no ad script on shared chats, no caching of chat data,
e-mail / mobile numbers masked before storing, withholding-agent wording."""
import json
import secrets

from django.test import TestCase

from . import ai_cards
from .ai_chats import mask_pii
from .models import AIConversation, AIMessage


class MaskTests(TestCase):
    def test_email_and_mobile_are_masked(self):
        s = mask_pii("mail me at umair.k+tax@example.com or call 0300-1234567 / +92 321 7654321")
        self.assertNotIn("example.com", s)
        self.assertIn("[email]", s)
        self.assertNotIn("1234567", s)
        self.assertNotIn("7654321", s)
        self.assertIn("03**-****567", s)

    def test_cnic_ntn_and_amounts_unchanged_behaviour(self):
        s = mask_pii("CNIC 42101-1234567-1, NTN 1234567-8, salary Rs 300000 per month, 2026-2027")
        self.assertIn("*****-*******-1", s)
        self.assertIn("*******-8", s)
        self.assertIn("300000", s)            # amounts are not personal identifiers
        self.assertIn("2026-2027", s)


class SharedChatTests(TestCase):
    def setUp(self):
        self.token = secrets.token_urlsafe(16)
        conv = AIConversation.objects.create(owner="x" * 32, cid="abc123", title="Rent tax", share_token=self.token)
        AIMessage.objects.create(conversation=conv, role="user", content="Rent tax?")
        AIMessage.objects.create(conversation=conv, role="assistant", content="Answer", status="ok")

    def test_shared_page_has_no_ad_script_and_is_not_cached(self):
        r = self.client.get(f"/ai-chat/s/{self.token}/")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertNotIn("pagead2.googlesyndication.com/pagead/js/adsbygoogle.js", html)
        self.assertEqual(r["X-Robots-Tag"], "noindex, nofollow")
        self.assertIn("no-store", r["Cache-Control"])
        self.assertEqual(r["Referrer-Policy"], "no-referrer")

    def test_other_pages_keep_adsense(self):
        r = self.client.get("/ai-chat/")
        self.assertIn("pagead2.googlesyndication.com/pagead/js/adsbygoogle.js", r.content.decode())


class ChatApiCacheTests(TestCase):
    def test_chat_list_not_cached(self):
        r = self.client.get("/api/ai/chats/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r["Cache-Control"])


class WordingTests(TestCase):
    def test_no_tenant_in_rental_followups(self):
        text = json.dumps(ai_cards.__dict__.get("FOLLOWUPS") or {}, ensure_ascii=False) if hasattr(ai_cards, "FOLLOWUPS") else \
            open(ai_cards.__file__, encoding="utf-8").read()
        self.assertNotIn("my tenant deduct", text)
        self.assertIn("withholding agent deduct from my rent", text)
