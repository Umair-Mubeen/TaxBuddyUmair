"""Finishes Batch 1 + Batch 2 on YOUR copies of the files (safe to run twice).
Run once from the folder that contains manage.py:
    python apply_fixes.py
Makes .bak copies before changing a file. Delete this script afterwards.
"""
import re
import shutil
import sys
from pathlib import Path

APP = Path("TaxBuddyApp")
PROJ = Path("TaxBuddy")
done, skipped = [], []


def read(p):
    raw = p.read_bytes()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(p, text, crlf):
    if not Path(str(p) + ".bak").exists():
        shutil.copy2(p, str(p) + ".bak")
    p.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))


for f in (APP / "ai_guard.py", APP / "ai_chats.py", APP / "views.py", PROJ / "settings" / "base.py"):
    if not f.exists():
        sys.exit(f"STOP: {f} not found. Run this next to manage.py.")

# ---- 1. ai_guard.py: separate owner / ip salts --------------------------------
p = APP / "ai_guard.py"; s, crlf = read(p)
if "def _salt(" in s:
    skipped.append("ai_guard.py already has _salt()")
else:
    m = re.search(r"def _hash\(value\):\n(?:[ \t]+.*\n)+", s)
    if not m:
        sys.exit("STOP: def _hash(value) not found in ai_guard.py")
    s = s.replace(m.group(0), '''def _salt(kind=""):
    """Separate salts so rotating SECRET_KEY does not orphan saved chats (owner)
    and IP hashes are not reversible with a leaked key (ip). Empty setting =
    old behaviour (SECRET_KEY[:16])."""
    name = {"owner": "AI_OWNER_SALT", "ip": "AI_IP_SALT"}.get(kind)
    salt = getattr(settings, name, "") if name else ""
    return salt or settings.SECRET_KEY[:16]


def _hash(value, kind=""):
    return hashlib.sha256((_salt(kind) + str(value or "")).encode()).hexdigest()[:24]
''')
    s = s.replace("_hash(ip)}", "_hash(ip, 'ip')}").replace("ip_hash=_hash(client_ip(request)),", 'ip_hash=_hash(client_ip(request), "ip"),')
    write(p, s, crlf); done.append("ai_guard.py: owner/ip salts")

# ---- 2. ai_chats.py: owner hash uses the owner salt ---------------------------
p = APP / "ai_chats.py"; s, crlf = read(p)
if 'ai_guard._hash("uid:" + raw, "owner")' in s:
    skipped.append("ai_chats.py already uses owner salt")
elif s.count('ai_guard._hash("uid:" + raw)') == 1:
    write(p, s.replace('ai_guard._hash("uid:" + raw)', 'ai_guard._hash("uid:" + raw, "owner")'), crlf)
    done.append("ai_chats.py: owner salt")
else:
    sys.exit("STOP: owner hash line not found in ai_chats.py")

# ---- 3. base.py: secrets + salts from .env ------------------------------------
p = PROJ / "settings" / "base.py"; s, crlf = read(p)
changed = False
m = re.search(r"^SECRET_KEY\s*=\s*['\"][^'\"]*['\"][^\n]*\n", s, re.M)
if m:
    s = s.replace(m.group(0), 'SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")\n'); changed = True
for name in ("AI_OWNER_SALT", "AI_IP_SALT", "RECAPTCHA_SECRET_KEY"):
    if not re.search(rf"^{name}\s*=", s, re.M):
        anchor = re.search(r"^SECRET_KEY\s*=.*\n", s, re.M)
        if not anchor:
            sys.exit("STOP: SECRET_KEY line not found in base.py")
        s = s[:anchor.end()] + f'{name} = os.getenv("{name}", "")\n' + s[anchor.end():]
        changed = True
if "import os" not in s:
    s = "import os\n" + s; changed = True
if changed:
    write(p, s, crlf); done.append("base.py: SECRET_KEY + AI salts + reCAPTCHA from .env")
else:
    skipped.append("base.py already reads from .env")

# ---- 4. views.py: staff-only SRO/Glossary admin + robots.txt ------------------
p = APP / "views.py"; s, crlf = read(p)
n = 0
for fn in ("manage_sros", "add_edit_sro", "delete_sro", "manage_glossary", "add_edit_glossary", "delete_glossary"):
    pat = re.compile(rf"@login_required(?:\([^)]*\))?\n(def {fn}\()")
    s, k = pat.subn(r"@staff_required\n\1", s); n += k
if n:
    done.append(f"views.py: {n} SRO/Glossary views now staff-only")
else:
    skipped.append("views.py SRO/Glossary already staff-only")

m = re.search(r"^def robots_txt\(request\):\n.*?(?=^\S)", s, re.M | re.S)
if not m:
    sys.exit("STOP: robots_txt not found in views.py")
NEW_ROBOTS = '''def robots_txt(request):
    """robots.txt. Access to private pages is enforced by login/staff checks;
    these rules only keep crawlers out. /ai-chat/ and shared chats stay
    crawlable so Google can read their noindex. Calculator data APIs
    (/api/wht-rates/ etc.) stay open so Google can render those pages."""
    private = [
        "/admin/", "/login/", "/logout/", "/dashboard/",
        "/manage-", "/add-", "/edit-", "/delete-", "/questions/",
        "/layout/", "/test/",
        "/api/ai/", "/api/ai-chat/", "/api/atl-search/",
    ]
    ai_bots = [
        "OAI-SearchBot", "ChatGPT-User", "GPTBot",
        "Claude-SearchBot", "Claude-User", "ClaudeBot",
        "PerplexityBot", "Perplexity-User",
        "Google-Extended", "Applebot-Extended",
    ]
    rules = [f"Disallow: {path}" for path in private]
    lines = ["User-agent: *", "Allow: /", *rules, "",
             "# AI search & assistant crawlers - allowed to read and cite TaxBuddy",
             *[f"User-agent: {bot}" for bot in ai_bots], "Allow: /", *rules, "",
             "Sitemap: https://www.taxbuddyumair.com/sitemap.xml"]
    return HttpResponse("\\n".join(lines) + "\\n", content_type="text/plain")


'''
if "Disallow: {path}" in m.group(0):
    skipped.append("robots_txt already updated")
else:
    s = s.replace(m.group(0), NEW_ROBOTS); done.append("views.py: robots_txt (both groups, lower-case paths)")
write(p, s, crlf)

# ---- 5. admin templates: no crash if AIMessage admin is not registered --------
for t in ("ai_review_detail.html", "ai_report.html", "ai_review.html"):
    p = APP / "templates" / "admin" / t
    if not p.exists():
        continue
    s, crlf = read(p)
    new, k = re.subn(
        r"<a href=\"\{% url 'admin:TaxBuddyApp_aimessage_change' ([\w.]+) %\}\">(.*?)</a>",
        lambda m: ("{% url 'admin:TaxBuddyApp_aimessage_change' " + m.group(1) + " as msg_url %}"
                   "{% if msg_url %}<a href=\"{{ msg_url }}\">" + m.group(2) + "</a>{% else %}" + m.group(2) + "{% endif %}"),
        s)
    if k:
        write(p, new, crlf); done.append(f"templates/admin/{t}: safe admin link ({k})")

# ---- 6. old settings.py with secrets ------------------------------------------
old = PROJ / "settings.py"
if old.exists():
    old.unlink(); done.append("deleted TaxBuddy/settings.py (old secrets)")

print("Done:"); [print("  -", d) for d in done]
if skipped:
    print("Already OK:"); [print("  -", d) for d in skipped]
