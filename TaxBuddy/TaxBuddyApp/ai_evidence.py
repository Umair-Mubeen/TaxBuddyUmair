"""
TaxBuddyApp/ai_evidence.py — claim-level evidence ledger and strict verification for TaxBuddy Umair AI.

build(...) reads the finished answer and the tool calls of that answer and returns a ledger:

  claims      every material legal claim found in the answer (rate, amount / threshold, period, date,
              due date, penalty, exemption, final / minimum / adjustable classification, section /
              subsection / clause reference, SRO number), each with the evidence for it and a result
  sources     the evidence documents (stored once, referenced by claims): type primary / secondary /
              engine, document id + version, provision, URL when there is one, excerpts with the
              provisos / exceptions found next to them
  tools       the tool calls, with sanitized inputs and a short sanitized output
  dimensions  independent results: legal, calculation, tax_year, eligibility, assumptions, citation

Policy (strict):
  * Only the law text itself (Ordinance, Act, Rules, Schedules — get_law_section, get_law_schedule,
    search_law, get_definition, and the statutory words quoted by tax_regime) is PRIMARY.
  * SRO summaries, articles, verified answers, the rate card, the regime table's own wording, the
    prompt's settled points and anything else written by people or AI are SECONDARY.
  * Calculator results are ENGINE evidence: they settle the arithmetic, not the law.
  * A claim is "supported" only by applicable primary text: right tax year, and a proviso / exception
    next to the provision must be reflected in the answer.
  * Missing, secondary-only, conflicting or contradicting evidence is recorded, never ignored.
  * Not finding a claim is not proof: an answer with no checkable claim is "not established".
Missing facts (dates, versions, URLs) are stored as null — never guessed.
"""
import hashlib
import json
import re

from . import law_search
from . import tax_engine

# a sentence about a provision the Tenth Schedule does not apply to (rule 10): no doubled-rate support
_NO_TENTH = re.compile(r"\b(?:s\.?|sec(?:tion)?\.?)\s*(?:154A?|149|151B|231AB|235|236)(?![0-9A-Z])", re.I)

LEDGER_VERSION = 1
MAX_CLAIMS = 30
MAX_LEDGER_BYTES = 24_000

PRIMARY_TOOLS = ("get_law_section", "get_law_schedule", "search_law", "get_definition")
SECONDARY_TOOLS = {
    "find_sro": "SRO summary (TaxBuddy SRO tracker, human-written)",
    "find_blog": "TaxBuddy article",
    "find_verified_answer": "TaxBuddy verified answer (human-written)",
    "find_wht_rates": "TaxBuddy WHT rate card",
    "calculate_wht": "TaxBuddy WHT rate card",
    "notice_guide": "TaxBuddy notice guide",
}
NON_EVIDENCE_TOOLS = ("check_atl", "update_case_facts")

# the edition each bundled text is consolidated to, and the first tax year it can speak for
# (tax year 2026-27 = year ending 30 June 2027 is the first year under the Finance Act 2026 text)
DOC_META = {
    "ito": {"id": "ito_2001", "consolidated_upto": "2026-06-30", "applies_from_tax_year": 2027},
    "sta": {"id": "sta_1990", "consolidated_upto": "2026-06-30", "applies_from_tax_year": 2027},
    "it_rules": {"id": "it_rules_2002", "consolidated_upto": "2026-09-15", "applies_from_tax_year": 2027},
    "st_rules": {"id": "st_rules_2006", "consolidated_upto": "2026-07-31", "applies_from_tax_year": 2027},
}
_BOOK_BY_TITLE = {v[1].lower(): k for k, v in law_search.BOOKS.items()}

_SRO = re.compile(r"\bS\.?\s?R\.?\s?O\.?\s*(?:No\.?\s*)?(\d{1,4})\s*\(\s*I\s*\)\s*/\s*(\d{4})", re.I)
_EXEMPT = re.compile(r"\b(exempt(?:ed|ion)?|not taxable|tax[- ]free|zero[- ]rated|no tax is (?:payable|deducted))\b", re.I)
_REGIME = re.compile(r"\b(final tax|final discharge|minimum tax|adjustable|separate block|not adjustable)\b", re.I)
_PENALTY = re.compile(r"\b(penalt(?:y|ies)|fine|default surcharge|prosecution|imprisonment)\b", re.I)
_DUE = re.compile(r"\b(due date|deadline|last date|due by|due on|must be filed by|file by|by the \d)", re.I)
_CONDITION_WORDS = re.compile(r"\b(provided|proviso|except|exception|unless|subject to|condition|only if|"
                              r"does not apply|not apply|exclud\w*|other than|if the|where the|bashart|siwaye|"
                              # Batch 38: Roman Urdu conditions ("10 din ke andar file ho to", "agar", "shart")
                              r"agar|shart\w*|sharait|jab tak|ke andar|warna|magar|istisna|lagu nahi|apply nahi)\b", re.I)
_PROVISO = re.compile(r"(Provided\s+(?:further\s+|also\s+|that\s+)?(?:that\s+)?|[Ee]xcept\s+|"
                      r"[Ss]ubject to\s+|shall not apply|[Nn]otwithstanding\s+)")
_SUBSEC = re.compile(r"\n\s*\[?\(\d{1,3}[A-Z]{0,3}\)\s")
_STOP = set("the a an of to in on for and or is are be by with as at from this that it its your you any "
            "which will shall may can has have was were not tax section rule under per cent percent "
            "amount gross payable case cases other than person income rate payment paid pays pay "
            "deduct deducted deduction such where also said".split())


# ── helpers ──────────────────────────────────────────────────────────────────
def _v():
    from . import ai_verify
    return ai_verify


_SHA = {}


def _doc_sha(book):
    if book not in _SHA:
        try:
            p = law_search._path(book) if hasattr(law_search, "_path") else None
            if p is None:
                import os
                p = os.path.join(os.path.dirname(law_search.__file__), "law_texts", law_search.BOOKS[book][0])
            with open(p, "rb") as f:
                _SHA[book] = hashlib.sha256(f.read()).hexdigest()[:16]
        except Exception:
            _SHA[book] = None
    return _SHA[book]


def _book_key(value, fallback="ito"):
    v = str(value or "").strip().lower()
    if v in law_search.BOOKS:
        return v
    return _BOOK_BY_TITLE.get(v, fallback)


def _document(book):
    meta = DOC_META.get(book, {})
    title, edition = (law_search.BOOKS.get(book) or (None, None, None))[1:3]
    return {"id": meta.get("id"), "title": title, "version": edition,
            "consolidated_upto": meta.get("consolidated_upto"), "sha256": _doc_sha(book),
            "applies_from_tax_year": meta.get("applies_from_tax_year")}


def _mask(text, limit=160):
    try:
        from .ai_chats import mask_pii
        text = mask_pii(str(text))
    except Exception:
        text = str(text)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", text)
    text = re.sub(r"(?<!\d)(?:\+?92|0)?3\d{2}[\s-]?\d{7}(?!\d)", "[phone]", text)
    text = re.sub(r"\b\d{5}-?\d{7}-?\d\b", "[cnic]", text)
    return text[:limit]


_SENSITIVE_KEY = re.compile(r"cnic|ntn|name|phone|mobile|email|address|registration|strn|account|iban|card|"
                            r"passport|password|token|secret|file|attachment|content", re.I)


def sanitize_input(name, args):
    if name == "check_atl":
        return {"ntn_or_cnic": "[redacted]"}

    def clean(v, depth=0):
        if isinstance(v, bool) or v is None:
            return v
        if isinstance(v, (int, float)):
            return v
        if isinstance(v, dict):
            return {k: ("[redacted]" if _SENSITIVE_KEY.search(str(k)) else clean(x, depth + 1))
                    for k, x in list(v.items())[:20]} if depth < 3 else "{…}"
        if isinstance(v, (list, tuple)):
            return [clean(x, depth + 1) for x in list(v)[:10]]
        return _mask(v)
    return clean(args or {})


