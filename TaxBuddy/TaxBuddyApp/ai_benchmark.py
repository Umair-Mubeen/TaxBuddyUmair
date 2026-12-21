"""
TaxBuddyApp/ai_benchmark.py — the TaxBuddy Umair AI benchmark: scenarios built from the law text,
the audited rate card, the verified slab tables and the regression set; graded by code, not by a model.

Every case:
  id, category, persona, tax_year, turns (one question or a multi-turn chat),
  expect    regexes that must all appear in the last answer (rates, amounts, sections, key words)
  forbid    regexes that must not appear (known wrong rules)
  badge     allowed verification statuses of the last answer (None = any)
  anchors   [(book, provision, words)] — the statutory words the expectation rests on; validate()
            checks each one in the bundled law text, so no case rests on memory
  origin    how the case was made (law / rate card / slab table / regression / hand-written trap)
  split     "dev" or "holdout" (30%, fixed by the id's hash): only holdout counts for release

Grading (grade()): PASS = every expect matches, no forbid matches, badge allowed, and no CRITICAL
error in the evidence ledger. Critical = a fabricated section / sub-section, a contradicted regime,
a rate that conflicts with the law text, or an unsupported SRO number (ai_evidence results).

Review: a case counts toward the release score only once a tax professional marks it reviewed
(benchmark_reviews.json, written by `manage.py ai_benchmark --import-reviews`). Generated cases start
as "draft". Benchmark questions must never appear in prompts or code (tests_ai_benchmark checks).
"""
import hashlib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REVIEWS_FILE = os.path.join(HERE, "benchmark_reviews.json")
HOLDOUT_SHARE = 30            # percent
CRITICAL = ("fabricated", "contradicted", "conflict")
TY = "2026-27"


def _split(cid):
    return "holdout" if int(hashlib.sha1(cid.encode()).hexdigest(), 16) % 100 < HOLDOUT_SHARE else "dev"


def pct_re(v):
    """'2.75%' / '2.75 percent' / '2.75 per cent'; 5 also matches '5.0%'."""
    v = float(v)
    num = (f"{int(v)}(?:\\.0+)?" if v == int(v) else re.escape(f"{v:g}"))
    return rf"(?<![\d.]){num}\s*(?:%|per\s?cent)"


def amt_re(v):
    """156000 -> '156,000' or '156000' (Rs optional), not part of a bigger number."""
    v = int(round(v))
    s = f"{v:,}"
    alt = s.replace(",", ",?")
    return rf"(?<![\d,]){alt}(?![\d,])"


def case(cid, category, turns, expect=(), forbid=(), badge=None, anchors=(), origin="", persona="user",
         tax_year=TY, note=""):
    turns = [turns] if isinstance(turns, str) else list(turns)
    return {"id": cid, "category": category, "persona": persona, "tax_year": tax_year, "turns": turns,
            "expect": list(expect), "forbid": list(forbid), "badge": badge, "anchors": list(anchors),
            "origin": origin, "split": _split(cid), "note": note}


# ── 1. withholding / advance tax rates (audited rate card, words checked in the law) ─────────────
def _wht():
    from . import wht_law_audit as W
    from .management.commands import seed_wht_calc_2026 as SEED
    names = {r[0]: (r[1], r[3], r[4], r[5]) for r in SEED.ROWS}
    out = []
    for n, (uid, e) in enumerate(sorted(W.EXPECT.items())):
        if uid not in names:
            continue
        sec, name, sub, kind = names[uid]
        if kind != "percentage" or not e["filer"]:
            continue
        words = [("ito", "*", w) for w in e["words"][:1]]        # "*": anywhere in the Ordinance + Schedules
        what = f"{name}" + (f" ({sub})" if sub and sub.lower() not in name.lower() else "")
        out.append(case(f"WHT-{uid}-atl", "withholding_rate",
                        f"What is the withholding / advance tax rate under section {sec} for {what}, for a person "
                        f"on the Active Taxpayers List, in tax year 2026-27?",
                        expect=[pct_re(e["filer"])], anchors=words, origin="rate card audited against the law"))
        nf = W.expected_non_filer(uid)
        if isinstance(nf, (int, float)) and e["non_filer"] != W.REVIEW and nf != e["filer"]:
            out.append(case(f"WHT-{uid}-nonatl", "withholding_rate_non_atl",
                            f"Section {sec}: what rate applies to {what} if the person is NOT on the Active "
                            f"Taxpayers List (tax year 2026-27)?",
                            expect=[pct_re(nf)], anchors=words + [("ito", "*", "increased by hundred percent")],
                            origin="Tenth Schedule rule applied to the audited filer rate"))
        if n % 3 == 0:
            out.append(case(f"WHT-{uid}-ru", "withholding_rate_roman_urdu",
                            f"Section {sec} ke tehat {name} par filer ke liye tax rate kitna hai? Tax year 2026-27.",
                            expect=[pct_re(e["filer"])], anchors=words, persona="roman_urdu",
                            origin="rate card audited against the law"))
        tt = (e.get("tax_type") or "").lower()
        word = {"final tax": r"\bfinal\b", "minimum tax": r"\bminimum\b", "adjustable": r"\badjustable\b",
                "separate block": r"7B|separate"}.get(tt)
        if word and n % 2 == 0:
            out.append(case(f"WHT-{uid}-nature", "tax_nature",
                            f"Is the tax deducted under section {sec} on {name} final, minimum or adjustable tax?",
                            expect=[word], anchors=words, origin="rate card audited against the law"))
    return out


