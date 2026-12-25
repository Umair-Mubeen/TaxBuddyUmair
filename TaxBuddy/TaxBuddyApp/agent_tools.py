"""
Tools for the TaxBuddy AI agent.

Every number the agent gives comes from one of these functions, which read the
site's own database (slabs, WHT rates, ATL, SROs, blogs) or the statute books
in law_texts/. The agent is told never to compute tax from memory.

TOOLS     - the JSON schemas sent to Claude
run_tool  - runs one tool call and returns a JSON-safe dict
"""
import re

from django.db.models import Q

from . import ai_facts, ai_notice, ai_receipts, ai_regimes, company_tax, law_search, st_engine, tax_engine, tax_profile
from .models import ATLRecord, Blog, Instrument, WHTRate

DEFAULT_YEAR = "2026-2027"

CALCULATOR_LINKS = {
    "salary": "/SalaryCalculator/",
    "wht": "/Withholding-Tax-Card/",
    "153": "/section-153-withholding-tax-calculator/",
    "cgt": "/capital-gains-tax-calculator/",
    "fmv": "/karachi-fmv-calculator/",
    "vehicle": "/motor-vehicle-tax-calculator/",
    "freelancer": "/freelancer-tax-calculator/",
    "advance": "/advance-tax-calculator/",
    "atl": "/atl-check/",
}


# ───────────────────────── withholding (WHTRate) ─────────────────────────
def _wht_row(r):
    return {"uid": r.uid, "section": r.section, "name": r.name, "detail": r.sub,
            "rate_kind": r.rate_kind, "filer": float(r.filer), "non_filer": float(r.non_filer),
            "nature": r.nature, "tax_type": r.tax_type,
            "slab_min": r.slab_min, "slab_max": r.slab_max,
            "base_tax": float(r.base_tax) if r.base_tax is not None else None}


def find_wht_rates(query, tax_year=DEFAULT_YEAR):
    words = [w for w in query.replace(",", " ").split() if len(w) > 1][:6]
    qs = WHTRate.objects.filter(tax_year=tax_year, is_active=True)
    cond = Q()
    for w in words:
        cond |= Q(section__icontains=w) | Q(name__icontains=w) | Q(sub__icontains=w)
    rows = list(qs.filter(cond)[:60]) if words else []

    def score(r):   # rows matching more words first
        hay = f"{r.section} {r.name} {r.sub}".lower()
        return -sum(w.lower() in hay for w in words)
    rows.sort(key=score)
    return {"source": f"TaxBuddy WHT rate card database, tax year {tax_year}",
            "rates_are_percent_unless_rate_kind_is_fixed": True,
            "matches": [_wht_row(r) for r in rows[:24]],      # Batch 54: room for s.231B(2A) after 231B
            "calculator_link": CALCULATOR_LINKS["wht"]}


