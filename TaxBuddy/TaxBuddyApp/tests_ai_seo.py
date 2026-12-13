"""Batch 4 tests: AI assistant landing content, article -> AI links, chat privacy.

    python manage.py test TaxBuddyApp.tests_ai_seo --settings=TaxBuddy.settings.local
"""
import json
import re

from django.test import TestCase

from . import ai_chats
from .models import AIConversation, AIMessage, Blog


class AILandingPageTests(TestCase):
    def setUp(self):
        r = self.client.get("/ai-chat/")
        self.assertEqual(r.status_code, 200)
        self.html = r.content.decode()

    def test_title_and_h1_server_rendered(self):
        title = re.search(r"<title>(.*?)</title>", self.html, re.S).group(1)
        self.assertIn("AI Tax Assistant Pakistan", title)
        self.assertIn("TaxBuddy Umair AI", title)
        # H1 and intro are in the HTML itself, not only built by JavaScript
        self.assertRegex(self.html, r"<h1>Your Intelligent Pakistani Tax Assistant</h1>")   # UI-1

    def test_examples_sources_links_privacy_in_html(self):
        for text in ("Explain input tax and output tax under Sales Tax Act 1990", "Income Tax Ordinance 2001", "Sales Tax Rules 2006",
                     "Where answers come from", "Privacy", "saved for this browser only"):
            self.assertIn(text, self.html)
        for url in ("/SalaryCalculator/", "/Withholding-Tax-Card/", "/atl-check/", "/glossary/", "/sros/"):
            self.assertIn(f'href="{url}"', self.html)

    def test_chat_ui_still_present(self):
        for el in ('id="taForm"', 'id="taInput"', 'id="taSend"', 'id="taList"', 'id="taShareBtn"'):
            self.assertIn(el, self.html)
        self.assertIn("var HELLO = col.innerHTML", self.html)
        self.assertIn("ask(b.dataset.q)", self.html)

    def test_page_indexable_and_jsonld_valid(self):
        self.assertIn('content="index, follow"', self.html)
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', self.html, re.S)
        self.assertTrue(blocks)
        for b in blocks:
            json.loads(b)


class ArticleToAITests(TestCase):
    def test_article_links_to_ai_with_question(self):
        Blog.objects.create(title="Section 236K advance tax", slug="s236k", content="<p>x</p>",
                            status="published", is_deleted=False)
        html = self.client.get("/articles/s236k/").content.decode()
        self.assertIn('href="/ai-chat/?q=Explain%20in%20simple%20words%3A%20Section%20236K%20advance%20tax"', html)
        self.assertIn('rel="nofollow"', html)


class ChatPrivacyTests(TestCase):
    """Access control is enforced by the owner cookie, not by robots/noindex."""

    def setUp(self):
        self.a, self.b = self.client_class(), self.client_class()
        self.a.cookies[ai_chats.COOKIE] = "A" * 30
        self.b.cookies[ai_chats.COOKIE] = "B" * 30
        self.conv = AIConversation.objects.create(owner=ai_chats.ai_guard._hash("uid:" + "A" * 30, "owner"),
                                                  cid="privchat01", title="mine")
        AIMessage.objects.create(conversation=self.conv, role="user", content="my question", status="ok")

    def post(self, client, url, body=None):
        return client.post(url, data=json.dumps(body or {}), content_type="application/json")

    def test_other_browser_cannot_rename_delete_or_share(self):
        self.assertEqual(self.post(self.b, "/api/ai/chats/privchat01/rename/", {"title": "x"}).status_code, 404)
        self.assertEqual(self.post(self.b, "/api/ai/chats/privchat01/delete/").status_code, 404)
        self.assertEqual(self.post(self.b, "/api/ai/chats/privchat01/share/", {"on": True}).status_code, 404)
        self.conv.refresh_from_db()
        self.assertEqual(self.conv.title, "mine")
        self.assertFalse(self.conv.is_deleted)
        self.assertIsNone(self.conv.share_token)

    def test_chat_list_shows_only_own_chats(self):
        self.assertIn("privchat01", self.a.get("/api/ai/chats/").content.decode())
        self.assertNotIn("privchat01", self.b.get("/api/ai/chats/").content.decode())

    def test_share_link_noindex_header_and_long_token(self):
        r = self.post(self.a, "/api/ai/chats/privchat01/share/", {"on": True})
        url = r.json()["share_url"]
        token = url.rstrip("/").rsplit("/", 1)[-1]
        self.assertGreaterEqual(len(token), 20)
        page = self.client.get(f"/ai-chat/s/{token}/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page["X-Robots-Tag"], "noindex, nofollow")
        self.assertIn('content="noindex', page.content.decode())

    def test_delete_revokes_share_link(self):
        r = self.post(self.a, "/api/ai/chats/privchat01/share/", {"on": True})
        token = r.json()["share_url"].rstrip("/").rsplit("/", 1)[-1]
        self.post(self.a, "/api/ai/chats/privchat01/delete/")
        self.assertEqual(self.client.get(f"/ai-chat/s/{token}/").status_code, 404)

    def test_shared_chats_not_in_sitemap_and_not_blocked_in_robots(self):
        self.assertNotIn("/ai-chat/s/", self.client.get("/sitemap.xml").content.decode())
        robots = self.client.get("/robots.txt").content.decode().splitlines()
        self.assertNotIn("Disallow: /ai-chat/s/", robots)   # Google must be able to read the noindex
        self.assertIn("Disallow: /api/ai/", robots)