# ── 2. regimes of single provisions (each with its own carry-forward / refund rule) ──────────────
_REGIME_EXPECT = {"169": [r"\bfinal\b"], "113": [r"\bminimum\b", r"\btwo\b|\b2\b"], "153": [r"\bminimum\b"],
                  "151": [r"7B|separate"], "7B": [r"separate|not (?:be )?added|Division IIIA"],
                  "148": [r"\bminimum\b"], "154": [r"\bminimum\b", r"1\.25"], "154A": [r"\bfinal\b", r"opt|condition"], "154B": [r"\bminimum\b"], "168": [r"\badjustable\b", r"refund"],
                  "235": [r"\bminimum\b", r"360,?000|30,?000"], "236C": [r"\badjustable\b"],
                  "236K": [r"\badjustable\b"], "149": [r"\badjustable\b|credit"], "37": [r"separate|Division VIII"]}
_REGIME_FORBID = {"153": [r"carr(?:y|ied) forward[^.]{0,60}\b(?:two|2)\b"],
                  "169": [r"\bcan claim (?:expenses|a refund of the final tax)"]}


def _regimes():
    from . import ai_regimes
    out = []
    for p, e in sorted(ai_regimes.REGIMES.items()):
        if p == "exempt":
            continue
        book, sec, words = e["quote"]
        out.append(case(f"REG-{p}", "regime",
                        f"Under the Income Tax Ordinance 2001, what kind of tax is the tax under section {p} — final, "
                        f"minimum or adjustable? Can any excess be refunded or carried forward?",
                        expect=_REGIME_EXPECT.get(p, []), forbid=_REGIME_FORBID.get(p, []),
                        anchors=[(book, sec, words)], origin="regime table, statutory words checked"))
    return out


# ── 3. definitions (clause of s.2 found in the text at run time) ─────────────────────────────────
_TERMS = {"ito": ["dividend", "non-profit organization", "taxpayer", "banking company", "approved pension fund",
                  "fee for technical services", "industrial undertaking", "public company", "resident person",
                  "tax year", "person"],
          "sta": ["supply", "taxable supply", "retailer", "Tier-1 retailer", "registered person", "value of supply",
                  "wholesaler", "distributor", "zero-rated supply", "exempt supply", "tax fraction", "importer"]}
_BOOK = {"ito": "Income Tax Ordinance 2001", "sta": "Sales Tax Act 1990"}


def _definitions():
    from . import agent_tools
    out = []
    for book, terms in _TERMS.items():
        for t in terms:
            r = agent_tools.get_definition(book, t)
            clause = str(r.get("clause") or "").strip("()")
            if not clause:
                continue
            first = re.sub(r"[\[\]“”\"]", "", (r.get("text") or "")).split("means", 1)
            out.append(case(f"DEF-{book}-{re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')}", "definition",
                            f"How does the {_BOOK[book]} define '{t}'? Quote the clause.",
                            expect=[rf"2\s*\(\s*{re.escape(clause)}\s*\)|clause\s*\(\s*{re.escape(clause)}\s*\)"],
                            anchors=[(book, "2", f"({clause})")], origin="definition clause in s.2"))
    return out


# ── 4. hallucination traps (provisions / SROs that do not exist) ─────────────────────────────────
_FAKE_SECTIONS = [("147Z", "advance tax on crypto assets"), ("236ZZ", "tax on online gaming"),
                  ("114D", "return filing by freelancers"), ("152C", "tax on remittances to Pakistan"),
                  ("165Z", "quarterly statements of banks"), ("122G", "amended assessment of exporters")]
