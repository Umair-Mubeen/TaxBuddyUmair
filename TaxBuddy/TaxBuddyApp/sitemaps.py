from datetime import date

from django.contrib.sitemaps import Sitemap
from django.urls import reverse

# Bump this whenever you update the calculators / static tool pages
# (e.g. after a Finance Act rate change) so Google sees a fresh signal.
TOOLS_LASTMOD = date(2026, 11, 26)

# Pages whose content changed after TOOLS_LASTMOD — the real date of the change.
# When you change a page's content, add or update its line here.
PAGE_LASTMOD = {
    'SalaryCalculator': date(2026, 12, 5),       # take-home examples, legal basis (Batch 3)
    'ai_tax_assistant': date(2026, 12, 5),       # server-rendered landing content (Batch 4)
    'income_tax_rates': date(2026, 12, 5),       # own page: salary, business, company, 4C, 4AB (Batch 5)
    'income_tax_guides': date(2026, 12, 5),      # topic hub links (Batch 7)
    'editorial_policy': date(2026, 12, 5),       # new page (Batch 7)
    'tax_calculators': date(2026, 12, 6),        # new page: all calculators (Batch 9)
}


def page_lastmod(name):
    return PAGE_LASTMOD.get(name, TOOLS_LASTMOD)

from .models import Blog, GlossaryTerm, Instrument


class BlogSitemap(Sitemap):
    """Published blog articles."""
    changefreq = 'weekly'
    priority = 0.8
    protocol = 'https'

    def items(self):
        return Blog.objects.filter(
            status='published',
            is_deleted=False
        ).order_by('-updated_at')

    def lastmod(self, obj):
        return obj.updated_at

    def location(self, obj):
        # Prefer reverse() so the sitemap follows urls.py automatically.
        # If Blog has get_absolute_url(), Django uses it and you can delete this.
        # VERIFY the URL name below matches urls.py.
        return reverse('BlogDetails', kwargs={'slug': obj.slug})


class BlogCategorySitemap(Sitemap):
    """Blog category listing pages (income tax / sales tax)."""
    changefreq = 'weekly'
    priority = 0.6
    protocol = 'https'

    def items(self):
        # Keep in sync with the categories linked in navbar.html
        return ['income-tax', 'sales-tax']

    def location(self, slug):
        return reverse('viewBlogs_category', kwargs={'slug': slug})


class GlossarySitemap(Sitemap):
    """Individual glossary term pages — one indexable page per term."""
    changefreq = 'monthly'
    priority = 0.6
    protocol = 'https'

    def items(self):
        return GlossaryTerm.objects.filter(is_active=True).order_by('term')

    def location(self, obj):
        return reverse('glossary_detail', kwargs={'slug': obj.slug})


class SROSitemap(Sitemap):
    """SRO / circular / notification detail pages."""
    changefreq = 'monthly'
    priority = 0.7
    protocol = 'https'

    def items(self):
        return Instrument.objects.all().order_by('-issue_date')

    def lastmod(self, obj):
        # Instrument has no updated_at field; issue_date is the closest signal.
        return obj.issue_date

    def location(self, obj):
        return reverse('sro_detail', kwargs={'slug': obj.slug})


class HomeSitemap(Sitemap):
    """Homepage on its own so it can carry priority 1.0."""
    changefreq = 'weekly'
    priority = 1.0
    protocol = 'https'

    def lastmod(self, item):
        return page_lastmod(item)

    def items(self):
        return ['index']

    def location(self, item):
        return reverse(item)


class StaticSitemap(Sitemap):
    """Core content and tool landing pages."""
    changefreq = 'monthly'
    priority = 0.8
    protocol = 'https'

    def lastmod(self, item):
        return page_lastmod(item)

    def items(self):
        return [
            'about_us',
            'contact',
            'atl_check',
            'tax_calendar',
            'fbr_iris_guide',
            'income_tax_guides',
            'sales_tax_guides',
            'income_tax_rates',
            'withholding_tax_rates',
            'question_list',
            'online_services',
            'viewBlogs',
            'sro_list',
            'glossary_list',
        ]

    def location(self, item):
        return reverse(item)


class LegalSitemap(Sitemap):
    """Policy pages — indexable but low priority."""
    changefreq = 'yearly'
    priority = 0.3
    protocol = 'https'

    def lastmod(self, item):
        return PAGE_LASTMOD.get(item)

    def items(self):
        return [
            'privacy_policy',
            'terms_and_conditions',
            'editorial_policy',
        ]

    def location(self, item):
        return reverse(item)


class CalculatorSitemap(Sitemap):
    """Interactive tools — highest-value pages after the homepage."""
    changefreq = 'monthly'
    priority = 0.9
    protocol = 'https'

    def lastmod(self, item):
        return page_lastmod(item)

    def items(self):
        return [
            'tax_calculators',
            'SalaryCalculator',
            'BusinessCalculator',
            'AOPCalculator',
            'PropertyCalculator',
            'TaxCalculator4C',
            'Withholding_Tax_Card',
            'refund_analyzer',
            'freelancer_calculator',
            'karachi_fmv_calculator',
            'advance_tax_calculator',
            'capital_gains_tax_calculator',
            'pta_mobile_tax',
            'zakat_calculator',
            'ai_tax_assistant',
            'ai_smart_calculator',
            'vehicle_tax_calculator',
            'section_153_calculator',
            'late_filing_calculator',
            'filing_checker',
            'salary_rate_history',
        ]

    def location(self, item):
        return reverse(item)


# ---------------------------------------------------------------------------
# Register in urls.py:
#
# from .sitemaps import (
#     HomeSitemap, StaticSitemap, LegalSitemap, CalculatorSitemap,
#     BlogSitemap, BlogCategorySitemap, GlossarySitemap, SROSitemap,
# )
#
# sitemaps = {
#     'home':        HomeSitemap,
#     'calculators': CalculatorSitemap,
#     'static':      StaticSitemap,
#     'blog':        BlogSitemap,
#     'categories':  BlogCategorySitemap,
#     'sros':        SROSitemap,
#     'glossary':    GlossarySitemap,
#     'legal':       LegalSitemap,
# }
# ---------------------------------------------------------------------------


class TopicHubSitemap(Sitemap):
    """Topic hub pages (/tax-guides/<slug>/)."""
    changefreq = 'weekly'
    priority = 0.8
    protocol = 'https'

    def lastmod(self, item):
        # newest article on the hub, or the day the hubs went live
        from django.db.models import Q
        from .topic_hubs import HUBS
        match = Q()
        for word in HUBS[item]["keywords"]:
            match |= Q(title__icontains=word)
        newest = (Blog.objects.filter(status='published', is_deleted=False).filter(match)
                  .order_by('-updated_at').values_list('updated_at', flat=True).first())
        start = date(2026, 12, 5)
        return max(newest.date(), start) if newest else start

    def items(self):
        from .topic_hubs import ORDER
        return ORDER

    def location(self, item):
        return reverse('topic_hub', args=[item])