def calculate_wht(uid, amount, status="filer", tax_year=DEFAULT_YEAR):
    status = "non_filer" if str(status).lower().replace("-", "_").replace(" ", "_") in (
        "non_filer", "nonfiler", "non_atl", "not_on_atl") else "filer"
    try:
        r = WHTRate.objects.get(uid=uid, tax_year=tax_year, is_active=True)
    except WHTRate.DoesNotExist:
        return {"error": f"No WHT rate with uid '{uid}'. Call find_wht_rates first."}
    amount = float(amount)
    rate = float(r.non_filer if status == "non_filer" else r.filer)
    if r.rate_kind == "fixed":
        tax = rate
        how = f"Fixed amount Rs {rate:,.0f}"
    elif r.rate_kind == "slab":
        # find the right slab row of the same section
        rows = WHTRate.objects.filter(tax_year=tax_year, is_active=True, section=r.section,
                                      rate_kind="slab").order_by("slab_min")
        row = r
        for s in rows:
            lo = s.slab_min or 0
            hi = s.slab_max if s.slab_max is not None else float("inf")
            if lo <= amount <= hi:
                row = s
                break
        rate = float(row.non_filer if status == "non_filer" else row.filer)
        filer_rate = float(row.filer) or 0
        mult = rate / filer_rate if (status == "non_filer" and filer_rate) else 1
        base = float(row.base_tax or 0) * mult
        start = float(row.slab_min or 0)
        if start % 10 == 1:
            start -= 1
        tax = base + max(amount - start, 0) * rate / 100
        how = f"Rs {base:,.0f} + {rate}% of amount above Rs {start:,.0f} ({row.name})"
        r = row
    else:
        tax = amount * rate / 100
        how = f"{rate}% of Rs {amount:,.0f}"
    out = {"source": f"TaxBuddy WHT rate card database, tax year {tax_year}",
           "section": r.section, "transaction": r.name, "detail": r.sub, "status": status,
           "amount": round(amount), "working": how, "tax": round(tax),
           "nature": r.nature, "tax_type": r.tax_type,
           "calculator_link": CALCULATOR_LINKS["wht"]}
    from .wht_law_audit import CARD_SURCHARGE            # Batch 54: card surcharge shown beside the law figure
    if r.uid in CARD_SURCHARGE and tax:
        pct, law = CARD_SURCHARGE[r.uid]
        sur = round(tax * pct / 100)
        out.update({"surcharge_per_fbr_card": sur, "total_per_fbr_card": round(tax) + sur,
                    "surcharge_note": f"FBR WHT rate card 2026-27 adds {pct}% surcharge (Rs {sur:,}); law text: {law}"})
    return out


# ───────────────────────── ATL ─────────────────────────
def check_atl(ntn_or_cnic):
    q = "".join(ch for ch in str(ntn_or_cnic) if ch.isdigit())
    if len(q) not in (7, 8, 9, 13):
        return {"error": "Give a 7-digit NTN or a 13-digit CNIC (digits only)."}
    rec = ATLRecord.objects.filter(ntn=q).first() or ATLRecord.objects.filter(ntn=q.lstrip("0")).first()
    if not rec and len(q) < 13:
        for pad in (7, 8, 9):
            rec = ATLRecord.objects.filter(ntn=q.zfill(pad)).first()
            if rec:
                break
    last = ATLRecord.objects.order_by("-updated_at").values_list("updated_at", flat=True).first()
    base = {"source": "TaxBuddy copy of FBR Active Taxpayers List",
            "list_last_updated": last.date().isoformat() if last else None,
            "check_page": CALCULATOR_LINKS["atl"]}
    if not rec:
        return {**base, "found": False,
                "message": "Not found in our copy of the ATL. The person may be a non-filer, or the list "
                           "may not be updated yet. Confirm on FBR's official ATL service (SMS ATL "
                           "<space> 13-digit CNIC to 9966)."}
    return {**base, "found": True, "ntn": rec.ntn, "name": rec.display_name, "tax_year": rec.tax_year}


# ───────────────────────── SRO tracker ─────────────────────────
def find_sro(query="", statute=None, limit=5):
    qs = Instrument.objects.filter(is_active=True)
    if statute in ("income_tax", "sales_tax", "fed", "customs"):
        qs = qs.filter(statute=statute)
    if query:
        cond = Q()
        for w in [w for w in query.split() if len(w) > 2][:6] or [query]:
            cond |= (Q(number__icontains=w) | Q(subject__icontains=w) |
                     Q(related_sections__icontains=w) | Q(summary__icontains=w))
        qs = qs.filter(cond)
    items = []
    for i in qs.order_by("-issue_date")[:limit]:
        items.append({"number": i.number, "type": i.get_instrument_type_display(),
                      "statute": i.get_statute_display(), "issue_date": i.issue_date.isoformat(),
                      "subject": i.subject, "summary": i.summary[:700],
                      "related_sections": i.related_sections,
                      # Batch 33: the dates and the change it made, and where the official text is
                      "effective_date": i.effective_date.isoformat() if i.effective_date else None,
                      **({"old_rule": i.old_rule[:500]} if i.old_rule else {}),
                      **({"new_rule": i.new_rule[:500]} if i.new_rule else {}),
                      "official_text": (i.pdf.url if i.pdf else "") or i.fbr_link or None,
                      "url": f"/sros/{i.slug}/"})
    return {"source": "TaxBuddy SRO tracker database", "results": items,
            "note": "Summaries written by TaxBuddy, not the SRO text: cite the SRO number and date, say the effective "
                    "date, and point to official_text for the exact words."}