_RESULT_KEYS = ("tax_year", "status", "liability_status", "payable_status", "regime", "rate", "rate_percent",
                "tax", "total_tax_liability", "normal_tax", "surcharge", "super_tax", "final_tax",
                "separate_block_tax", "minimum_tax_extra", "taxable_income", "income", "remaining_payable",
                "potential_refund", "withholding_complete", "amount", "tax_amount", "income_type",
                "admissible_input_tax", "carry_forward", "refund", "decision", "filer", "non_filer", "uid", "section")


def sanitize_output(name, res):
    if not isinstance(res, dict):
        return {"type": type(res).__name__}
    if res.get("error"):
        return {"error": _mask(res["error"])}
    if name == "check_atl":
        return {"found": bool(res.get("found"))}
    if name in ("get_law_section", "get_definition"):
        return {k: res.get(k) for k in ("section", "clause", "title", "truncated", "omitted") if res.get(k) is not None}
    if name == "get_law_schedule":
        return {"schedule": res.get("schedule"), "truncated": res.get("truncated")}
    if name == "search_law":
        return {"results": [{"book": r.get("book_key"), "section": r.get("section")} for r in res.get("results") or []]}
    if name == "find_sro":
        return {"results": [{"number": r.get("number"), "url": r.get("url")} for r in (res.get("results") or [])[:5]]}
    if name in ("find_wht_rates",):
        return {"matches": [{k: m.get(k) for k in ("uid", "section", "filer", "non_filer", "tax_type")}
                            for m in (res.get("matches") or [])[:8]]}
    if name == "tax_regime":
        return {"regime": res.get("regime"), "provision": res.get("provision"),
                "quote_found": (res.get("evidence") or {}).get("found")}
    out = {}
    src = res.get("result") if isinstance(res.get("result"), dict) else res
    for k in _RESULT_KEYS:
        v = src.get(k)
        if isinstance(v, (int, float, bool)) or v is None:
            if v is not None:
                out[k] = v
        elif isinstance(v, str):
            out[k] = _mask(v, 120)
    for k in ("missing", "assumptions"):
        if res.get(k):
            out[k] = [_mask(x, 140) for x in list(res[k])[:5]]
    return out


def _stem(w):
    for suf, rep in (("ies", "y"), ("es", ""), ("s", "")):
        if len(w) > 4 and w.endswith(suf) and not w.endswith("ss"):
            return w[: -len(suf)] + rep
    return w


def _words(text):
    return {_stem(w) for w in re.findall(r"[a-z]{4,}", str(text).lower()) if w not in _STOP and _stem(w) not in _STOP}


# ── evidence sources ─────────────────────────────────────────────────────────
class _Src:
    __slots__ = ("sid", "type", "tool", "tool_id", "book", "provision", "text", "url", "label", "figs", "amts",
                 "excerpts", "regime")

    def __init__(self, sid, type_, tool, tool_id, text, book=None, provision=None, url=None, label=None,
                 regime=None):
        self.sid, self.type, self.tool, self.tool_id = sid, type_, tool, tool_id
        self.book, self.provision, self.text, self.url, self.label = book, provision, str(text or ""), url, label
        self.regime = regime
        self.figs = _v()._corpus_figures(self.text)
        self.amts = set(_v()._amounts(self.text, minimum=1)) | _v().word_amounts(self.text)
        self.excerpts = []


def _sources(calls, settled_text):
    srcs, tools = [], []
    n = [0]

    def add(*a, **k):
        n[0] += 1
        s = _Src(f"S{n[0]}", *a, **k)
        srcs.append(s)
        return s

    for i, (name, args, res) in enumerate(calls):
        tid = f"T{i + 1}"
        tools.append({"id": tid, "tool": name, "input": sanitize_input(name, args),
                      "output": sanitize_output(name, res), "ok": isinstance(res, dict) and not res.get("error")})
        if not isinstance(res, dict) or res.get("error") or name in NON_EVIDENCE_TOOLS:
            continue
        args = args or {}
        if name in ("get_law_section", "get_law_schedule") and args.get("tax_year"):
            # Batch 21 part 2: replaced text quoted in footnotes supports a statement about a PAST year only
            # as secondary evidence — never as the current statute
            for o in res.get("older_versions") or []:
                add("secondary", name, tid, f"{o.get('change', '')} {o.get('old_text', '')}",
                    provision=str(res.get("section") or res.get("schedule") or ""),
                    label=f"Old text replaced by {o.get('by') or 'a later amendment'} (historical, not current law)")
        if name in ("get_law_section", "get_definition"):
            book = _book_key(args.get("book") or res.get("book"))
            prov = str(res.get("section") or args.get("number") or "")
            if res.get("clause"):
                prov += str(res["clause"]) if str(res["clause"]).startswith("(") else f"({res['clause']})"
            add("primary", name, tid, res.get("text", ""), book=book, provision=prov,
                label=res.get("title"))
        elif name == "get_law_schedule":
            book = _book_key(args.get("book") or res.get("book"))
            add("primary", name, tid, res.get("text", ""), book=book, provision=res.get("schedule"))
        elif name == "search_law":
            for r in res.get("results") or []:
                add("primary", name, tid, r.get("text", ""), book=_book_key(r.get("book_key") or r.get("book")),
                    provision=str(r.get("section") or r.get("near") or ""))
        elif name == "tax_regime":
            ev = res.get("evidence") or {}
            prov = re.sub(r"^s\.", "", str(ev.get("source") or args.get("provision") or ""))
            if ev.get("found") and ev.get("quote"):
                add("primary", name, tid, ev["quote"], book="ito", provision=prov, regime=res.get("regime"))
            add("secondary", name, tid, " ".join(str(res.get(k, "")) for k in ("regime", "rule", "carry_forward",
                                                                                "refund")),
                provision=prov, label="TaxBuddy regime table", regime=res.get("regime"))
        elif name in SECONDARY_TOOLS:
            if name == "find_sro":
                for r in res.get("results") or []:
                    add("secondary", name, tid, f"{r.get('number')} {r.get('subject', '')} {r.get('summary', '')}",
                        provision=r.get("number"), url=r.get("url"), label=SECONDARY_TOOLS[name])
            else:
                add("secondary", name, tid, json.dumps(res, default=str, ensure_ascii=False)[:20000],
                    label=SECONDARY_TOOLS[name], url=res.get("calculator_link"))
        else:                                           # calculators and other engines
            add("engine", name, tid, json.dumps(res, default=str, ensure_ascii=False)[:20000],
                label="TaxBuddy calculator", regime=None)
            for e in res.get("law_evidence") or []:
                if e.get("found") and e.get("quote"):
                    add("primary", name, tid, e["quote"], book="ito", provision=re.sub(r"^s\.", "", str(e.get("source"))))
    if settled_text:
        add("secondary", "system_rules", None, settled_text, label="TaxBuddy settled points")
    return srcs, tools


# ── locating a figure in a text, with context and nearby provisos ────────────
def _figure_spans(text, fig):
    v = _v()
    kind = fig[0]
    if kind == "pct":
        for m in v._PCT.finditer(text):
            if abs(float(m.group(1)) - fig[1]) < 1e-9:
                yield m.start(), m.end()
        for m in re.finditer(r"\b([a-z][a-z\- ]{2,40}?)\s+(?:per\s?cent|percent)", text, re.I):
            words = m.group(1).split()
            for k in range(len(words)):
                if v._small(" ".join(words[k:])) == fig[1] and words[k].lower() in v._W:
                    yield m.start(1) + len(" ".join(words[:k])) + (1 if k else 0), m.end()
                    break
    elif kind == "period":
        for m in re.finditer(r"\b([\w\- ]{1,30}?)\s+(%ss?)\b" % fig[2], text, re.I):
            tail = m.group(1).split()
            for k in range(len(tail)):
                piece = " ".join(tail[k:])
                val = int(piece) if piece.isdigit() else v._small(piece)
                if val == fig[1]:
                    yield m.start(1) + len(" ".join(tail[:k])) + (1 if k else 0), m.end()
                    break
    elif kind == "date":
        for m in v._DATE.finditer(text):
            if int(m.group(1)) == fig[1] and m.group(2).lower() == fig[2]:
                yield m.start(), m.end()
    elif kind == "amount":
        for m in v._AMT.finditer(text):
            try:
                if round(v.tax_engine.parse_amount(m.group(1) + (" " + m.group(2) if m.group(2) else ""))) == fig[1]:
                    yield m.start(), m.end()
            except Exception:
                continue
        for m in v._WORDNUM.finditer(text):
            if v._small(m.group(1)) * v._SCALE[m.group(2).lower()] == fig[1]:
                yield m.start(), m.end()
    elif kind == "phrase":
        for m in re.finditer(fig[1], text, re.I):
            yield m.start(), m.end()


