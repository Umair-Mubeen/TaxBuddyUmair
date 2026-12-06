"""Batch 11 — homepage speed: no unused queries, same page."""
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from .models import Blog


class HomepageSpeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for i in range(8):
            Blog.objects.create(title=f"Guide {i}", slug=f"guide-{i}", content="word " * 500,
                                status="published", type=["income_tax", "sales_tax"][i % 2])

    def test_homepage_ok_and_no_random_or_mcq_queries(self):
        with CaptureQueriesContext(connection) as q:
            r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        sql = " ".join(x["sql"] for x in q.captured_queries)
        self.assertNotIn("RAND()", sql.upper())
        self.assertNotIn("TaxBuddyApp_question", sql)
        self.assertNotIn("TaxBuddyApp_withholdingtaxrate", sql)
        self.assertLessEqual(len(q.captured_queries), 14)

    def test_featured_guides_skip_article_text_but_still_show(self):
        r = self.client.get("/")
        self.assertContains(r, "Guide 7")
        from .templatetags.home_tags import featured_guides
        g = featured_guides(2)[0]
        self.assertIn("content", g.get_deferred_fields())