# ───────────────────────── blogs ─────────────────────────
_RU_STOP = set("""par pe ka ki ke ko se mein me main hai hain kya kitna kitni kitne aur ya bhi to
jo woh yeh ye hota hoti hote karein karna karte kar liye lye kaise kab kahan agar phir sirf
mera meri mere apna apni apne hum aap tax""".split())


def _blog_words(text):
    import re
    return re.findall(r"[a-z0-9]+", str(text or "").lower())


def find_blog(query, limit=4):
    """Related TaxBuddy articles. A post must match at least two of the query's
    key words as whole words (or the only one, for one-word queries), so a vehicle
    question never links an unrelated 'card payments' article."""
    qs = Blog.objects.filter(status="published", is_deleted=False)
    generic = {"tax", "taxes", "pakistan", "fbr", "the", "and", "for", "how", "what", "rate", "rates",
               "2025", "2026", "2027", "income", "section", "under", "with", "from", "ordinance", "law",
               "advance", "withholding", "transfer", "sale", "purchase", "filer", "non", "payment", "collection",
               "minimum", "return", "guide", "explained", "complete"} | _RU_STOP
    words = []
    for w in _blog_words(query):
        if len(w) > 2 and w not in generic and w not in words:
            words.append(w)
    words = words[:8]
    if not words:
        return {"source": "TaxBuddy blog database", "results": []}
    cond = Q()
    for w in words:
        cond |= Q(title__icontains=w) | Q(tag__icontains=w)
    need = 1 if len(words) == 1 else 2
    scored = []
    for b in qs.filter(cond)[:80]:
        toks = set(_blog_words(f"{b.title} {b.tag}"))
        hits = sum(1 for w in words if w in toks or (len(w) >= 5 and any(t.startswith(w) for t in toks)))
        if hits >= need:
            scored.append((hits / len(words), b))
    scored.sort(key=lambda x: -x[0])
    return {"source": "TaxBuddy blog database",
            "results": [{"title": b.title, "url": f"/articles/{b.slug}/", "match": round(sc, 2),
                         "summary": (b.meta_description or "")[:250]} for sc, b in scored[:limit]]}


# ───────────────────────── verified answers (Umair-checked) ─────────────────────────
_VA_CACHE = {"key": None, "rows": []}


def _va_tokens(text):
    return {t for t in law_search._tokens(text) if t not in _RU_STOP}


def _va_rows():
    """Verified answers, re-read only when the table changes."""
    from django.db.models import Count, Max
    from .models import VerifiedAnswer
    qs = VerifiedAnswer.objects.filter(status="verified")
    key = tuple(qs.aggregate(n=Count("id"), t=Max("updated_at")).values())
    if key != _VA_CACHE["key"]:
        rows = []
        for v in qs:
            toks = _va_tokens(v.question)
            rows.append((v, toks))
        _VA_CACHE.update(key=key, rows=rows)
    return _VA_CACHE["rows"]


def find_verified_answer(query, limit=2):
    try:
        rows = _va_rows()
    except Exception:            # table not migrated yet
        return {"results": [], "message": "No verified answers available."}
    q = _va_tokens(query)
    if not q or not rows:
        return {"results": []}
    scored = []
    for v, toks in rows:
        if not toks:
            continue
        overlap = len(q & toks)
        score = overlap / max(len(q), len(toks))   # 0..1, share of words in common
        if overlap >= 2 and score >= 0.3:
            scored.append((score, overlap, v))
    scored.sort(key=lambda x: -x[0])
    out = [{"question": v.question, "answer": v.answer, "section": v.section_ref,
            "match_score": round(s, 2)} for s, o, v in scored[:limit]]
    return {"source": "TaxBuddy verified answers (checked by Umair Mubeen)",
            "note": "Use an answer only if its question really matches the user's question. "
                    "Rates or amounts still come from the calculators / rate card.",
            "results": out}


