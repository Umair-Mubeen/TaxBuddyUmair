"""Batch 2 (P0 SEO) tests: legacy redirects, error status codes, public JSON-LD,
staff-only test pages, robots.txt.

    python manage.py test TaxBuddyApp.tests_p0 --settings=TaxBuddy.settings.local
"""
import json
import re
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from .models import Blog

APP = Path(__file__).resolve().parent


def _blog(slug, **kw):
    data = dict(title=slug.replace("-", " ").title(), content="<p>Body</p>",
                status="published", is_deleted=False, slug=slug)
    data.update(kw)
    return Blog.objects.create(**data)


class LegacyRedirectTests(TestCase):
    def test_existing_article_redirects_once_301(self):
        _blog("section-153-guide")
        r = self.client.get("/section-153-guide/")
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r["Location"], "/articles/section-153-guide/")

    def test_case_variant_redirects_to_stored_slug(self):
        _blog("section-153-guide")
        r = self.client.get("/Section-153-Guide/")
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r["Location"], "/articles/section-153-guide/")

    def test_unknown_slug_is_404_not_redirect(self):
        r = self.client.get("/no-such-article/")
        self.assertEqual(r.status_code, 404)

    def test_draft_and_deleted_are_404(self):
        _blog("draft-post", status="draft")
        _blog("deleted-post", is_deleted=True)
        self.assertEqual(self.client.get("/draft-post/").status_code, 404)
        self.assertEqual(self.client.get("/deleted-post/").status_code, 404)

    def test_real_routes_still_win_over_catch_all(self):
        self.assertEqual(self.client.get("/robots.txt").status_code, 200)
        self.assertEqual(self.client.get("/privacy-policy/").status_code, 200)


@override_settings(DEBUG=False)
class ErrorStatusTests(TestCase):
    def test_no_view_returns_exception_text(self):
        src = (APP / "views.py").read_text(encoding="utf-8")
        leaks = re.findall(r"HttpResponse\([^)\n]*str\(e\)", src)
        self.assertEqual(leaks, [])

    def test_view_error_is_500_without_details(self):
        self.client.raise_request_exception = False
        with mock.patch("TaxBuddyApp.views.render",
                        side_effect=RuntimeError("internal-detail-xyz")):
            r = self.client.get("/privacy-policy/")
        self.assertEqual(r.status_code, 500)
        self.assertNotIn(b"internal-detail-xyz", r.content)


class PublicSchemaTests(TestCase):
    def _blocks(self, html):
        return re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)

    def test_base_jsonld_valid_and_no_personal_contact(self):
        html = self.client.get("/privacy-policy/").content.decode()
        blocks = self._blocks(html)
        self.assertTrue(blocks)
        types = []
        for b in blocks:
            data = json.loads(b)                      # every block must parse
            types.append(data.get("@type"))
        self.assertIn("Organization", types)
        self.assertIn("WebSite", types)
        self.assertNotIn("LocalBusiness", types)
        joined = " ".join(blocks)
        self.assertNotIn('"telephone"', joined)
        self.assertNotIn('"email"', joined)
        self.assertNotIn("addressLocality", joined)

    def test_one_organization_id(self):
        ids = set()
        for f in (APP / "templates").rglob("*.html"):
            ids.update(re.findall(r'taxbuddyumair\.com/#(org\w*)"', f.read_text(encoding="utf-8", errors="ignore")))
        self.assertEqual(ids, {"organization"})


class TestPagesTests(TestCase):
    def test_anonymous_redirected(self):
        for url in ("/layout/", "/test/"):
            self.assertEqual(self.client.get(url).status_code, 302, url)

    def test_non_staff_forbidden(self):
        self.client.force_login(User.objects.create_user("u", password="pw-1234567"))
        for url in ("/layout/", "/test/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)


class RobotsTests(TestCase):
    def test_rules(self):
        body = self.client.get("/robots.txt").content.decode()
        lines = body.splitlines()
        for path in ("/admin/", "/login/", "/dashboard/", "/manage-", "/api/ai/"):
            self.assertIn(f"Disallow: {path}", lines)
        self.assertNotIn("Disallow: /Cpanel/", lines)
        self.assertNotIn("Disallow: /Login/", lines)
        # public content and shared-chat noindex pages must stay crawlable
        for path in ("/articles/", "/ai-chat/", "/ai-chat/s/", "/SalaryCalculator/"):
            self.assertFalse(any(l == f"Disallow: {path}" for l in lines), path)
        self.assertIn("Sitemap: https://www.taxbuddyumair.com/sitemap.xml", lines)
