"""Batch 11 — homepage speed (TTFB): drops queries the homepage never shows,
and stops loading full article text for the 2 guide cards.
Edits TaxBuddyApp/views.py (index) and TaxBuddyApp/templatetags/home_tags.py.
Run once from the folder that contains manage.py:
    python apply_batch11.py
Keeps CRLF, makes .bak backups, stops without writing if a file does not match.
Delete this script and the .bak files afterwards.
"""
import json
import shutil
import sys
from pathlib import Path

EDITS = json.loads('{"TaxBuddyApp/views.py": [["    try:\\n        questions = Question.objects.filter(\\n            is_active=True\\n        ).prefetch_related(\\"options\\")\\n\\n        questions_list = list(questions)\\n        preview_questions = random.sample(questions_list, min(len(questions_list), 3))\\n\\n        # 3 random income tax blogs\\n        income_tax_blogs = list(Blog.objects.filter(\\n            status=\'published\',\\n            is_deleted=False,\\n            type=\'income_tax\'\\n        ).order_by(\'?\')[:3])\\n\\n        # 3 random sales tax blogs\\n        sales_tax_blogs = list(Blog.objects.filter(\\n            status=\'published\',\\n            is_deleted=False,\\n            type=\'sales_tax\'\\n        ).order_by(\'?\')[:3])\\n\\n        # Combined \\u2014 6 blogs for homepage (3 income + 3 sales)\\n        latest_blogs = income_tax_blogs + sales_tax_blogs\\n        random.shuffle(latest_blogs)\\n\\n        all_blogs = Blog.objects.filter(\\n", "    try:\\n        # Batch 11 (speed): the homepage template (index.html + partials/home/*) never used\\n        # the random MCQs, the 6 random blogs or the 6 WHT cards. Loading them cost a full\\n        # MCQ + options load, two ORDER BY RAND() scans of the blog table (with full article\\n        # text) and 6 more queries on every visit. Sections get their data from home_tags.\\n        preview_questions = []\\n        latest_blogs = []\\n\\n        all_blogs = Blog.objects.filter(\\n"], ["        # WHT Rates for homepage cards \\u2014 top 6 sections\\n        wht_sections = [\'236C\', \'236K\', \'151\', \'153\', \'150\', \'236Y\']\\n        PREFERRED_WHT_YEAR = \'2026-2027\'\\n        wht_rates = {}\\n        for section in wht_sections:\\n            base = WithholdingTaxRate.objects.filter(\\n                section__iexact=\'Section \' + section,\\n                is_active=True,\\n                tax_year=PREFERRED_WHT_YEAR,  # strict \\u2014 only this year\\n            )\\n            wht_rates[section] = base.order_by(\'order\').first()  # None if not added yet\\n\\n", "        wht_rates = {}  # unused by the homepage template (rates come from home_tags.rate_tables)\\n\\n"]], "TaxBuddyApp/templatetags/home_tags.py": [["        return list(Blog.objects.filter(status=\\"published\\", is_deleted=False)\\n                    .order_by(\\"-created_at\\")[:int(limit)])", "        return list(Blog.objects.filter(status=\\"published\\", is_deleted=False)\\n                    .defer(\\"content\\")  # cards show title/summary only, not the article text\\n                    .order_by(\\"-created_at\\")[:int(limit)])"]]}')
out = {}
for rel, pairs in EDITS.items():
    path = Path(rel)
    if not path.exists():
        sys.exit(f"STOP: {path} not found. Run this next to manage.py.")
    raw = path.read_bytes()
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if rel.endswith("views.py") and "Batch 11 (speed)" in text:
        sys.exit("STOP: Batch 11 already applied")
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