# ───────────────────────── law books ─────────────────────────
def search_law(query, book=None):
    res = law_search.search_law(query, book=book, k=3)
    return {"results": res} if res else {"results": [], "message": "Nothing found. Try other words."}


# Batch 67: income tax return-date extensions (s.214A circulars) held in the SRO tracker are attached to the
# provisions a due-date answer reads (live audit: "86 days late" counted from 30 Sep although Circular No. 04 of
# 2026-27 extended tax year 2026 to 31 Oct 2026)
_FILING_DATE_SECTIONS = {("ito", "114"), ("ito", "118"), ("ito", "182"), ("ito", "182A"), ("ito", "214A")}


def filing_extensions(limit=4):
    try:
        qs = (Instrument.objects.filter(is_active=True, statute="income_tax", subject__icontains="extension")
              .filter(Q(subject__icontains="return") | Q(summary__icontains="return")).order_by("-issue_date"))
        return [{"number": i.number, "issue_date": i.issue_date.isoformat(),
                 "effective_date": i.effective_date.isoformat() if i.effective_date else None,
                 "subject": i.subject, "new_rule": (i.new_rule or "")[:300],
                 "official_text": (i.pdf.url if i.pdf else "") or i.fbr_link or None, "url": f"/sros/{i.slug}/"}
                for i in qs[:limit]]
    except Exception:
        return []


def _with_extensions(book, number, res):
    if (book, str(number).upper()) not in _FILING_DATE_SECTIONS or not isinstance(res, dict):
        return res
    ext = filing_extensions()
    if not ext:
        return res
    return dict(res, filing_date_extensions=ext,
                filing_date_note="Board extensions under s.214A on record (SRO tracker). The latest one for the tax "
                                 "year is the due date: count lateness, s.182 and s.182A from it, cite its number.")


def get_law_section(book, number, focus=None, clause=None, page=None, tax_year=None):
    """A section / rule, or one sub-unit of it: number '81B(6)' or clause='6' reads sub-rule (6) only."""
    m = re.match(r"^\s*(?:s\.|section|rule)?\s*(\d+[A-Z]{0,4})\s*\((\w+)\)", str(number), re.I)
    if m and not clause:
        number, clause = m.group(1), m.group(2)
    if clause:
        res = law_search.get_clause(book, number, clause)
        if res:
            rel = RELATED.get((book, str(res.get("section") or number).upper()))
            return dict(res, related=rel) if rel else res
    res = law_search.get_section(book, number, focus=focus, page=page, tax_year=tax_year)
    if res:
        rel = RELATED.get((book, str(res.get("section") or number).upper()))
        if rel:
            res = dict(res, related=rel, related_note="Read these too before answering: the rate, the final / "
                                                      "adjustable rule and the non-ATL rule live there.")
        return _with_extensions(book, res.get("section") or number, res)
    hist = law_search.history(book, number)
    if any(re.search(r"\b(?:omitted|deleted)\b", h, re.I) for h in hist):
        return {"section": str(number), "omitted": True, "history": hist,
                "book": (law_search.BOOKS.get(book) or ("", ""))[1],
                "unit": (law_search.BOOKS.get(book) or ("", "", "", "Section"))[3],
                "note": "This provision is NOT in force: it was omitted (see history). Say so, with the Finance Act "
                        "that omitted it, and do not give its old rates."}
    return {"error": f"Section/rule {number} not found in {book}. It may be omitted or the number is wrong.",
            "history": hist}


DEFINITIONS = {"ito": "2", "sta": "2", "it_rules": "2", "st_rules": "2"}