def _context(text, a, b, before=380, after=520):
    """The clause around [a, b): back to the start of the sentence / sub-section (at most `before` chars),
    forward to its end (at most `after` chars). Enough to audit the claim, never the whole section."""
    lo = max(0, a - before)
    cut = max(text.rfind("\n(", lo, a), text.rfind(". ", lo, a), text.rfind(";\n", lo, a))
    lo = cut + 1 if cut >= lo else lo
    hi = min(len(text), b + after)
    nxt = [x for x in (text.find(".\n", b, hi), text.find(". ", b, hi), text.find(";\n", b, hi)) if x > 0]
    hi = min(nxt) + 1 if nxt else hi
    return " ".join(text[lo:hi].split())


def _provisos(text, a):
    """Provisos / exceptions in the same sub-section as position a (up to 3, 280 chars each)."""
    starts = [m.start() for m in _SUBSEC.finditer(text)]
    lo = max([s for s in starts if s <= a] or [0])
    hi = min([s for s in starts if s > a] or [len(text)])
    hi = min(hi, a + 4000)
    out = []
    for m in _PROVISO.finditer(text, lo, hi):
        if lo <= m.start() < hi:
            snip = " ".join(text[m.start(): m.start() + 280].split())
            if snip and snip not in out:
                out.append(snip)
        if len(out) >= 3:
            break
    return out


def _relevance(src, fig, words):
    """How well the best place where fig occurs in src matches the claim's words: (score, start, end).
    A figure that is in a long text only in an unrelated passage (another rate in the same schedule)
    is not evidence for the claim."""
    best = (-1, None, None)
    for a, b in _figure_spans(src.text, fig):
        ctx = _context(src.text, a, b)
        score = len(words & _words(ctx))
        if score > best[0]:
            best = (score, a, b)
    return best


_HEADS = re.compile(r"\b(salary|salaried|rent|property income|business income|capital gains?|pension|dividend)\b", re.I)


def _relevant_exc(exc, answer):
    """Batch 57: a proviso about one head of income (s.4AB's "income chargeable under the head Salary") is not
    missing from an answer about another head (business profit: L04, R55)."""
    out = []
    for e in exc or []:
        heads = {h.lower().rstrip("s") for h in _HEADS.findall(str(e))}
        if heads and not any(re.search(r"\b" + re.escape(h[:5]), answer or "", re.I) for h in heads):
            continue
        out.append(e)
    return out


def _excerpt(src, fig, at=None):
    spans = [at] if at and at[0] is not None else _figure_spans(src.text, fig)
    for a, b in spans:
        ctx = _context(src.text, a, b)
        exc = _provisos(src.text, a) if src.type == "primary" else []
        for e in src.excerpts:
            if e["text"] == ctx:
                return e["eid"], exc
        eid = f"{src.sid}.E{len(src.excerpts) + 1}"
        src.excerpts.append({"eid": eid, "text": ctx[:900], "exceptions": exc})
        return eid, exc
    if src.type == "primary" and src.text:              # figure known (e.g. Tenth Schedule rule) but not located
        ctx = " ".join(src.text[:500].split())
        eid = f"{src.sid}.E{len(src.excerpts) + 1}"
        src.excerpts.append({"eid": eid, "text": ctx, "exceptions": []})
        return eid, []
    return None, []


# ── claims ───────────────────────────────────────────────────────────────────
def _sentences(answer):
    for raw in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z*])", answer or ""):
        line = raw.strip(" -*#>|")
        if line:
            yield line


def _cites(text):
    from . import cite_check
    return [(b, n) for b, n, _u, _l in cite_check.extract(text)]


def _schedule_rule(answer, num, sub):
    """True when "rule N(sub)" sits in a sentence that names a Schedule (Tenth Schedule rule 10(ga), Second
    Schedule clause ...) and not the Income Tax / Sales Tax Rules."""
    pat = re.compile(r"\b(?:rules?|r\.)\s*" + re.escape(num) + r"\s*\(" + re.escape(sub) + r"\)", re.I)
    sents = re.split(r"(?<=[.!?])\s+|\n+", answer or "")
    for i, sent in enumerate(sents):
        if not pat.search(sent):
            continue
        near = (sents[i - 1] + " " if i else "") + sent          # "Tenth Schedule rule 1 ... Rule 10(ga) ..."
        if re.search(r"\bSchedule\b", near) and not re.search(
                r"income\s*tax\s*rules|sales\s*tax\s*rules|\b(?:IT|ST)\s*Rules|rules,?\s*(?:2002|2006)", near, re.I):
            return True
    return False


def _subrefs(text):
    """[(book, section, first sub-unit)] for 's.153(1)(b)', 'section 37(1A)', 'Rule 81B(6)'."""
    from . import cite_check
    return cite_check.extract_subs(text)


def _claim(claims, cid_state, text, category, atom=None, refs=None, tax_year=None):
    if len(claims) >= MAX_CLAIMS:
        return None
    cid_state[0] += 1
    c = {"id": f"C{cid_state[0]}", "text": _mask(text, 300), "category": category, "atom": atom,
         "refs": [f"{'s.' if b in ('ito', 'sta') else 'r.'}{n}" + ("" if b in ("ito", "it_rules") else f" ({b})")
                  for b, n in (refs or [])],
         "tax_year": tax_year, "evidence": [], "result": None, "reason": None}
    claims.append(c)
    return c


def _ev(src, relationship, eid=None, note=None):
    return {"source": src.sid if src else None, "type": src.type if src else None,
            "tool": src.tool_id if src else None, "excerpt": eid, "relationship": relationship, "note": note}