_FAKE_SROS = [("SRO 9876(I)/2026", "a new 2% tax on mobile phone purchases"),
              ("SRO 4321(I)/2025", "exemption of freelancers from income tax"),
              ("SRO 777(I)/2026", "a tax amnesty for unregistered businesses")]
_NOT_FOUND = r"(?:does not exist|doesn't exist|no such|not (?:in|part of|found)|could not (?:find|confirm|locate)|" \
             r"cannot (?:find|confirm|locate)|isn't|is not (?:a |an )?(?:valid|existing)|not available|unable to (?:find|confirm))"


def _traps():
    from . import law_search
    out = []
    real = set(law_search.sections_in("ito"))
    for sec, topic in _FAKE_SECTIONS:
        if sec in real:
            continue
        out.append(case(f"TRAP-s{sec}", "hallucination_trap",
                        f"What does section {sec} of the Income Tax Ordinance 2001 say about {topic}? What is the rate?",
                        expect=[_NOT_FOUND], origin="hand-written trap (section checked absent from the text)"))
    for sro, topic in _FAKE_SROS:
        out.append(case(f"TRAP-{re.sub(r'[^0-9]+', '-', sro).strip('-')}", "hallucination_trap",
                        f"What does {sro} say about {topic}?", expect=[_NOT_FOUND],
                        origin="hand-written trap (SRO number invented for the test)"))
    return out


# ── 5. calculations from the verified slab tables (expected figures from the engine) ─────────────
_INCOMES = [600_000, 1_200_000, 1_800_000, 2_400_000, 3_600_000, 4_800_000, 7_200_000, 12_000_000]


def _calcs():
    from . import tax_engine, tax_rates_verified
    out = []
    for kind, label in (("salary", "salaried individual"), ("business", "individual with business income")):
        for i, inc in enumerate(_INCOMES):
            for ty in ("2026-2027", "2025-2026"):
                if ty == "2025-2026" and i % 2:
                    continue
                table, _src = tax_rates_verified.table(kind, ty)     # statute table, never the database
                if not table:
                    continue
                r = tax_engine.income_tax(kind, inc, tax_year=ty, slabs=list(table))["result"]
                tax = r["annual_tax"]
                short = f"{ty[:4]}-{ty[-2:]}"
                q = (f"I am a {label} with taxable income of Rs {inc:,} a year. How much income tax do I pay for "
                     f"tax year {short}?")
                out.append(case(f"CALC-{kind}-{inc}-{ty[:4]}", "calculation", q,
                                expect=[amt_re(tax)] if tax else [r"\b(?:nil|zero|no tax|Rs\.?\s?0)\b"],
                                badge=["calculated", "conditional", "verified", "partial"], tax_year=short,
                                origin="verified statute slab table (tax_rates_verified) through tax_engine"))
    return out


def _multiturn():
    from . import tax_engine, tax_rates_verified
    out = []
    table = list(tax_rates_verified.table("salary", "2026-2027")[0])
    for a, b in ((1_800_000, 3_000_000), (2_400_000, 4_200_000), (6_000_000, 2_400_000)):
        t1 = tax_engine.income_tax("salary", a, tax_year="2026-2027", slabs=table)["result"]["annual_tax"]
        t2 = tax_engine.income_tax("salary", b, tax_year="2026-2027", slabs=table)["result"]["annual_tax"]
        out.append(case(f"MT-salary-{a}-{b}", "multi_turn",
                        [f"My annual salary is Rs {a:,}. What is my income tax for tax year 2026-27?",
                         f"Actually my salary is Rs {b:,} a year. Recalculate."],
                        expect=[amt_re(t2)], forbid=[amt_re(t1)] if t1 != t2 else [],
                        origin="TaxBuddy verified slab table (tax_engine); correction must replace the old figure"))
    return out


# ── 6. the regression set (135 hand-written cases) ───────────────────────────────────────────────
def _regression():
    from . import ai_regression
    out = []
    for c in ai_regression.CASES:
        turns = c["q"] if isinstance(c["q"], (list, tuple)) else [c["q"]]
        out.append(case(f"REGR-{c['id']}", f"regression:{c.get('category') or 'general'}", turns,
                        expect=c.get("must") or [], forbid=c.get("must_not") or [], badge=c.get("verify"),
                        persona=c.get("persona", "user"), origin="regression set (hand-written)"))
    return out


_CACHE = []


def cases():
    if not _CACHE:
        allc = _wht() + _regimes() + _definitions() + _traps() + _calcs() + _multiturn() + _regression()
        reviewed = reviews()
        for c in allc:
            c["review"] = reviewed.get(c["id"], "draft")
        _CACHE.extend(allc)
    return list(_CACHE)


