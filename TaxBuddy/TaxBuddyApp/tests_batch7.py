"""Batch 7 tests: topic hub pages, editorial policy, internal links, sitemap.

    python manage.py test TaxBuddyApp.tests_batch7 --settings=TaxBuddy.settings.local
"""
import json
import re

from django.test import TestCase
from django.urls import reverse

from . import topic_hubs
from .models import Blog


class TopicHubTests(TestCase):
    def setUp(self):
        Blog.objects.create(title="Salary tax on bonus 2026-27", slug="salary-bonus", content="x",
                            status="published", is_deleted=False)
        Blog.objects.create(title="Section 236C advance tax on property sale", slug="s236c", content="x",
                            status="published", is_deleted=False)
        Blog.objects.create(title="Salary draft", slug="salary-draft", content="x", status="draft")

    def test_every_hub_renders_with_tools_and_links(self):
        for slug in topic_hubs.ORDER:
            r = self.client.get(f"/tax-guides/{slug}/")
            self.assertEqual(r.status_code, 200, slug)
            html = r.content.decode()
            hub = topic_hubs.HUBS[slug]
            self.assertIn(f"<h1>{hub['h1']}</h1>", html)
            for _, name in hub["tools"]:
                self.assertIn(f'href="{reverse(name)}"', html, (slug, name))
            self.assertIn('href="/sales-tax-guides/"', html)
            self.assertIn('href="/editorial-policy/"', html)
            self.assertIn('content="index, follow"', html)
            for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
                json.loads(b)

    def test_articles_matched_by_topic_and_published_only(self):
        salary = self.client.get("/tax-guides/salary/").content.decode()
        self.assertIn('href="/articles/salary-bonus/"', salary)
        self.assertNotIn("salary-draft", salary)
        self.assertNotIn('href="/articles/s236c/"', salary)
        prop = self.client.get("/tax-guides/property/").content.decode()
        self.assertIn('href="/articles/s236c/"', prop)

    def test_unknown_topic_404(self):
        self.assertEqual(self.client.get("/tax-guides/no-such-topic/").status_code, 404)

    def test_no_rates_hardcoded_in_hub_intros(self):
        for slug, hub in topic_hubs.HUBS.items():
            for para in hub["intro"]:
                # tax rates live on the rate pages only (the 75% salary test is a rule, not a rate)
                self.assertNotRegex(para.replace("75%", ""), r"\d+(\.\d+)?\s*%", slug)


class EditorialAndLinksTests(TestCase):
    def test_editorial_policy_page(self):
        r = self.client.get("/editorial-policy/")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for text in ("Editorial policy", "Sources we rely on", "Corrections", "not affiliated with"):
            self.assertIn(text, html)

    def test_linked_from_footer_guides_and_articles(self):
        self.assertIn('href="/editorial-policy/"', self.client.get("/privacy-policy/").content.decode())
        guides = self.client.get("/income-tax-guides/").content.decode()
        self.assertIn('href="/tax-guides/salary/"', guides)
        self.assertIn('href="/tax-guides/overseas-pakistanis/"', guides)
        Blog.objects.create(title="Any post", slug="any-post", content="x", status="published", is_deleted=False)
        self.assertIn('href="/editorial-policy/"', self.client.get("/articles/any-post/").content.decode())

    def test_sitemap_lists_hubs_and_policy(self):
        xml = self.client.get("/sitemap.xml").content.decode()
        for slug in topic_hubs.ORDER:
            self.assertIn(f"/tax-guides/{slug}/", xml)
        self.assertIn("/editorial-policy/", xml)