def build(calls, bad, answer, user_text="", facts=None, earlier="", settled_text=None):
    """The evidence ledger for one answer (see the module docstring)."""
    v = _v()
    answer = answer or ""
    settled = v._settled_text() if settled_text is None else settled_text
    ok_calls = [(n, a, r) for n, a, r in calls if isinstance(r, dict) and not r.get("error")]
    srcs, tools = _sources(calls, settled)
    primary = [s for s in srcs if s.type == "primary"]
    secondary = [s for s in srcs if s.type in ("secondary", "engine")]
    corpus_lower = " ".join(s.text.lower() for s in primary)
    tenth = "hundred percent" in corpus_lower or "tenth schedule" in corpus_lower or "hundred per cent" in corpus_lower

    want = v._req_years(user_text)
    ty_asked = min(want) if want else None
    applies_from = min((DOC_META.get(s.book or "ito", {}).get("applies_from_tax_year") or 2027) for s in primary) \
        if primary else 2027
    user_amounts = set(v._amounts(user_text, minimum=1)) | {round(x) for x in (facts or {}).values()
                                                           if isinstance(x, (int, float)) and not isinstance(x, bool)}
    user_dates = {(f[1], f[2]) for f in v._figures(user_text or "") if f[0] == "date"}   # Batch 44
    engine_amounts = set()
    for s in srcs:
        if s.type == "engine":
            engine_amounts |= s.amts
    engine_amounts |= {round(x / 12) for x in list(engine_amounts) if x >= 12_000}   # Batch 45: "Rs 47,500 a month"
    # sums / differences of the user's figures, calculator results and figures in the law text are
    # arithmetic (checked by the calculation dimension), not separate legal claims
    # Batch 59: the calculator's and the user's figures always enter; law-text figures fill up to 200 (R56: the
    # TY2025 and TY2027 salary tax, Rs 230,000 - Rs 156,000 = Rs 74,000, fell past the cut)
    mine = sorted(a for a in (user_amounts | engine_amounts) if a >= 100)
    base = mine + sorted(a for a in {x for s in primary for x in s.amts} if a >= 100 and a not in mine)[:max(0, 200 - len(mine))]
    derived = {x + y for i, x in enumerate(base) for y in base[i:]} | {abs(x - y) for i, x in enumerate(base)
                                                                     for y in base[i:]}
    # Batch 60: "0.25% (Rs 7,500)" of the user's Rs 3,000,000 — a stated percentage of a calculator or user
    # figure is arithmetic too (R55)
    _pcts = {float(p) for p in v._PCT.findall(answer or "")} if hasattr(v, "_PCT") else set()
    derived |= {round(a * p / 100) for a in mine for p in _pcts if 0 < p <= 100}
    conditions_mentioned = bool(_CONDITION_WORDS.search(answer))
    exists = {}

    def section_exists(book, num):
        k = (book, num)
        if k not in exists:
            try:
                exists[k] = num in set(law_search.sections_in(book))
            except Exception:
                exists[k] = None
        return exists[k]

    # Batch 18: a reference left on the Income Tax Ordinance by default is read as the Sales Tax Act
    # when the ITO has no such section / sub-unit, the STA has it, and the answer is about the STA
    # (it names the Act or read STA text). Existence never makes a claim "supported" by itself.
    sta_context = bool(re.search(r"sales\s*tax\s*act|\bSTA\b", answer or "", re.I)) or \
        any((s.book or "") == "sta" for s in primary)

    st_rules_context = bool(re.search(r"sales\s*tax\s*rules|\bST\s*Rules|rules,?\s*2006|\bSTR-\d", answer or "", re.I)) \
        and not re.search(r"income\s*tax\s*rules|\bIT\s*Rules|rules,?\s*2002", answer or "", re.I)

    ito_read = any((s.book or "ito") == "ito" and s.tool in ("get_law_section", "get_law_schedule", "get_definition")
                   for s in primary)

    def rebook(book, num, sub=None):
        if book == "it_rules" and st_rules_context:
            # Batch 62: "Rule 18(1) requires e-filing" in a Sales Tax Rules answer is ST Rule 18 (live T01 / T05)
            try:
                if section_exists("st_rules", num) and (section_exists("it_rules", num) is False or (
                        sub and law_search.get_clause("st_rules", num, sub)
                        and not law_search.get_clause("it_rules", num, sub))):
                    return "st_rules"
            except Exception:
                pass
            return book
        if book != "ito" or not sta_context:
            return book
        if section_exists("sta", num) and (not ito_read or (prim_for("sta", num) and not prim_for("ito", num))):
            return "sta"             # Batch 35: s.7 / s.8 in a sales tax answer are the STA's
        if section_exists("ito", num) is False and section_exists("sta", num):
            return "sta"
        if sub and section_exists("sta", num):
            try:
                if not law_search.get_clause("ito", num, sub) and law_search.get_clause("sta", num, sub):
                    return "sta"
            except Exception:
                pass
        return book

    def prim_for(book, num):
        return [s for s in primary if (s.book or "ito") == book and law_search._norm(s.provision or "") == num]

    claims, cid = [], [0]
    from . import ai_context
    _now = ai_context.now_pkt()
    _today = (_now.day, _now.strftime("%B").lower())
    tax_year_label = (f"{ty_asked - 1}-{str(ty_asked)[2:]}" if ty_asked else
                      f"{applies_from - 1}-{str(applies_from)[2:]} (current law text)")

    def judge(c, fig, refs, sentence):
        """Evidence for one figure claim; sets c['result'] / c['reason']."""
        sup, unrelated = [], []
        words = _words(sentence)
        ref_read = [s for b, n in refs for s in prim_for(b, n)]
        # Batch 20: a doubled (non-ATL) rate is never supported for a section outside the Tenth Schedule (rule 10)
        no_tenth = any(b == "ito" and not tax_engine.tenth_schedule_applies(n)[0] for b, n in refs) or \
            bool(_NO_TENTH.search(sentence or ""))
        for s in primary:
            hit = fig in s.figs if fig[0] != "amount" else fig[1] in s.amts
            doubled = (fig[0] == "pct" and tenth and not no_tenth and any(g[0] == "pct" and abs(fig[1] - 2 * g[1]) < 1e-9
                                                                          for g in s.figs))
            if not (hit or doubled):
                continue
            look = fig if hit else ("pct", fig[1] / 2)
            score, a, b = _relevance(s, look, words)
            short = len(s.text) <= 1500 or s in ref_read
            if a is not None and score < 2 and not short:
                unrelated.append(s)                    # e.g. another rate elsewhere in the same schedule
                continue
            eid, exc = _excerpt(s, look, (a, b))
            sup.append((s, eid, exc, "non-ATL rate: twice the rate in the text (Tenth Schedule)"
                        if doubled and not hit else None))
        if sup:
            # prefer the provision the sentence names
            named = [x for x in sup if x[0] in ref_read] or sup
            s, eid, exc, note = named[0]
            c["evidence"].append(_ev(s, "supports", eid, note))
            if ty_asked and ty_asked < applies_from:
                c["result"], c["reason"] = "not_applicable_year", (
                    f"evidence is the {law_search.BOOKS[s.book or 'ito'][1]} as {law_search.BOOKS[s.book or 'ito'][2]}, "
                    f"which applies from tax year "
                    f"{applies_from - 1}-{str(applies_from)[2:]}; it is not evidence for tax year "
                    f"{ty_asked - 1}-{str(ty_asked)[2:]}")
                eng = [x for x in secondary if x.type == "engine" and (fig in x.figs or fig[1] in x.amts)]
                if eng:
                    c["evidence"].append(_ev(eng[0], "supports", _excerpt(eng[0], fig)[0],
                                             f"calculator rate table for tax year {ty_asked - 1}-{str(ty_asked)[2:]}"))
                    c["result"], c["reason"] = "supported_secondary", (
                        f"rate for tax year {ty_asked - 1}-{str(ty_asked)[2:]} comes from the calculator's year table; "
                        f"the bundled law text is the current edition only")
            elif _relevant_exc(exc, answer) and not conditions_mentioned:
                c["result"], c["reason"] = "exceptions_not_addressed", (
                    f"{_prov_label(s)} has a proviso / exception next to this figure that the answer does not mention")
            else:
                c["result"], c["reason"] = "supported", f"found in {_prov_label(s)}"
            return
        sec = [s for s in secondary if (fig in s.figs if fig[0] != "amount" else fig[1] in s.amts)]
        # Batch 51: WHT rates follow the FBR rate card 2026-27 (owner's decision, Batch 50). A card rate that the
        # rate-card row itself marks as differing from the law text is not a conflict: it is supported by the
        # official card when the answer also says what the law text reads, otherwise it stays secondary.
        card = _card_row(sec, fig)
        if card:
            s, law = card
            c["evidence"].append(_ev(s, "supports", _excerpt(s, fig)[0], "FBR WHT rate card 2026-27"))
            law_pcts = {float(x) for x in re.findall(r"(\d+(?:\.\d+)?)%", law)}
            told = any(("pct", p) in _v()._corpus_figures(answer) for p in law_pcts)
            if told:
                c["result"], c["reason"] = "supported", f"FBR WHT rate card 2026-27 (site policy); law text: {law}"
            else:
                c["result"], c["reason"] = "supported_secondary", (
                    f"FBR WHT rate card 2026-27; the answer does not say the law text reads differently ({law})")
            return
        # a conflict needs ONE named provision, read, whose own text gives a different rate in a passage
        # about the same thing; a sentence naming several provisions is not enough to call a conflict
        conflict = []
        named = list(dict.fromkeys(ref_read))
        if fig[0] == "pct" and len(named) == 1 and fig not in named[0].figs:
            others = [g for g in named[0].figs if g[0] == "pct"]
            need = 1 if len(named[0].text) <= 1500 else 2
            if any(_relevance(named[0], g, words)[0] >= need for g in others):
                conflict = named
        if sec and conflict:
            s = conflict[0]
            c["evidence"].append(_ev(sec[0], "supports", _excerpt(sec[0], fig)[0], sec[0].label))
            c["evidence"].append(_ev(s, "contradicts", _excerpt(s, next(g for g in s.figs if g[0] == "pct"))[0],
                                     f"{_prov_label(s)} gives a different rate; the law text prevails"))
            c["result"], c["reason"] = "conflict", f"{sec[0].label} conflicts with {_prov_label(s)} (law text prevails)"
        elif sec:
            s = sec[0]
            c["evidence"].append(_ev(s, "supports", _excerpt(s, fig)[0], s.label))
            c["result"], c["reason"] = "supported_secondary", f"only in a secondary source: {s.label}"
        else:
            for s in ref_read[:1]:
                c["evidence"].append(_ev(s, "insufficient", None, f"{_prov_label(s)} was read; figure not in it"))
            for s in unrelated[:1]:
                c["evidence"].append(_ev(s, "insufficient", None,
                                         f"{c['atom']} appears in {_prov_label(s)} only in an unrelated passage"))
            c["result"], c["reason"] = "unsupported", ("the figure appears in the law text only in an unrelated "
                                                       "passage" if unrelated else "no source returned this figure")

    for sentence in _sentences(answer):
        low = sentence.lower()
        if low.startswith(("reference", "source", "read more", "related", "_⚠️")):
            continue
        example = bool(v._EXAMPLE.search(sentence))
        calc_line = bool(re.search(r"[=×]|\bequals\b", sentence))
        refs = _cites(sentence)
        figs = v._figures(sentence)
        penalty = bool(_PENALTY.search(sentence))
        for f in sorted(figs, key=str):
            if f[0] != "pct" and (example or calc_line):
                continue
            if f[0] == "date" and (f[1], f[2]) == _today:
                continue                                  # Batch 35: today's date comes from the system clock
            if f[0] == "date" and (f[1], f[2]) in user_dates and not _DUE.search(sentence):
                continue                                  # Batch 44: the user's own date ("bought on 15 June 2024")
            if f[0] == "pct" and _is_ratio(sentence, f[1], answer):
                continue                                  # Batch 29b: "effective rate 8.43%" = 236,000 / 2,800,000
            cat = ("penalty" if penalty else "rate") if f[0] == "pct" else \
                  ("due_date" if f[0] == "date" and _DUE.search(sentence) else
                   "due_date" if f[0] == "period" and _DUE.search(sentence) else f[0])
            c = _claim(claims, cid, sentence, cat, atom=_atom(f), refs=refs, tax_year=tax_year_label)
            if c is not None:
                judge(c, f, refs, sentence)
        if not (example or calc_line):
            for a in v._amounts(sentence):
                if a < 1000 or v._near(a, user_amounts) or v._near(a, engine_amounts):
                    continue                              # the user's own figure / a calculator result
                if a in derived and not any(a in s.amts for s in primary):
                    continue                              # arithmetic on known figures
                c = _claim(claims, cid, sentence, "penalty" if penalty else "amount", atom=f"Rs {a:,}",
                           refs=refs, tax_year=tax_year_label)
                if c is not None:
                    judge(c, ("amount", a), refs, sentence)
        mex = _first_exempt(sentence)
        if mex and not example:
            c = _claim(claims, cid, sentence, "exemption", atom=mex.group(1), refs=refs,
                       tax_year=tax_year_label)
            if c is not None:
                _judge_words(c, sentence, refs, ("phrase", r"\bexempt\w*"), primary, secondary, prim_for,
                             conditions_mentioned)
        mreg = _first_regime(sentence)
        if mreg and sta_context and re.search(r"\binput\b|\boutput\b|\bsales tax\b", sentence, re.I) \
                and mreg.group(1).lower() in ("adjustable", "not adjustable"):
            mreg = None          # Batch 44: "input tax ... not adjustable" (STA s.8 / s.8B) is not an ITO tax regime
        if mreg and not example:
            c = _claim(claims, cid, sentence, "regime", atom=mreg.group(1).lower(), refs=refs, tax_year=tax_year_label)
            if c is not None:
                _judge_regime(c, mreg.group(1).lower(), sentence, refs, primary, secondary, prim_for,
                              conditions_mentioned, answer)
        if penalty and not figs and not v._amounts(sentence) and not example:
            c = _claim(claims, cid, sentence, "penalty", atom=_PENALTY.search(sentence).group(1), refs=refs,
                       tax_year=tax_year_label)
            if c is not None:
                _judge_words(c, sentence, refs, ("phrase", r"\bpenalt\w*|\bfine\b|default surcharge"), primary,
                             secondary, prim_for, conditions_mentioned)

    # section / rule references, sub-units and SRO numbers (whole answer)
    seen = set()
    s_refs = {}
    for s in primary + [x for x in secondary if x.tool != "system_rules"]:
        flat = re.sub(r"\s*\n\s*", " ", s.text).replace("\\n", " ")
        s_refs[s.sid] = {((b if b != "ito" else (s.book or "ito")), n) for b, n in _cites(flat)}
        for m in re.finditer(r'"section":\s*"(\d{1,3}[A-Z]{0,4})', s.text):       # rate-card / calculator rows
            s_refs[s.sid].add(("ito", m.group(1)))
    nonexist = {(b, n) for b, n, e in bad if not e}
    unread = {(b, n) for b, n, e in bad if e}
    sub_sta = {n for b, n, sub in _subrefs(answer) if rebook(b, n, sub) == "sta"}
    for book, num in _cites(answer):
        book = rebook(book, num)
        if book == "ito" and num in sub_sta and section_exists("sta", num):
            book = "sta"                    # the answer cites STA sub-units of this number
        if (book, num) in seen:
            continue
        seen.add((book, num))
        if section_exists(book, num) is False:
            from . import cite_check as _cc
            if _cc.denied(answer, num):
                continue                    # Batch 62: the answer denies a provision the user invented (H8 / H9)
        c = _claim(claims, cid, f"{'Section' if book in ('ito', 'sta') else 'Rule'} {num} "
                                f"({law_search.BOOKS.get(book, ('', '?'))[1]})", "section_reference",
                   atom=num, refs=[(book, num)], tax_year=tax_year_label)
        if c is None:
            break
        got = prim_for(book, num)
        via = next((s for s in primary if (book, num) in s_refs.get(s.sid, ())), None)
        via_sec = next((s for s in secondary if s.tool != "system_rules" and (book, num) in s_refs.get(s.sid, ())), None)
        omitted = law_search.omitted_note(book, num) if section_exists(book, num) is False else None
        if omitted:                     # Batch 23a: an omitted section is not a fabricated one
            if law_search.says_omitted(answer, num):
                c["evidence"].append({"source": None, "type": "law_text", "tool": None, "excerpt": omitted,
                                      "relationship": "supports", "note": "amendment footnote in the law text"})
                c["result"], c["reason"] = "supported", f"omitted provision, and the answer says so ({omitted})"
            elif via:                   # Batch 39: a statute in force still names it (s.168(3)(cb): "section 152A")
                c["evidence"].append(_ev(via, "supports", None, f"{_prov_label(via)} still names it"))
                c["result"], c["reason"] = "supported", (f"{num} is omitted ({omitted}), but {_prov_label(via)} as "
                                                         f"in force still names it")
            else:
                c["evidence"].append({"source": None, "type": "law_text", "tool": None, "excerpt": omitted,
                                      "relationship": "contradicts", "note": "amendment footnote in the law text"})
                c["result"], c["reason"] = "contradicted", f"{num} is omitted ({omitted}); cited as if in force"
        elif (book, num) in nonexist or section_exists(book, num) is False:
            c["evidence"].append({"source": None, "type": None, "tool": None, "excerpt": None,
                                  "relationship": "contradicts",
                                  "note": f"no such provision in the {law_search.BOOKS.get(book, ('', book))[1]}"})
            c["result"], c["reason"] = "fabricated", "the cited provision does not exist in the law text"
        elif got:
            s = got[0]
            eid = f"{s.sid}.E{len(s.excerpts) + 1}"
            s.excerpts.append({"eid": eid, "text": " ".join(s.text[:300].split()), "exceptions": []})
            c["evidence"].append(_ev(s, "supports", eid, "provision text read in this answer"))
            c["result"], c["reason"] = "supported", "provision text retrieved"
        elif (book, num) in unread:
            c["result"], c["reason"] = "unsupported", "cited in the Reference line without reading its text"
        elif via is not None:
            eid, _x = _excerpt(via, ("phrase", r"(?:section|rule|s\.)\s*%s\b" % re.escape(num)))
            c["evidence"].append(_ev(via, "supports", eid, f"named in {_prov_label(via)}; its own text not read"))
            c["result"], c["reason"] = "supported", f"referred to by {_prov_label(via)} (exists; cross-reference)"
        elif via_sec is not None:
            c["evidence"].append(_ev(via_sec, "supports", None, f"named by {via_sec.label}"))
            c["result"], c["reason"] = "supported_secondary", f"named by {via_sec.label}; the provision's text was not read"
        else:
            from . import cite_check
            if (book, num) in cite_check.SETTLED:
                sp = [s for s in secondary if s.tool == "system_rules"]
                if sp:
                    c["evidence"].append(_ev(sp[0], "supports", None, "settled point in the system rules"))
                c["result"], c["reason"] = "supported_secondary", "named in the system's settled points, text not read"
            else:
                c["result"], c["reason"] = "unsupported", "provision exists but its text was not read for this answer"
    for book, num, sub in _subrefs(answer):
        book = rebook(book, num, sub)
        key = (book, num, sub)
        if key in seen:
            continue
        seen.add(key)
        if book in ("it_rules", "st_rules") and _schedule_rule(answer, num, sub):
            continue                     # Batch 68: "Tenth Schedule rule 10(ga)" is not Income Tax Rule 10 (live Q8)
        if section_exists(book, num) is False:
            continue                                   # already reported as a fabricated section
        c = _claim(claims, cid, f"{'s.' if book in ('ito', 'sta') else 'r.'}{num}({sub})", "subsection_reference",
                   atom=f"{num}({sub})", refs=[(book, num)], tax_year=tax_year_label)
        if c is None:
            break
        try:
            found = law_search.get_clause(book, num, sub)
        except Exception:
            found = None
        if found:
            got = prim_for(book, num)
            if got:
                c["evidence"].append(_ev(got[0], "supports", None, f"sub-unit ({sub}) exists and its section was read"))
                c["result"], c["reason"] = "supported", f"({sub}) exists in {num}"
            else:
                c["result"], c["reason"] = "unsupported", f"({sub}) exists in {num} but the text was not read"
        elif law_search.omitted_note(book, num, sub):          # Batch 23a: omitted sub-unit
            om = law_search.omitted_note(book, num, sub)
            if law_search.says_omitted(answer, f"{num}({sub})") or law_search.says_omitted(answer, num):
                c["result"], c["reason"] = "supported", f"({sub}) of {num} was omitted, and the answer says so"
            else:
                c["result"], c["reason"] = "contradicted", f"({sub}) of {num} is omitted ({om}); cited as if in force"
        else:
            c["evidence"].append({"source": None, "type": None, "tool": None, "excerpt": None,
                                  "relationship": "contradicts", "note": f"no sub-unit ({sub}) in {num}"})
            c["result"], c["reason"] = "fabricated", f"{num} has no sub-section / clause ({sub})"
    sro_found, sro_in_law = {}, {}
    for s in srcs:
        if s.tool == "find_sro" and s.provision:
            m = _SRO.search(str(s.provision))
            if m:
                sro_found[(int(m.group(1)), m.group(2))] = s
    for s in primary:                # Batch 35: an SRO the statute itself names ("S.R.O 1125(I)/2011")
        for m in _SRO.finditer(s.text or ""):
            sro_in_law.setdefault((int(m.group(1)), m.group(2)), s)
    for m in _SRO.finditer(answer):
        key = (int(m.group(1)), m.group(2))
        if ("sro",) + key in seen:
            continue
        seen.add(("sro",) + key)
        _end = answer.find(".", m.end())
        _around = answer[answer.rfind(".", 0, m.start()) + 1:_end if _end >= 0 else len(answer)]
        if key not in sro_found and key not in sro_in_law and _SRO_DENIED.search(_around):
            continue     # Batch 61: "Mere paas SRO 1234(I)/2026 ka text nahi" — the answer refuses a user's SRO (H2)
        c = _claim(claims, cid, m.group(0), "sro_reference", atom=f"SRO {key[0]}(I)/{key[1]}",
                   tax_year=tax_year_label)
        if c is None:
            break
        s = sro_found.get(key)
        law = sro_in_law.get(key)
        if law and not s:
            c["evidence"].append(_ev(law, "supports", None, f"named in {_prov_label(law)}"))
            c["result"], c["reason"] = "supported", f"named in the law text read ({_prov_label(law)})"
        elif s:
            c["evidence"].append(_ev(s, "supports", None, "SRO tracker summary (secondary)"))
            c["result"], c["reason"] = "supported_secondary", "SRO found in the tracker; its text is a summary, not the notification"
        else:
            c["result"], c["reason"] = "unsupported", "SRO number not returned by any tool in this answer"

    dims = _dimensions(claims, calls, ok_calls, bad, want)
    ledger = {
        "v": LEDGER_VERSION,
        "claims": claims,
        "sources": {s.sid: _source_dict(s) for s in srcs if s.excerpts or any(
            e.get("source") == s.sid for c in claims for e in c["evidence"])},
        "tools": tools,
        "dimensions": dims,
        "tax_year": {"asked": tax_year_label if ty_asked else None,
                     "law_text_applies_from": f"{applies_from - 1}-{str(applies_from)[2:]}"},
    }
    return _fit(ledger)


