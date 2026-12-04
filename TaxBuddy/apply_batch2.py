"""Batch 2 (P0 SEO) — applies the exact edits to YOUR copies of the files.
Run once from the folder that contains manage.py:
    python apply_batch2.py
Makes a .bak copy of every file before changing it. Stops without writing
anything if a file does not look as expected. Delete this script afterwards.
"""
import re
import shutil
import sys
from pathlib import Path

APP = Path("TaxBuddyApp")
FILES = {
    "views": APP / "views.py",
    "base": APP / "templates" / "base.html",
    "schema_calc": APP / "templates" / "partials" / "schema_calculator.html",
    "viewblogs": APP / "templates" / "partials" / "viewBlogs.html",
}
for f in FILES.values():
    if not f.exists():
        sys.exit(f"STOP: {f} not found. Run this next to manage.py.")


def read(p):
    raw = p.read_bytes()
    crlf = b"\r\n" in raw
    return raw.decode("utf-8").replace("\r\n", "\n"), crlf


def write(p, text, crlf):
    shutil.copy2(p, str(p) + ".bak")
    if crlf:
        text = text.replace("\n", "\r\n")
    p.write_bytes(text.encode("utf-8"))


report = []
out = {}

# ---- views.py ---------------------------------------------------------------
s, crlf_v = read(FILES["views"])

# T2: legacy /<slug>/ redirect only for real, published articles
old = re.search(r"def legacy_blog_redirect\(request, slug\):\n(?:[ \t].*\n|\n)*?[ \t]*return redirect\('BlogDetails', slug=slug, permanent=True\)", s)
if not old:
    sys.exit("STOP: legacy_blog_redirect not in the expected form (already changed?)")
s = s.replace(old.group(0), '''def legacy_blog_redirect(request, slug):
    """Redirect old blog URLs /<slug>/ to /articles/<slug>/ — only when that
    published article exists. Anything else is a clean 404 (no redirect-to-404)."""
    from django.shortcuts import redirect
    real = (Blog.objects
            .filter(slug__iexact=slug.strip(), status='published', is_deleted=False)
            .values_list('slug', flat=True).first())
    if not real:
        raise Http404("No article with this address")
    return redirect('BlogDetails', slug=real, permanent=True)''')
report.append("T2  legacy_blog_redirect: 404 for unknown/draft/deleted slugs")

# T3: never show exception text with HTTP 200
pat = re.compile(r"^([ \t]*)return HttpResponse\((?:str\(e\)|f?['\"][^'\"\n]*(?:Exception|Error)[^'\"\n]*['\"](?: \+ str\(e\))?|f\"Error: \{str\(e\)\}\")\)[ \t]*$", re.M)
s, n = pat.subn(lambda m: m.group(1) + "raise  # was: error text shown with HTTP 200; now a proper 404/500 page + server log", s)
report.append(f"T3  {n} error responses now raise (404/500 instead of 200 + exception text)")

# T5: test pages staff-only
for fn in ("layout", "test"):
    o = f"\n\ndef {fn}(request):"
    if s.count(o) != 1:
        sys.exit(f"STOP: def {fn}(request) not found exactly once")
    s = s.replace(o, f"\n\n@staff_required\ndef {fn}(request):")
report.append("T5  /layout/ and /test/ are staff-only")

# T5b: robots.txt rules
old_r = '''        "User-agent: *",
        "Allow: /",
        "Disallow: /Cpanel/",
        "Disallow: /admin/",
        "Disallow: /Login/",'''
if old_r not in s:
    sys.exit("STOP: robots_txt lines not in the expected form")
s = s.replace(old_r, '''        "User-agent: *",
        "Allow: /",
        # Control-panel paths. Access is enforced by login + staff checks;
        # robots.txt only keeps crawlers out of them.
        "Disallow: /admin/",
        "Disallow: /login/",
        "Disallow: /logout/",
        "Disallow: /dashboard/",
        "Disallow: /manage-",
        "Disallow: /add-",
        "Disallow: /edit-",
        "Disallow: /delete-",
        "Disallow: /questions/",
        "Disallow: /layout/",
        "Disallow: /test/",
        # AI API endpoints. The /ai-chat/ page stays crawlable; shared chats are
        # NOT blocked here, so Google can read their noindex tag.
        "Disallow: /api/ai/",
        "Disallow: /api/ai-chat/",''')
report.append("T5b robots.txt: correct lower-case admin paths + AI API")
out["views"] = (s, crlf_v)

# ---- base.html: remove LocalBusiness (personal phone/email/area) -------------
b, crlf_b = read(FILES["base"])
a = b.find("<!-- Schema.org: Person / Local Business -->")
z = b.find("<!-- Schema.org: Author (E-E-A-T")
if a < 0 or z < 0 or '"LocalBusiness"' not in b[a:z]:
    sys.exit("STOP: LocalBusiness block not found in base.html (already removed?)")
a = b.rfind("\n", 0, a) + 1
z = b.rfind("\n", 0, z) + 1
b = b[:a] + b[z:]
report.append("T4  base.html: LocalBusiness JSON-LD (phone, email, area) removed; WebSite, Person, Organization kept")
out["base"] = (b, crlf_b)

# ---- schema_calculator.html: one Organization @id ---------------------------
c, crlf_c = read(FILES["schema_calc"])
if c.count('/#org"') == 1:
    c = c.replace('/#org"', '/#organization"')
    report.append("T10 schema_calculator.html: @id #org -> #organization")
    out["schema_calc"] = (c, crlf_c)

# ---- viewBlogs.html (unused template, fixed for safety) ----------------------
v, crlf_vb = read(FILES["viewblogs"])
o = '<a href="/{{ blog.slug }}/" class="card blog-item"'
if v.count(o) == 1:
    v = v.replace(o, '<a href="{% url \'BlogDetails\' blog.slug %}" class="card blog-item"')
    report.append("T2b viewBlogs.html: links go straight to /articles/<slug>/")
    out["viewblogs"] = (v, crlf_vb)

for key, (text, crlf) in out.items():
    write(FILES[key], text, crlf)
print("\n".join(report))
print("\nBackups: *.bak next to each changed file.")