def get_definition(book, term):
    """The clause of the definitions section that defines a term ("Tier-1 retailer", "resident person",
    "salary"), read from the full text of section 2 / rule 2."""
    num = DEFINITIONS.get(book)
    if not num:
        return {"error": "No definitions section for that book."}
    _n, text = law_search._full_text(book, num)
    if not text:
        return {"error": "Definitions section not found."}
    flat = re.sub(r"[\[\]]", "", text)
    t = re.escape(str(term).strip().strip("“”\"'")).replace(r"\ ", r"[\s-]+")
    m = re.search(r"[“\"']\s*" + t + r"\s*[”\"']\s*(?:means|includes|shall)", flat, re.I)
    if not m:
        return {"error": f"'{term}' is not defined in section {num} of {book}. Try search_law."}
    labels = [(x.start(), x.group(1)) for x in law_search._LABEL.finditer(flat[:m.start()])]
    if not labels:
        return {"error": "Definition found but its clause number could not be read.", "excerpt": flat[m.start():m.start() + 600]}
    res = law_search.get_clause(book, num, labels[-1][1])
    return res or {"error": "Could not read the clause.", "excerpt": flat[m.start():m.start() + 600]}


def _tenth_rule(book, rule):
    """Batch 41: one numbered rule of the Tenth Schedule (its rules are "1. ...", "2. ...", not clauses)."""
    whole = law_search.get_schedule(book, "Tenth") or {}
    text = whole.get("text", "")
    n = re.escape(str(rule).strip().rstrip("."))
    m = re.search(r"(?m)^\[?%s\.\s.*?(?=^\[?\d{1,2}\.\s|\Z)" % n, text, re.S)
    if not m:
        return None
    return {k: v for k, v in whole.items() if k != "text"} | {"rule": str(rule), "text": m.group(0).strip()[:6000]}


def get_law_schedule(book, schedule, part=None, division=None, clause=None, focus=None, page=None, tax_year=None):
    tenth = str(schedule).strip().lower().startswith(("tenth", "10"))
    res = _tenth_rule(book, clause) if tenth and clause and str(clause).strip().rstrip(".").isdigit() and not tax_year else None
    res = res or law_search.get_schedule(book, schedule, part, division, clause, focus, page, tax_year=tax_year)
    if res and str(schedule).strip().lower().startswith(("tenth", "10")) and clause:
        # Batch 22: one rule of the Tenth Schedule read alone: attach rule 10's exception list with it
        whole = law_search.get_schedule(book, "Tenth", focus="shall not apply on tax collectible") or {}
        m = re.search(r"10\.\s*The provisions of this Schedule shall not apply.*", whole.get("text", ""), re.S)
        if m:
            res = dict(res, rule_10_exceptions=m.group(0)[:2500],
                       rule_10_note="Rule 10: the Schedule (including the rule 1 increase) does NOT apply to the "
                                    "sections listed here.")
    return res or {"error": "That schedule entry was not found. Check the schedule / part / clause, or use search_law."}