def _atom(f):
    if f[0] == "pct":
        return f"{f[1]:g}%"
    if f[0] == "period":
        return f"{f[1]} {f[2]}s"
    if f[0] == "date":
        return f"{f[1]} {f[2].title()}"
    return str(f)


def _prov_label(s):
    if not s.provision:
        return s.label or s.tool
    book = s.book or "ito"
    unit = "s." if book in ("ito", "sta") else "r."
    p = str(s.provision)
    name = law_search.BOOKS.get(book, ("", book))[1]
    return f"{p} ({name})" if p.lower().startswith(("first", "second", "third", "fourth", "fifth", "sixth",
                                                    "seventh", "eighth", "ninth", "tenth", "eleventh",
                                                    "twelfth", "thirteenth", "schedule")) else f"{unit}{p} ({name})"


def _judge_words(c, sentence, refs, phrase, primary, secondary, prim_for, conditions_mentioned):
    """Exemption / qualitative penalty: the named provision (or, with none named, a primary passage that
    shares the sentence's words) must say it."""
    words = _words(sentence)
    named = [s for b, n in refs for s in prim_for(b, n)]
    pool = named or [s for s in primary if len(words & _words(s.text[:6000])) >= 3]
    if not pool:                     # Batch 35: a Roman Urdu sentence shares few words with the English text
        pool = [s for s in primary if s.tool not in ("tax_regime",) and re.search(phrase[1], s.text or "", re.I)][:3]
    for s in pool:
        if re.search(phrase[1], s.text, re.I):
            eid, exc = _excerpt(s, phrase)
            c["evidence"].append(_ev(s, "supports", eid))
            if exc and not conditions_mentioned:
                c["result"], c["reason"] = "exceptions_not_addressed", (
                    f"{_prov_label(s)} carries a proviso / exception the answer does not mention")
            else:
                c["result"], c["reason"] = "supported", f"stated in {_prov_label(s)}"
            return
    sec = [s for s in secondary if re.search(phrase[1], s.text, re.I) and len(words & _words(s.text)) >= 3]
    if sec:
        c["evidence"].append(_ev(sec[0], "supports", _excerpt(sec[0], phrase)[0], sec[0].label))
        c["result"], c["reason"] = "supported_secondary", f"only in a secondary source: {sec[0].label}"
    else:
        for s in named[:1]:
            c["evidence"].append(_ev(s, "insufficient", None, f"{_prov_label(s)} read; it does not say this"))
        c["result"], c["reason"] = "unsupported", f"no law text read in this answer says this ({c['atom']})"