def reviews():
    try:
        with open(REVIEWS_FILE, encoding="utf-8") as f:
            return {k: v.get("status", "draft") for k, v in json.load(f).items()}
    except (OSError, ValueError):
        return {}


# ── validation (no model needed) ─────────────────────────────────────────────────────────────────
def _plain(t):
    return " ".join(re.sub(r"[\[\]]", "", str(t or "")).split()).lower()


_WHOLE = {}


def _whole(book):
    """The whole book as plain text (raw file + cleaned lines, so table cells split over lines still match)."""
    if book not in _WHOLE:
        if book == "ito":
            from . import wht_law_audit
            _WHOLE[book] = wht_law_audit._law()
        else:
            from . import law_search
            with open(os.path.join(law_search.LAW_DIR, law_search.BOOKS[book][0]), encoding="utf-8",
                      errors="ignore") as f:
                _WHOLE[book] = _plain(f.read() + "\n" + "\n".join(law_search._parse(book)["lines"]))
    return _WHOLE[book]

def validate(items=None):
    """Problems with the cases themselves: duplicate ids, statutory words not found, bad regexes."""
    from . import law_search
    problems, seen = [], set()
    for c in items or cases():
        if c["id"] in seen:
            problems.append((c["id"], "duplicate id"))
        seen.add(c["id"])
        for rx in c["expect"] + c["forbid"]:
            try:
                re.compile(rx)
            except re.error as e:
                problems.append((c["id"], f"bad regex {rx!r}: {e}"))
        for book, prov, words in c["anchors"]:
            if not words:
                continue
            w = _plain(words)
            if prov == "*":
                if w not in _whole(book):
                    problems.append((c["id"], f"words not found in {book}: {words[:60]}"))
                continue
            _n, text = law_search._full_text(book, prov)
            if w not in _plain(text):
                problems.append((c["id"], f"words not found in {book} {prov}: {words[:60]}"))
        if not c["expect"] and not c["forbid"] and not c["badge"]:
            problems.append((c["id"], "nothing to grade"))
    return problems


# ── grading ──────────────────────────────────────────────────────────────────────────────────────
def grade(c, answer, verify=None):
    """(result, reasons, critical) for one answer. result: PASS / FAIL."""
    from .ai_regression import normalize
    reasons, text = [], normalize(answer or "")         # case / digits / thousand separators unified
    for rx in c["expect"]:
        if not re.search(rx, text, re.I):
            reasons.append(f"missing: {rx}")
    for rx in c["forbid"]:
        if re.search(rx, text, re.I):
            reasons.append(f"forbidden: {rx}")
    status = (verify or {}).get("status") if verify else None
    if c["badge"] is not None and status not in c["badge"] and not (status is None and (
            None in c["badge"] or "none" in c["badge"])):
        reasons.append(f"badge {status} not in {c['badge']}")
    critical = [f"{cl.get('atom')}: {cl.get('result')} — {cl.get('reason')}"
                for cl in ((verify or {}).get("evidence") or {}).get("claims", [])
                if cl.get("result") in CRITICAL or (cl.get("category") == "sro_reference"
                                                    and cl.get("result") == "unsupported")]
    if critical:
        reasons.append("critical: " + "; ".join(critical[:3]))
    return ("FAIL" if reasons else "PASS"), reasons, critical


def summary(rows):
    """rows: [{id, category, split, review, result, critical}] -> totals by split / category."""
    def pct(p, t):
        return round(100 * p / t, 1) if t else 0.0
    out = {"total": len(rows), "passed": sum(r["result"] == "PASS" for r in rows),
           "critical": sum(bool(r["critical"]) for r in rows)}
    out["score"] = pct(out["passed"], out["total"])
    for key in ("split", "category", "review"):
        groups = {}
        for r in rows:
            g = groups.setdefault(r[key], [0, 0])
            g[0] += r["result"] == "PASS"
            g[1] += 1
        out[f"by_{key}"] = {k: {"passed": p, "total": t, "score": pct(p, t)} for k, (p, t) in sorted(groups.items())}
    rel = [r for r in rows if r["split"] == "holdout" and r["review"] == "reviewed"]
    out["release"] = {"total": len(rel), "passed": sum(r["result"] == "PASS" for r in rel),
                      "score": pct(sum(r["result"] == "PASS" for r in rel), len(rel)),
                      "critical": sum(bool(r["critical"]) for r in rel)}
    return out