# ───────────────────────── schemas ─────────────────────────
BOOK_ENUM = list(law_search.BOOKS)
TOOLS = [tax_profile.SCHEMA, ai_facts.SCHEMA] + tax_engine.SCHEMAS + company_tax.SCHEMAS + [ai_notice.SCHEMA, ai_receipts.SCHEMA, st_engine.SCHEMA] + st_engine.SCHEMAS_37 + [ai_regimes.SCHEMA] + [
    {"name": "find_wht_rates",
     "description": "Search the withholding / advance tax rate card in the database (e.g. '236C property sale', 'bank profit 151', 'vehicle 1300', 'rent 155', 'contracts 153'). Returns rows with uid, filer and non-filer rates.",
     "input_schema": {"type": "object", "properties": {
         "query": {"type": "string"}, "tax_year": {"type": "string"}}, "required": ["query"]}},
    {"name": "calculate_wht",
     "description": "Calculate withholding / advance tax for one rate-card row (uid from find_wht_rates) on an amount.",
     "input_schema": {"type": "object", "properties": {
         "uid": {"type": "string"}, "amount": {"type": "number"},
         "status": {"type": "string", "enum": ["filer", "non_filer"]},
         "tax_year": {"type": "string"}}, "required": ["uid", "amount"]}},
    {"name": "check_atl",
     "description": "Check if an NTN or CNIC is on the Active Taxpayers List (site's copy of FBR ATL).",
     "input_schema": {"type": "object", "properties": {
         "ntn_or_cnic": {"type": "string"}}, "required": ["ntn_or_cnic"]}},
    {"name": "find_sro",
     "description": "Search the site's SRO / circular / notification tracker. Empty query returns the latest.",
     "input_schema": {"type": "object", "properties": {
         "query": {"type": "string"},
         "statute": {"type": "string", "enum": ["income_tax", "sales_tax", "fed", "customs"]}}}},
    {"name": "find_blog",
     "description": "Find published TaxBuddy articles on a topic, to link the user to a detailed guide.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "find_verified_answer",
     "description": "Search answers checked by TaxBuddy's tax expert. Call this FIRST for every tax question. If a result clearly matches the user's question, base your answer on it and keep its section reference.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "search_law",
     "description": "Search the statute books for passages. Books: ito = Income Tax Ordinance 2001, it_rules = Income Tax Rules 2002, sta = Sales Tax Act 1990, st_rules = Sales Tax Rules 2006. Use English legal words.",
     "input_schema": {"type": "object", "properties": {
         "query": {"type": "string"}, "book": {"type": "string", "enum": BOOK_ENUM}}, "required": ["query"]}},
    {"name": "get_law_section",
     "description": "Get the current text of one section or rule, e.g. book=ito number=147A, book=it_rules number=81B, book=sta number=8. For a long section (e.g. ito 182 penalties table, ito 2 definitions, sta 33) pass focus with a few words to get the right part.",
     "input_schema": {"type": "object", "properties": {
         "book": {"type": "string", "enum": BOOK_ENUM}, "number": {"type": "string",
                                                                   "description": "e.g. 151, 81B, or 81B(6) for one sub-rule"},
         "focus": {"type": "string", "description": "Optional words to find inside a long section"},
         "clause": {"type": "string", "description": "One sub-section / clause / sub-rule, e.g. '6', '1A', '43A'"},
         "page": {"type": "integer", "description": "Page of a long section (see pages / other_pages in the result)"},
         "tax_year": {"type": "string", "description": "Only for a PAST tax year, e.g. '2019-2020': adds "
                      "older_versions (replaced text quoted in the footnotes) with the Act that replaced it"}},
         "required": ["book", "number"]}},
    {"name": "get_definition",
     "description": "Definition of a term from the definitions section (ito s.2, sta s.2, Rules r.2), e.g. book=sta "
                    "term='Tier-1 retailer', book=ito term='resident person'. Use it whenever an answer turns on a "
                    "defined term: definitions are deep in a long section and are cut from get_law_section.",
     "input_schema": {"type": "object", "properties": {
         "book": {"type": "string", "enum": BOOK_ENUM}, "term": {"type": "string"}}, "required": ["book", "term"]}},
    {"name": "get_law_schedule",
     "description": "Get text from a Schedule: a Part/Division (e.g. ito First Schedule Part I Division VIII = CGT property rates; Part IV Division VII = vehicles) or one clause (e.g. ito Second Schedule Part I clause 139 = medical allowance exemption).",
     "input_schema": {"type": "object", "properties": {
         "book": {"type": "string", "enum": BOOK_ENUM},
         "schedule": {"type": "string", "description": "First, Second, ... Tenth"},
         "part": {"type": "string", "description": "I, II, III, IV"},
         "division": {"type": "string", "description": "e.g. VIII, IIB"},
         "clause": {"type": "string", "description": "e.g. 139, 9A; for the Tenth Schedule the rule number, e.g. 10"},
         "focus": {"type": "string"},
         "page": {"type": "integer", "description": "Page of a long schedule (see pages / other_pages in the result)"},
         "tax_year": {"type": "string", "description": "Only for a PAST tax year, e.g. '2019-2020': adds "
                      "older_versions (replaced text quoted in the footnotes) with the Act that replaced it"}},
         "required": ["book", "schedule"]}},
]