_NEGATED = re.compile(r"(?:\bnot|\bno|\bnever|\bnahi|\bnahin|n't)\s+(?:an?\s+|the\s+)?$", re.I)
_EFFECTIVE = re.compile(r"\beffective(?:\s+tax)?\s+rate\b|\baverage\s+rate\b|\bof\s+(?:your|the)\s+(?:income|salary)\b", re.I)


_NEGATED_AFTER = re.compile(r"^[\s\"”']*(?:nahi|nahin|nai|na)\b", re.I)   # Batch 35: "minimum tax nahi hai"


def _negated(sentence, m):
    return bool(_NEGATED.search(sentence[max(0, m.start() - 14):m.start()]) or
                _NEGATED_AFTER.match(sentence[m.end():m.end() + 12]))


def _first_regime(sentence):
    """Batch 29b: the first regime word the sentence ASSERTS — "normal tax, not final tax" asserts no final tax.
    Batch 35: Roman Urdu puts the negation after the word ("minimum tax nahi hai")."""
    kinds = {_REGIME_WORD.get(m.group(1).lower(), m.group(1).lower()) for m in _REGIME.finditer(sentence or "")}
    if len(kinds) >= 2 and "|" in (sentence or ""):
        return None      # Batch 45: a comparison table row ("| Final tax | Minimum tax | Adjustable tax |") names all three
    for m in _REGIME.finditer(sentence or ""):
        if m.group(1).lower() != "not adjustable" and _negated(sentence, m):
            continue
        return m
    return None


