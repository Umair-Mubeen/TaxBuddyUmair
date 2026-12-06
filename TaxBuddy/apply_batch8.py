"""Batch 8 — P3 clean-up: WHT 'Distribution' tab, remove debug prints,
real per-page sitemap lastmod, delete the unused templates/robots.txt.
Run once from the folder that contains manage.py:
    python apply_batch8.py
Keeps CRLF, makes .bak backups, stops without writing if a file does not match.
Delete this script and the .bak files afterwards.
"""
import json
import shutil
import sys
from pathlib import Path

EDITS = json.loads('{"TaxBuddyApp/views.py": [["    try:\\n        print(category_slug)\\n        questions = Question.objects.prefetch_related(\\"options\\").order_by(\\"id\\")\\n", "    try:\\n        questions = Question.objects.prefetch_related(\\"options\\").order_by(\\"id\\")\\n"], ["        questions = Question.objects.prefetch_related(\\"options\\").order_by(\\"id\\")\\n        print(questions)\\n        selected_category = None\\n", "        questions = Question.objects.prefetch_related(\\"options\\").order_by(\\"id\\")\\n        selected_category = None\\n"], ["\\n            print(all_categories)\\n            # Exact slug match first\\n", "\\n            # Exact slug match first\\n"], ["            {\'key\': \'goods\', \'label\': \'\\ud83d\\uded2 Goods\'},\\n            {\'key\': \'services\', \'label\': \'\\ud83d\\udcbc Services\'},\\n", "            {\'key\': \'goods\', \'label\': \'\\ud83d\\uded2 Goods\'},\\n            {\'key\': \'distribution\', \'label\': \'\\ud83d\\ude9a Distribution\'},   # 236G rows with cat=\'distribution\'\\n            {\'key\': \'services\', \'label\': \'\\ud83d\\udcbc Services\'},\\n"], ["        ]\\n        print(categories)\\n        return render(request, \'partials/wht_calculator.html\', {\\n", "        ]\\n        return render(request, \'partials/wht_calculator.html\', {\\n"], ["        tax_year = request.GET.get(\'year\', \'2026-2027\')\\n        print(tax_year)\\n\\n", "        tax_year = request.GET.get(\'year\', \'2026-2027\')\\n\\n"], ["        ).order_by(\'sort_order\', \'section\')\\n        print(rates_qs)\\n\\n", "        ).order_by(\'sort_order\', \'section\')\\n\\n"], ["    except Exception as exc:\\n        print(\\"CLAUDE API ERROR:\\", repr(exc))\\n        return JsonResponse(\\n", "    except Exception as exc:\\n        import logging\\n        logging.getLogger(__name__).warning(\\"refund analyzer: Claude API error: %r\\", exc)\\n        return JsonResponse(\\n"]], "TaxBuddyApp/sitemaps.py": [["TOOLS_LASTMOD = date(2026, 11, 26)\\n\\n", "TOOLS_LASTMOD = date(2026, 11, 26)\\n\\n# Pages whose content changed after TOOLS_LASTMOD \\u2014 the real date of the change.\\n# When you change a page\'s content, add or update its line here.\\nPAGE_LASTMOD = {\\n    \'SalaryCalculator\': date(2026, 12, 5),       # take-home examples, legal basis (Batch 3)\\n    \'ai_tax_assistant\': date(2026, 12, 5),       # server-rendered landing content (Batch 4)\\n    \'income_tax_rates\': date(2026, 12, 5),       # own page: salary, business, company, 4C, 4AB (Batch 5)\\n    \'income_tax_guides\': date(2026, 12, 5),      # topic hub links (Batch 7)\\n    \'editorial_policy\': date(2026, 12, 5),       # new page (Batch 7)\\n}\\n\\n\\ndef page_lastmod(name):\\n    return PAGE_LASTMOD.get(name, TOOLS_LASTMOD)\\n\\n"], ["    protocol = \'https\'\\n\\n    def lastmod(self, item):\\n        return TOOLS_LASTMOD\\n\\n    def items(self):\\n        return [\'index\']\\n", "    protocol = \'https\'\\n\\n    def lastmod(self, item):\\n        return page_lastmod(item)\\n\\n    def items(self):\\n        return [\'index\']\\n"], ["    priority = 0.8\\n    protocol = \'https\'\\n\\n    def lastmod(self, item):\\n        return TOOLS_LASTMOD\\n\\n    def items(self):\\n        return [\\n            \'about_us\',\\n", "    priority = 0.8\\n    protocol = \'https\'\\n\\n    def lastmod(self, item):\\n        return page_lastmod(item)\\n\\n    def items(self):\\n        return [\\n            \'about_us\',\\n"], ["    protocol = \'https\'\\n\\n    def items(self):\\n        return [\\n", "    protocol = \'https\'\\n\\n    def lastmod(self, item):\\n        return PAGE_LASTMOD.get(item)\\n\\n    def items(self):\\n        return [\\n"], ["    priority = 0.9\\n    protocol = \'https\'\\n\\n    def lastmod(self, item):\\n        return TOOLS_LASTMOD\\n\\n    def items(self):\\n        return [\\n            \'SalaryCalculator\',\\n", "    priority = 0.9\\n    protocol = \'https\'\\n\\n    def lastmod(self, item):\\n        return page_lastmod(item)\\n\\n    def items(self):\\n        return [\\n            \'SalaryCalculator\',\\n"], ["    protocol = \'https\'\\n\\n    def items(self):\\n        from .topic_hubs import ORDER\\n", "    protocol = \'https\'\\n\\n    def lastmod(self, item):\\n        # newest article on the hub, or the day the hubs went live\\n        from django.db.models import Q\\n        from .topic_hubs import HUBS\\n        match = Q()\\n        for word in HUBS[item][\\"keywords\\"]:\\n            match |= Q(title__icontains=word)\\n        newest = (Blog.objects.filter(status=\'published\', is_deleted=False).filter(match)\\n                  .order_by(\'-updated_at\').values_list(\'updated_at\', flat=True).first())\\n        start = date(2026, 12, 5)\\n        return max(newest.date(), start) if newest else start\\n\\n    def items(self):\\n        from .topic_hubs import ORDER\\n"]]}')
out = {}
for rel, pairs in EDITS.items():
    path = Path(rel)
    if not path.exists():
        sys.exit(f"STOP: {path} not found. Run this next to manage.py.")
    raw = path.read_bytes()
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if rel.endswith("sitemaps.py") and "PAGE_LASTMOD" in text:
        sys.exit("STOP: Batch 8 already applied")
    for i, (old, new) in enumerate(pairs, 1):
        if text.count(old) != 1:
            sys.exit(f"STOP: {path} edit {i} does not match your file. Nothing was written. Send me this file.")
        text = text.replace(old, new)
    out[path] = (text, crlf)
for path, (text, crlf) in out.items():
    shutil.copy2(path, str(path) + ".bak")
    path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    print("updated", path)
robots = Path("TaxBuddyApp/templates/robots.txt")
if robots.exists():
    robots.unlink()
    print("deleted", robots, "(unused: robots.txt is served by views.robots_txt)")
print("Done.")