# Connected provisions to read with a section (checked against law_texts/).
RELATED = {
    # Batch 66: facts the prompt alone did not hold (live R01 cited "Rules 4 to 7"; T02 answered income tax only)
    ("it_rules", "3"): ["Rules 3 to 5 are the salary valuation rules: r.3 perquisites generally, r.4 accommodation, "
                        "r.5 conveyance (Rules 6 to 9 do not appear in the current edition — never cite them)"],
    ("it_rules", "4"): ["Rules 3 to 5 are the salary valuation rules (Rules 6 to 9 do not appear in the current "
                        "edition — never cite a range such as 'Rules 4 to 7')"],
    ("it_rules", "5"): ["Rules 3 to 5 are the salary valuation rules (Rules 6 to 9 do not appear in the current "
                        "edition)"],
    # Batch 67: definitions and band limits lost in summaries (20-question shared chat audit)
    ("sta", "26"): ["s.2(9) (due date: the 15th day of the month after the tax period, or another date the Board "
                    "notifies)", "Sales Tax Rules r.18(9) (where the due date is the 15th: pay by the 15th, file "
                    "electronically by the 18th; the r.18 table gives other dates for listed categories)",
                    "STR-1 is the registration application (r.5), not the return"],
    ("st_rules", "18"): ["STA s.2(9) (due date: the 15th of the month after the tax period unless the Board notifies "
                         "another date)"],
    ("ito", "231AB"): ["Rate 0.8% of the cash withdrawn by a person not on the ATL, worked on the sum total of the "
                       "day's withdrawals once that total exceeds Rs 50,000 — Rs 50,000 is a threshold, never describe "
                       "it as an exempt slab or tax only the excess"],
    ("ito", "181"): ["Sales tax registration is separate: STA s.14, Sales Tax Rules r.5 (application, Form STR-1) "
                     "and r.6 (compulsory registration by the Commissioner) — when the question does not say "
                     "which tax, name both"],
    ("st_rules", "6"): ["Income tax registration is separate: ITO s.181(2) with Income Tax Rules r.81A "
                        "(registration by the Commissioner) — when the question does not say which tax, name both"],
    ("ito", "154A"): ["First Schedule Part III Division IVA (rates: 0.25% PSEB, 1% other)",
                      "s.169 (final tax)", "Tenth Schedule rule 10(ca) (no non-ATL increase for s.154A)",
                      "s.154B (social media platform revenue: YouTube, AdSense, TikTok — 5%, not s.154A)"],
    ("ito", "150"): ["First Schedule Part III Division I (rates)",
                     "s.5 (tax on dividends) and s.8(1) (the s.5 tax is a separate, final tax)"],
    ("ito", "153"): ["First Schedule Part III Division III (rates)", "s.153(3) (minimum tax; adjustable exceptions)",
                     "s.169 (final tax)",
                     "s.100BA + Tenth Schedule rule 1 (non-ATL)"],
    ("ito", "155"): ["First Schedule Part III Division V (rates)", "s.15 / s.15A (income from property)"],
    ("ito", "113"): ["First Schedule Part I Division IX (rates)", "s.169 (final tax income excluded)"],
    ("ito", "4C"): ["First Schedule Part I Division IIB (rates)"],
    ("ito", "4AB"): ["First Schedule Part I Division I"],
    ("ito", "37"): ["First Schedule Part I Division VIII (property CGT rates)", "s.236C (advance tax on sale)",
                    "s.75A (cash purchase)"],
    ("ito", "236C"): ["s.37 (capital gains)", "Tenth Schedule (non-ATL table)"],
    ("ito", "236K"): ["First Schedule Part IV Division XVIII (rate)", "Tenth Schedule (non-ATL table)",
                      "Tenth Schedule second proviso: non-ATL rates by fair market value — 10.5% up to Rs 50 million, "
                      "14.5% above Rs 50 million up to Rs 100 million, 18.5% above Rs 100 million (Batch 67)"],
    ("ito", "169"): ["s.168 (credit for tax deducted)", "s.170 (refunds)"],
    ("sta", "8B"): ["s.7 (input tax)", "s.8 (inadmissible input)", "s.73 (banking channel)"],
    ("sta", "7"): ["s.8", "s.8B", "s.73"],
    # Batch 44 (regression 13 Dec: R26, L05, R34)
    ("ito", "154"): ["First Schedule Part III Division IV (rate 1.25%)", "s.154(4) (minimum tax)",
                     "Tenth Schedule rule 10(c) (no non-ATL increase for s.154)"],                    # Batch 47
    ("ito", "161"): ["s.162 (the Commissioner may also recover from the person from whom tax was not deducted / "
                     "collected; that does not absolve the withholding agent)"],
    ("ito", "149"): ["First Schedule Part I Division I clause (2) (salary rates, 75% test)", "s.12 (salary)",
                     "s.161 (employer personally liable for tax not deducted)", "s.162 (recovery from the employee)"],
    ("ito", "92"): ["s.88 (the member's exempt share is counted to fix the rate on the member's other income: (A/B) x C)"],
    ("ito", "114"): ["s.114(1A) covers business income above Rs 300,000 but not above Rs 400,000 — always give both "
                     "limits", "s.114B (Board's income tax general order for persons liable to file but not on the ATL: "
                     "disabling mobile phones / SIMs, discontinuing electricity or gas connections, restricting "
                     "foreign travel; restoration once the return is filed)",
                     "s.114(5) (a s.114(4) notice may cover the last five completed tax years; ten where no return "
                     "was filed for any of the last five)", "s.118 (due dates)"],
}