def _first_exempt(sentence):
    for m in _EXEMPT.finditer(sentence or ""):
        if m.group(1).lower() not in ("not taxable",) and _negated(sentence, m):
            continue                                     # "tax-free nahi hoti" claims no exemption
        return m
    return None


def _is_ratio(sentence, pct, answer):
    """Batch 29b: an effective / average rate is a ratio of two amounts the answer gives, not a statutory rate."""
    if not _EFFECTIVE.search(sentence or ""):
        return False
    amts = sorted({a for a in _v()._amounts(answer or "") if a >= 1000})
    for x in amts:
        for y in amts:
            if y > x and abs(x / y * 100 - pct) < 0.006:
                return True
    return False


_HEDGE = re.compile(r"\b(?:if|unless|where|except|otherwise|provided|proviso\w*|opt\w*|fails?|instead|"
                    r"only when|subject to|conditions?|"
                    # Batch 39: Roman Urdu ("Excess sirf wahan adjustable hai jahan law kahe", "agar", "bashart")
                    r"agar|jahan|sirf|siwaye|bashart|warna|shart\w*|"
                    # Batch 55: a regime word inside an exclusion ("final-discharge income is not part of turnover")
                    # describes the excluded income, not the provision (Q30)
                    r"shamil nahi|excluded|exclud\w+|not included|other than|ke ilawa|ke bagh?air)\b", re.I)
_REGIME_WORD = {"final tax": "final", "final discharge": "final", "minimum tax": "minimum",
                "adjustable": "adjustable", "not adjustable": "final", "separate block": "separate block"}


_IF_CLAUSE = re.compile(r"\b(?:in case|where|if|unless|provided|except|notwithstanding|subject to|excess)\b", re.I)


def _conditional(text, rx):
    """Batch 38: True when every place the statute uses the regime word sits in a conditional clause
    ("the excess tax collected ... shall be adjustable in case the return is filed", s.169)."""
    hits = list(re.finditer(rx, text or "", re.I))
    if not hits:
        return False
    for m in hits:
        before = text[max(0, m.start() - 300): m.start()]
        cut = max(before.rfind(". "), before.rfind(";"), before.rfind(".\n"), before.rfind(":\n"))
        clause = before[cut + 1:] + re.split(r"[.:;]", text[m.start(): m.end() + 80])[0]
        if not _IF_CLAUSE.search(clause):
            return False
    return True


_SRO_DENIED = re.compile(r"\bnahi\b|\bnahin\b|\bnot\b|\bno\b|\bcannot\b|\bcan't\b|\bunable\b|"
                         r"\bmojood nahi|\bconfirm\b|\bverify\b|\btasdeeq\b", re.I)


def _judge_regime(c, word, sentence, refs, primary, secondary, prim_for, conditions_mentioned, answer=""):
    want = _REGIME_WORD.get(word, word)
    nums = {n for _b, n in refs}
    table = [s for s in secondary if s.tool == "tax_regime" and s.regime and
             (not nums or law_search._norm(s.provision or "") in nums)]
    # Batch 23a: the table is a summary. It contradicts only when no provision named in the sentence has the
    # regime the sentence states, the sentence is not about a condition / proviso, and the statute text read
    # does not use the word itself (s.153(3) provisos say "adjustable"; s.151(3) says "minimum tax").
    agree = [s for s in table if want in s.regime or (want == "final" and "final" in s.regime)]
    _w = r"\b%s\b" % re.escape(want.split()[0])
    statute_says = any(re.search(_w, s.text, re.I) and not _conditional(s.text, _w)   # Batch 39: not a proviso
                       for b, n in refs for s in prim_for(b, n))
    hedged = bool(_HEDGE.search(sentence or "")) or any("condition" in (s.regime or "") for s in table)
    # Batch 29: a sentence (or flattened table row) naming several provisions compares regimes; it is not a
    # claim about one provision, so the regime table cannot contradict it
    # Batch 59: a sentence naming no provision ("Adjustable tax is a credit against your year's tax") read
    # beside several regime rows defines a term; it is not a claim about the first row read (R53)
    one_row = bool(nums) or len({s.provision for s in table}) == 1
    # Batch 61: the table row itself names the regime as its exception ("adjustable instead for goods sold by a
    # manufacturer company", s.153) — a sentence giving that exception is not contradicted by it (L4)
    def _exception_named(src):
        m = re.search(_w + r"[^.]{0,120}", src.text or "", re.I)
        words = {w[:7] for w in re.findall(r"[a-z]{6,}", m.group(0).lower())[1:]} if m else set()
        return any(w in ((sentence or "") + " " + (answer or "")).lower() for w in words - {"instead", "contrac"})
    in_rule = any(_exception_named(s) for s in table)
    if table and not agree and not statute_says and not hedged and len(nums) <= 1 and one_row and not in_rule:
        s = table[0]
        c["evidence"].append(_ev(s, "contradicts", None, f"regime of {s.provision}: {s.regime}"))
        c["result"], c["reason"] = "contradicted", f"the regime table says {s.provision} is {s.regime}, not {want}"
        return
    quotes = [s for s in primary if s.tool == "tax_regime" and (not nums or law_search._norm(s.provision or "") in nums)
              and want.split()[0] in s.text.lower()]
    texts = [s for b, n in refs for s in prim_for(b, n)
             if re.search(r"\b%s\b" % re.escape(want.split()[0]), s.text, re.I)]
    for s in quotes + texts:
        eid, exc = _excerpt(s, ("phrase", r"\b%s\b" % re.escape(want.split()[0])))
        c["evidence"].append(_ev(s, "supports", eid))
        if s.tool != "tax_regime" and not conditions_mentioned and _conditional(s.text, r"\b%s\b" % re.escape(want.split()[0])):
            c["result"], c["reason"] = "exceptions_not_addressed", (
                f"{_prov_label(s)} says {want} only under a condition the answer does not mention")
        elif exc and not conditions_mentioned and s.tool != "tax_regime":
            c["result"], c["reason"] = "exceptions_not_addressed", (
                f"{_prov_label(s)} has a proviso / exception the answer does not mention")
        else:
            c["result"], c["reason"] = "supported", f"statutory words in {_prov_label(s)}"
        return
    if not texts:
        # Batch 29: "Both are adjustable" names no section; the statute read in this answer that SAYS it
        # ("shall be adjustable", s.231B(5) / s.234(5)) supports it
        rx = re.compile(r"\bshall\s+be\s+(?:treated\s+as\s+)?(?:an?\s+)?%s\b" % re.escape(want.split()[0]), re.I)
        said = [s for s in primary if s.tool != "tax_regime" and rx.search(s.text or "")]
        if said:
            eid, _exc = _excerpt(said[0], ("phrase", rx.pattern))
            c["evidence"].append(_ev(said[0], "supports", eid))
            c["result"], c["reason"] = "supported", f"statutory words in {_prov_label(said[0])}"
            return
    eng = [s for s in secondary if s.type == "engine" and want.split()[0] in s.text.lower()] + table
    if eng:
        c["evidence"].append(_ev(eng[0], "supports", None, eng[0].label))
        c["result"], c["reason"] = "supported_secondary", f"classification from {eng[0].label}, not from statute words"
    else:
        c["result"], c["reason"] = "unsupported", f"no source in this answer classifies it as {want}"


