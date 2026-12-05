"""Batch 7 — topic hubs + editorial policy: edits views.py, urls.py and sitemaps.py.
Run once from the folder that contains manage.py:
    python apply_batch7.py
Keeps CRLF, makes .bak backups, stops without writing if a file does not match.
Delete this script and the .bak files afterwards.
"""
import json
import shutil
import sys
from pathlib import Path

EDITS = json.loads('{"TaxBuddyApp/views.py": [["        \\"history\\": history,\\n    })\\n", "        \\"history\\": history,\\n    })\\n\\n# \\u2500\\u2500 Topic hubs + editorial policy (Batch 7) \\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\u2500\\ndef topic_hub(request, slug):\\n    \\"\\"\\"/tax-guides/<slug>/ \\u2014 one hub per topic cluster (see topic_hubs.py).\\"\\"\\"\\n    from . import topic_hubs\\n    hub = topic_hubs.HUBS.get(slug)\\n    if not hub:\\n        raise Http404(\\"Unknown topic\\")\\n    match = Q()\\n    for word in hub[\\"keywords\\"]:\\n        match |= Q(title__icontains=word)\\n    articles = (Blog.objects.filter(status=\'published\', is_deleted=False)\\n                .filter(match).order_by(\'-id\').only(\'title\', \'slug\')[:30])\\n    others = [(s, topic_hubs.HUBS[s][\\"h1\\"]) for s in topic_hubs.ORDER if s != slug]\\n    return render(request, \\"partials/topic_hub.html\\", {\\n        \\"hub\\": hub, \\"slug\\": slug, \\"articles\\": articles, \\"other_hubs\\": others,\\n        \\"meta_title\\": f\\"{hub[\'title\']} | TaxBuddy Umair\\",\\n        \\"meta_description\\": hub[\\"description\\"],\\n    })\\n\\n\\ndef editorial_policy(request):\\n    return render(request, \\"partials/editorial_policy.html\\", {\\n        \\"meta_title\\": \\"Editorial Policy \\u2014 How TaxBuddy Umair Checks Tax Content\\",\\n        \\"meta_description\\": \\"How TaxBuddy Umair researches, verifies, updates and corrects its Pakistan tax \\"\\n                            \\"guides, calculators and AI assistant answers.\\",\\n    })\\n"]], "TaxBuddyApp/urls.py": [["from .sitemaps import (\\n    HomeSitemap, StaticSitemap, LegalSitemap, CalculatorSitemap,\\n    BlogSitemap, BlogCategorySitemap, GlossarySitemap, SROSitemap,\\n", "from .sitemaps import (\\n    HomeSitemap, StaticSitemap, LegalSitemap, CalculatorSitemap, TopicHubSitemap,\\n    BlogSitemap, BlogCategorySitemap, GlossarySitemap, SROSitemap,\\n"], ["    \'legal\':       LegalSitemap,\\n}\\n", "    \'legal\':       LegalSitemap,\\n    \'topics\':      TopicHubSitemap,\\n}\\n"], ["    path(\'sales-tax-guides/\', views.sales_tax_guides, name=\'sales_tax_guides\'),\\n    path(\'income-tax-rates/\', views.income_tax_rates, name=\'income_tax_rates\'),\\n", "    path(\'sales-tax-guides/\', views.sales_tax_guides, name=\'sales_tax_guides\'),\\n    path(\'tax-guides/<slug:slug>/\', views.topic_hub, name=\'topic_hub\'),\\n    path(\'editorial-policy/\', views.editorial_policy, name=\'editorial_policy\'),\\n    path(\'income-tax-rates/\', views.income_tax_rates, name=\'income_tax_rates\'),\\n"]], "TaxBuddyApp/sitemaps.py": [["            \'terms_and_conditions\',\\n        ]\\n", "            \'terms_and_conditions\',\\n            \'editorial_policy\',\\n        ]\\n"], ["# }\\n# ---------------------------------------------------------------------------", "# }\\n# ---------------------------------------------------------------------------\\n\\n\\nclass TopicHubSitemap(Sitemap):\\n    \\"\\"\\"Topic hub pages (/tax-guides/<slug>/).\\"\\"\\"\\n    changefreq = \'weekly\'\\n    priority = 0.8\\n    protocol = \'https\'\\n\\n    def items(self):\\n        from .topic_hubs import ORDER\\n        return ORDER\\n\\n    def location(self, item):\\n        return reverse(\'topic_hub\', args=[item])\\n"]]}')
out = {}
for rel, pairs in EDITS.items():
    path = Path(rel)
    if not path.exists():
        sys.exit(f"STOP: {path} not found. Run this next to manage.py.")
    raw = path.read_bytes()
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if rel.endswith("views.py") and "def topic_hub(" in text:
        sys.exit("STOP: Batch 7 already applied to views.py")
    for i, (old, new) in enumerate(pairs, 1):
        if text.count(old) != 1:
            sys.exit(f"STOP: {path} edit {i} does not match your file. Nothing was written. Send me this file.")
        text = text.replace(old, new)
    out[path] = (text, crlf)
for path, (text, crlf) in out.items():
    shutil.copy2(path, str(path) + ".bak")
    path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    print("updated", path)
print("Done.")