_FUNCS = {"find_wht_rates": find_wht_rates,
          "calculate_wht": calculate_wht, "check_atl": check_atl, "find_sro": find_sro,
          "find_blog": find_blog, "find_verified_answer": find_verified_answer, "search_law": search_law, "get_law_section": get_law_section,
          "get_law_schedule": get_law_schedule, "notice_guide": ai_notice.notice_guide,
          "calculate_tax_profile": ai_facts.calculate_tax_profile, "update_case_facts": ai_facts.update_case_facts,
          "classify_loan_or_gift": ai_receipts.classify_receipt,
          "calculate_input_tax_adjustment": st_engine.input_tax_adjustment,
          "get_definition": get_definition, "tax_regime": ai_regimes.regime,
          **company_tax.FUNCTIONS,                  # Batch 32: company tax, s.205, s.182 entry 1
          **st_engine.FUNCTIONS_37}                 # Batch 37: STA s.3, s.33, s.34


_SALES_TAX_TOOLS = ("calculate_input_tax_adjustment",) + tuple(st_engine.FUNCTIONS_37)


def _versioned(name, args, res):
    """Every calculator answer says which law text and which tax year its rates come from."""
    if isinstance(res, dict) and not res.get("error") and (name.startswith("calculate") or name == "tax_regime"):
        book = "sta" if name in _SALES_TAX_TOOLS else "ito"
        ty = (args or {}).get("tax_year") or ((res.get("result") or {}).get("tax_year") if isinstance(
            res.get("result"), dict) else None) or tax_engine.CURRENT_TAX_YEAR
        res.setdefault("source_version", {"law": law_search.BOOKS[book][1], "edition": law_search.BOOKS[book][2],
                                          "tax_year": ty if book == "ito" else None})
    return res


def run_tool(name, args):
    return _versioned(name, args, _run_tool(name, args))


def _run_tool(name, args):
    if name in tax_engine.FUNCTIONS:
        try:
            return tax_engine.run(name, args)
        except Exception as e:   # e.g. database not reachable
            return {"error": f"Tool failed: {e.__class__.__name__}"}
    fn = _FUNCS.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}
    try:
        return fn(**(args or {}))
    except TypeError as e:
        return {"error": f"Bad arguments: {e}"}
    except tax_engine.EngineError as e:
        return {"error": str(e)}
    except Exception as e:   # never crash the chat on a tool error
        return {"error": f"Tool failed: {e.__class__.__name__}"}