def _source_dict(s):
    doc = _document(s.book) if s.type == "primary" else None
    return {"type": s.type, "tool": s.tool, "tool_call": s.tool_id, "label": s.label,
            "document": doc, "provision": s.provision, "url": s.url,
            "effective_date": None,                     # not stated in the bundled texts: never guessed
            "excerpts": s.excerpts}


def _card_row(sec, fig):
    """(source, law note) when a WHT rate-card source carries this figure on a row that follows the FBR card
    where the law text differs (wht_law_audit.CARD_OVER); else None."""
    if fig[0] != "pct":
        return None
    from .wht_law_audit import CARD_OVER
    for s in sec:
        if s.tool not in ("find_wht_rates", "calculate_wht"):
            continue
        for row in CARD_OVER.values():
            if row["sub"] in s.text and fig[1] in (float(row["filer"]), float(row["non_filer"])):
                return s, row["law"]
    return None


# ── verification dimensions ──────────────────────────────────────────────────
LEGAL_FAIL = ("contradicted", "conflict", "fabricated")
LEGAL_GAP = ("unsupported", "not_applicable_year", "exceptions_not_addressed", "supported_secondary")


def _dimensions(claims, calls, ok_calls, bad, want):
    legal_claims = [c for c in claims]
    fails = [c for c in legal_claims if c["result"] in LEGAL_FAIL]
    gaps = [c for c in legal_claims if c["result"] in LEGAL_GAP]
    if fails:
        legal = {"status": "fail", "reason": "; ".join(f"{c['atom']}: {c['reason']}" for c in fails[:3])}
    elif gaps:
        legal = {"status": "partial", "reason": "; ".join(f"{c['atom']}: {c['reason']}" for c in gaps[:3])}
    elif legal_claims:
        card = sum(1 for c in legal_claims if str(c.get("reason", "")).startswith("FBR WHT rate card"))
        legal = {"status": "verified", "reason": f"{len(legal_claims)} claim(s) supported by applicable law text"
                 + (f" ({card} by the FBR WHT rate card 2026-27, law text noted)" if card else "")}
    else:
        legal = {"status": "not_established",
                 "reason": "no material legal claim could be checked (absence of claims is not proof)"}

    yrs = [c for c in claims if c["result"] == "not_applicable_year"]
    tax_year = ({"status": "partial", "reason": yrs[0]["reason"]} if yrs else
                {"status": "ok", "reason": ""} if want else {"status": "na", "reason": "no tax year named"})

    cond, missing, assumptions, regime_bad = [], [], [], False
    for n, a, r in ok_calls:
        for x in r.get("conditions_154A") or []:
            if x.get("status") in ("not met", "not confirmed"):
                cond.append(f"{x.get('condition')}: {x.get('status')}")
        missing += [str(x) for x in (r.get("missing") or [])]
        assumptions += [str(x) for x in (r.get("assumptions") or [])]
        res = r.get("result") if isinstance(r.get("result"), dict) else {}
        if (res.get("liability_status") or res.get("status")) == "conditional":
            missing.append(f"{n}: result is conditional")
        if n == "calculate_tax_profile" and r.get("regime_decisions") is None:
            regime_bad = True
    eligibility = ({"status": "fail", "reason": "regime not decided"} if regime_bad else
                   {"status": "partial", "reason": "; ".join(cond[:3])} if cond else
                   {"status": "ok", "reason": ""} if any(n == "calculate_tax_profile" for n, a, r in ok_calls) else
                   {"status": "na", "reason": ""})
    assume = ({"status": "conditional", "reason": "missing: " + "; ".join(_mask(x, 120) for x in missing[:4])}
              if missing else
              {"status": "assumptions_listed", "reason": "; ".join(_mask(x, 120) for x in assumptions[:4])}
              if assumptions else {"status": "ok" if ok_calls else "na", "reason": ""})

    fab = [c for c in claims if c["result"] == "fabricated"]
    sro_bad = [c for c in claims if c["category"] == "sro_reference" and c["result"] == "unsupported"]
    unread = [n for _b, n, e in bad if e]
    cites = [c for c in claims if c["category"] in ("section_reference", "subsection_reference", "sro_reference")]
    citation = ({"status": "fail", "reason": "; ".join(f"{c['atom']}: {c['reason']}" for c in (fab + sro_bad)[:3])}
                if fab or sro_bad else
                {"status": "partial", "reason": "cited without reading: " + ", ".join(unread)} if unread else
                {"status": "ok", "reason": ""} if cites else {"status": "na", "reason": ""})
    return {"legal": legal, "tax_year": tax_year, "eligibility": eligibility, "assumptions": assume,
            "citation": citation}


def _fit(ledger):
    """Keep the ledger small: trim exceptions, then excerpts, then claims, until it fits."""
    def size():
        return len(json.dumps(ledger, ensure_ascii=False, default=str).encode())
    if size() <= MAX_LEDGER_BYTES:
        return ledger
    for s in ledger["sources"].values():
        for e in s["excerpts"]:
            e["exceptions"] = [x[:160] for x in e["exceptions"][:1]]
    for limit in (600, 400, 250):
        if size() <= MAX_LEDGER_BYTES:
            break
        for s in ledger["sources"].values():
            for e in s["excerpts"]:
                e["text"] = e["text"][:limit]
    while size() > MAX_LEDGER_BYTES and len(ledger["claims"]) > 5:
        ledger["claims"] = ledger["claims"][:-1]
        ledger["truncated"] = True
    return ledger


# ── reading a stored ledger (admin) ──────────────────────────────────────────
def expand(ledger):
    """Claims with their evidence resolved to source + excerpt text, for the review screen."""
    if not isinstance(ledger, dict) or ledger.get("v") != LEDGER_VERSION:
        return []
    srcs = ledger.get("sources") or {}
    tools = {t["id"]: t for t in ledger.get("tools") or []}
    out = []
    for c in ledger.get("claims") or []:
        evs = []
        for e in c.get("evidence") or []:
            s = srcs.get(e.get("source") or "") or {}
            ex = next((x for x in s.get("excerpts") or [] if x.get("eid") == e.get("excerpt")), None)
            doc = s.get("document") or {}
            evs.append(dict(e, label=s.get("label") or s.get("tool"), provision=s.get("provision"),
                            document=doc.get("title"), version=doc.get("version"), url=s.get("url"),
                            excerpt_text=(ex or {}).get("text"), exceptions=(ex or {}).get("exceptions") or [],
                            tool_name=(tools.get(e.get("tool") or "") or {}).get("tool")))
        out.append(dict(c, evidence=evs))
    return out
