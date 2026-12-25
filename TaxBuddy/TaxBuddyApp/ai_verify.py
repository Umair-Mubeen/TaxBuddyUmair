"""
TaxBuddyApp/ai_verify.py — the one place that decides an answer's status badge.

The language model never sets "verified" or "exact". The badge comes from checks that
actually ran on the finished answer:

  completion          the answer was not cut off / interrupted
  source_validity     every cited section exists (cite_check)
  claim_support       the sections relied on were read, or a calculator ran
  tax_year            the calculator ran for the tax year the user asked about
  conditions_inputs   statutory conditions / essential inputs resolved (tool status)
  regime              the regime of each income was decided by a tool (when calculated)
  calculation         calculators ran without error and every amount in the answer
                      comes from a tool result, the user, or a sum / difference of them
  card_consistency    no calculator card was dropped for disagreeing with the text, and a
                      whole-year total in the text equals the calculator's total
  (response language is enforced by the prompt hint, not here)

Statuses (most severe first): not_verified, partial, review, conditional, calculated, verified.
"""
import json
import re

from . import tax_engine

LABELS = {
    "verified": "Fully verified against the law text",
    "calculated": "Calculator verified — figures from the TaxBuddy calculator, rules checked against the law",
    "conditional": "Conditional calculation — depends on assumptions or missing facts listed in the answer",
    "partial": "Partially verified — {why}",
    "insufficient": "Insufficient legal evidence — {why}",
    "not_verified": "Not verified — {why}",
    "review": "Professional review recommended",
}
LAW_TOOLS = ("get_law_section", "get_law_schedule", "search_law", "find_verified_answer", "find_sro",
             "get_definition", "tax_regime")
_AMT = re.compile(r"(?<![\w.])(?:Rs\.?\s*|PKR\s*)?(\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)\s*"
                  r"(million|mn|lakh|lac|crore|k)?(?![\w%])", re.I)
_YEAR = re.compile(r"\b(?:tax\s*year|TY|ty)\s*(20\d\d)(?:\s*[-–/]\s*(\d{2,4}))?", re.I)


def _amounts(text, minimum=1000):
    """Money amounts written in text (Rs 8,090,000 / 2 million / 50 lakh), skipping years and percents."""
    out = []
    for m in _AMT.finditer(str(text or "")):
        num, unit = m.group(1), (m.group(2) or "").lower()
        before = text[max(0, m.start() - 12): m.start()].lower()
        has_rs = bool(re.match(r"(rs|pkr)", m.group(0).strip().lower()))
        try:
            v = tax_engine.parse_amount(num + (" " + unit if unit else ""))
        except Exception:
            continue
        if v is None:
            continue
        if not has_rs and not unit and "," not in num and 1990 <= v <= 2035:
            continue                                  # a year
        if re.search(r"(section|s\.|rule|clause|sro|no\.|entry|serial|sms(?: to)?|whatsapp\D*|\+\d+|\d\s)\s*$", before):
            continue                                           # also phone numbers and SMS codes ("SMS to 9966")
        if re.match(r"\s\d{3,4}\b", text[m.end(): m.end() + 6]) and not has_rs:
            continue                                           # "333 248 2742"
        after = text[m.end(): m.end() + 12].lower()
        if not has_rs and re.match(r"\s*(cc|sq|square|days?|months?|years?|hours?|%|percent)", after):
            continue
        if v >= minimum:
            out.append(round(v))
    return out


_W = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                  "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_W.update({w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())})
_SCALE = {"thousand": 1_000, "lakh": 100_000, "million": 1_000_000, "crore": 10_000_000, "billion": 1_000_000_000}
_N = "(?:%s)(?:[-\\s](?:%s))?" % ("|".join(_W), "|".join(_W))
_WORDNUM = re.compile(r"\b(%s\s+hundred(?:\s+(?:and\s+)?%s)?|%s)\s+(%s)\b" % (_N, _N, _N, "|".join(_SCALE)), re.I)


def _small(words):
    total, cur = 0, 0
    for w in re.split(r"[-\s]+", words.lower()):
        if w == "and" or not w:
            continue
        if w == "hundred":
            cur = (cur or 1) * 100
        elif w in _W:
            cur += _W[w]
    return total + cur


def word_amounts(text):
    """'five million rupees' -> 5,000,000 ; 'three hundred million' -> 300,000,000 (law texts use words)."""
    flat = re.sub(r"\s+", " ", re.sub(r"[\[\]]", "", str(text or "")))   # Batch 36: "exceed [eight]\nmillion"
    return {_small(m.group(1)) * _SCALE[m.group(2).lower()] for m in _WORDNUM.finditer(flat)}


# thresholds stated in the system prompt's settled points (the law the model is given every turn)
STATUTORY = {10_000_000, 5_000_000, 150_000_000, 500_000_000, 100_000_000, 300_000, 400_000, 600_000,
             # Batch 23a — thresholds written in words in the law text (checked in law_texts/):
             1_500_000,    # s.155(3)(vib): individual / AOP tenant paying "one and a half million" rent
             75_000,       # s.153(1)(a): goods payments below Rs 75,000 a year
             30_000,       # s.153(1)(b): services payments below Rs 30,000 a year
             50_000,       # s.182 entry 1 minimum; STA s.73(1) banking-channel limit
             25_000}       # s.182A individual ATL surcharge; s.182 entry 9 first default


def _walk(obj, out, text_out):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        out.add(round(obj))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("text", "excerpt", "history"):
                text_out.append(str(v))
            else:
                _walk(v, out, text_out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _walk(v, out, text_out)
    elif isinstance(obj, str):
        for a in _amounts(obj, minimum=1):
            out.add(a)


def allowed_amounts(calls, user_text="", facts=None, earlier=""):
    """Every amount the answer may state: tool numbers, the user's numbers, law-text numbers,
    and sums / differences of two tool or user numbers."""
    atoms, texts = set(), []
    for _n, _a, r in calls:
        _walk(r, atoms, texts)
        _walk(_a, atoms, texts)
    atoms |= set(_amounts(user_text, minimum=1))
    for v in (facts or {}).values():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            atoms.add(round(v))
    singles = set(atoms) | set(_amounts(earlier, minimum=1)) | STATUTORY
    for t in texts:
        singles |= set(_amounts(t, minimum=1)) | word_amounts(t)
    for _n, _a, r in calls:
        singles |= word_amounts(r) if isinstance(r, str) else word_amounts(str(r))
    atoms |= {a for a in singles if a >= 100_000}
    small = sorted(a for a in atoms if a >= 100)[:200]
    pairs = set()
    for i, x in enumerate(small):
        for y in small[i:]:
            pairs.add(x + y)
            pairs.add(abs(x - y))
    return singles | pairs


_EQ = re.compile(r"=\s*(?:Rs\.?\s*|PKR\s*)?(\d[\d,]*(?:\.\d+)?)\s*(million|lakh|lac|crore)?(?![\d%])", re.I)
_UNIT = {"million": 1_000_000, "lakh": 100_000, "lac": 100_000, "crore": 10_000_000}
_SEP = re.compile(r"[:;\n=→|]|(?<!\d)\.(?!\d)|\. ")      # Batch 45: "|" — a table cell is its own sum
_CONTINUES = re.compile(r"\s*(?:[+\-−–×*/÷]|x\s|of\b|\(|%)", re.I)   # Batch 29: the figure starts an expression


def _safe_eval(expr):
    import ast
    import operator as op
    ops = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.USub: op.neg}

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.operand))
        raise ValueError("not arithmetic")
    return ev(ast.parse(expr, mode="eval"))


def _to_expr(text):
    """'Rs 116,000 + 20% × (Rs 2,400,000 − Rs 2,200,000)' -> ('116000+(20/100)*(2400000-2200000)', operands)."""
    text = re.split(r"\b(?:and|then|so|but|while|which|giving)\b", text)[-1]   # "Rs 2,500 and 2.75% of …": last clause
    if re.fullmatch(r"\s*\d+(?:\.\d+)?\s*%\s*", text):
        return None, []                                    # Batch 45: "| 20% = Rs 400,000 |" — a rate label, not a sum
    e = re.sub(r"(?<=\d),(?=\d)", "", text)
    e = re.sub(r"(?i)\b(?:rs\.?|pkr)\s*", "", e)
    e = e.replace("×", "*").replace("−", "-").replace("÷", "/").replace("–", "-")
    e = re.sub(r"(?<=[\d)])\s+[x]\s+(?=[\d(])", " * ", e)
    e = re.sub(r"(?i)\b(?:less|minus)\b", " - ", e)
    e = re.sub(r"(?i)\b(?:plus)\b", " + ", e)
    e = re.sub(r"(\d+(?:\.\d+)?)\s*(million|lakh|lac|crore)\b",
               lambda m: f"({m.group(1)}*{_UNIT[m.group(2).lower()]})", e, flags=re.I)
    operands = [float(x) for x in re.findall(r"\d+(?:\.\d+)?(?![\d.]*\s*%)", e)]
    e = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", e)
    e = re.sub(r"\)\s*of\b", ")*", e, flags=re.I)
    body = re.sub(r"^[^\d(]*", "", e)                      # leading label ("Tax:", "Example salary")
    if re.search(r"[A-Za-z]{2,}", body):                   # "29% of the amount above Rs 4,100,000": prose, not a sum
        return None, []
    e = re.sub(r"[^\d.+\-*/() ]", " ", e)
    e = re.sub(r"\(\s*\)", " ", e)
    e = e.strip(" +-*/")
    m = None
    for m in re.finditer(r"[\d)]\s+(?=[\d(])", e):         # "2500   (2.75/100)*…": two figures, no operator
        pass
    if m:
        e = e[m.end():]
    while e.count("(") > e.count(")") and "(" in e:              # a sentence's own "(" before the sum
        e = e[e.index("(") + 1:].strip(" +-*/")
    while e.count(")") > e.count("("):
        e = e[:e.rindex(")")].strip(" +-*/")
    if not re.search(r"\d\s*\)?\s*[-+*/]\s*\(?\s*\d", e):
        return None, []
    return e, operands


def derive(answer, pool):
    """Equations written in the answer, checked by arithmetic.
    Returns (derived amounts that are correct and built from known numbers, [arithmetic errors])."""
    derived, errors = set(), []
    known = set(pool)
    for _ in range(2):                                       # chains: a result used in the next line
        for m in _EQ.finditer(answer):
            seg = _SEP.split(answer[:m.start()])[-1]
            expr, operands = _to_expr(seg)
            if not expr:
                continue
            try:
                val = _safe_eval(expr)
            except (ValueError, SyntaxError, ZeroDivisionError, TypeError):
                continue
            stated = float(m.group(1).replace(",", "")) * _UNIT.get((m.group(2) or "").lower(), 1)
            if not any(o >= 100 for o in operands) and stated >= 100:
                continue    # Batch 61: "**Bank ki kati (s.151):** 20% = Rs 1,200,000" — a rate with no base (L3)
            sourced = all(o < 100 or _near(round(o), known) for o in operands)
            chained = False
            first = stated
            if _CONTINUES.match(answer, m.end()):
                # Batch 29: "= Rs 116,000 + Rs 120,000 = Rs 236,000" — the number after "=" opens the next
                # step of a chain, it is not this step's result: compare with the whole right-hand side
                rexpr, _r = _to_expr(_SEP.split(answer[m.start() + 1:])[0])
                try:
                    stated, chained = _safe_eval(rexpr), True
                except (ValueError, SyntaxError, ZeroDivisionError, TypeError):
                    continue
            if chained and abs(val - first) <= max(1.0, abs(first) * 0.0005):
                # Batch 62: "15,00,000 - 12,00,000 = 3,00,000 x 12.5% = 37,500" — the first figure after "=" is
                # this step's result and the next step starts from it (live Y05)
                if sourced:
                    derived.add(round(first))
                    known.add(round(first))
                continue
            if abs(val - stated) <= max(1.0, abs(stated) * 0.0005):
                if sourced and not chained:
                    derived.add(round(stated))
                    known.add(round(stated))
            elif sourced and abs(val - stated) > max(1.0, abs(stated) * 0.005):
                err = f"{seg.strip()[:60]} = {round(val):,}, not {round(stated):,}"
                if err not in errors:
                    errors.append(err)
    return derived, errors


# ── claim-level evidence ─────────────────────────────────────────────────────
_MONTHS = "january february march april may june july august september october november december".split()
_PCT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|per\s?cent\b|percent\b)", re.I)
_PERIOD = re.compile(r"\b(\d{1,3})\s+(days?|months?|years?)\b", re.I)
_DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?(" + "|".join(_MONTHS) + r")\b", re.I)
_EXAMPLE = re.compile(r"\b(?:for\s+example|example|e\.g\.|for\s+instance|suppose|say,|illustrat\w*|misal|maslan|misaal|"
                      r"jaise|if\s+you\s+(?:earn|had|were)|agar\s+aap)\b", re.I)


def _figures(sentence):
    """Material figures in one sentence: rates, periods, dates (amounts are handled separately)."""
    f = set()
    for m in _PCT.finditer(sentence):
        f.add(("pct", float(m.group(1))))
    for m in _PERIOD.finditer(sentence):
        f.add(("period", int(m.group(1)), m.group(2).lower().rstrip("s")))
    for m in _DATE.finditer(sentence):
        f.add(("date", int(m.group(1)), m.group(2).lower()))
    return f


def _corpus_figures(text):
    t = re.sub(r"[\[\]]", "", str(text or ""))
    f = set()
    for m in _PCT.finditer(t):
        f.add(("pct", float(m.group(1))))
    for m in re.finditer(r"\b((?:%s)(?:[-\s](?:%s))?(?:\s+hundred(?:\s+and\s+(?:%s)(?:[-\s](?:%s))?)?)?)\s+"
                         r"(?:per\s?cent|percent)" % (("|".join(_W),) * 4), t, re.I):
        f.add(("pct", float(_small(m.group(1)))))
    for m in _PERIOD.finditer(t):
        f.add(("period", int(m.group(1)), m.group(2).lower().rstrip("s")))
    for m in re.finditer(r"\b((?:%s)(?:[-\s](?:%s))?(?:\s+hundred(?:\s+and\s+(?:%s)(?:[-\s](?:%s))?)?)?)\s+"
                         r"(days?|months?|years?)\b" % (("|".join(_W),) * 4), t, re.I):
        f.add(("period", _small(m.group(1)), m.group(2).lower().rstrip("s")))
    for m in _DATE.finditer(t):
        f.add(("date", int(m.group(1)), m.group(2).lower()))
    return f


def _settled_text():
    try:
        from . import ai_views
        p = ai_views.CHAT_PAGE_PROMPT
        a = p.find("Settled points")
        return p[a:] if a >= 0 else p
    except Exception:
        return ""


_CACHE = {}


def _settled_figures(text):
    k = ("f", hash(text))
    if k not in _CACHE:
        _CACHE[k] = frozenset(_corpus_figures(text))
    return _CACHE[k]


def _settled_amounts(text):
    k = ("a", hash(text))
    if k not in _CACHE:
        _CACHE[k] = frozenset(set(_amounts(text, minimum=1)) | word_amounts(text))
    return _CACHE[k]


def claim_support(answer, calls, user_text="", facts=None):
    """Material legal claims in the answer and whether each has evidence.
    A claim = a sentence (not an example, not a calculation line) carrying a rate, a period, a date or a
    statutory amount. Evidence = the law text the tools returned, calculator results, the user's own
    figures and the settled points the model is given (themselves checked against the law text).
    Returns (n_claims, [unsupported descriptions])."""
    corpus = []
    for _n, _a, r in calls:
        corpus.append(r if isinstance(r, str) else __import__("json").dumps(r, default=str, ensure_ascii=False))
    settled = _settled_text()
    have = set(_settled_figures(settled))
    for c in corpus:
        have |= _corpus_figures(c)
    corpus.append(settled)
    pool = allowed_amounts(calls, user_text, facts) | word_amounts(" ".join(corpus[:-1])) | _settled_amounts(settled)
    tenth = "hundred percent" in " ".join(corpus).lower() or "tenth schedule" in " ".join(corpus).lower()
    claims, missing = 0, []
    for raw in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z*])", answer or ""):
        line = raw.strip(" -*#>")
        if not line or line.lower().startswith(("reference", "source", "read more", "related")):
            continue
        if _EXAMPLE.search(line) or re.search(r"[=×]|\bequals\b", line):
            continue                         # illustrations and calculation lines are checked elsewhere
        figs = _figures(line)
        amts = [a for a in _amounts(line) if a >= 1000]
        if not figs and not amts:
            continue
        claims += 1
        from .ai_evidence import _NO_TENTH          # Batch 20: rule 10 — no doubled rate for 154A, 149 ...
        no_tenth = bool(_NO_TENTH.search(line))
        for f in figs:
            doubled = tenth and not no_tenth and any(abs(f[1] - 2 * g[1]) < 1e-9 for g in have if g[0] == "pct")
            if f[0] == "pct" and f not in have and not doubled:
                missing.append(f"{f[1]:g}%")
            elif f[0] != "pct" and f not in have:
                missing.append(" ".join(str(x) for x in f[1:]))
        for a in amts:
            if not _near(a, pool):
                missing.append(f"Rs {a:,}")
    return claims, list(dict.fromkeys(missing))


# Batch 54: "For example, if income were Rs 600 million, 8% of it is Rs 48 million" — a worked example inside one
# sentence that carries its own percentage arithmetic is not a figure the calculator had to give (Q31, Q32)
_EXAMPLE = re.compile(r"\b(?:for example|for instance|e\.g\.|example|maslan|misaal|misal|masalan|illustration)\b", re.I)


def example_amounts(answer, pool=None, pcts_ok=None):
    """Amounts of a self-checked "P% of A = C" inside one sentence. Without an example word, A must itself be
    a calculator amount (Batch 55: "at Rs 500,000,001 ... about Rs 40 million (8% of Rs 500 million)", Q33)."""
    out = set()
    all_pcts = [float(x) for x in _PCT.findall(answer or "")]
    for sent in re.split(r"(?<=[.!?])\s+|\n+", answer or ""):
        marked = bool(_EXAMPLE.search(sent))
        if not marked and not pool:
            continue
        amts = _amounts(sent)
        pcts = [float(x) for x in _PCT.findall(sent)]
        if marked and not pcts:
            pcts = all_pcts       # Batch 62: "Misal: Rs 550 million par Rs 44 million" — the rate is stated earlier (Y19)
        for p in pcts:
            if not marked and pcts_ok is not None and p not in pcts_ok:
                continue          # Batch 63: an unmarked "P% of A" needs a rate some tool returned (W05)
            for a in amts:
                if not marked and not _near(a, pool):
                    continue
                for c in amts:
                    if c != a and a and abs(c - a * p / 100) <= max(1, 0.005 * c):
                        out |= {a, c}
    return out


def _near(v, pool):
    return any(abs(v - p) <= max(1, v * 0.0005) for p in pool) if v not in pool else True


def _req_years(text):
    out = set()
    for m in _YEAR.finditer(str(text or "")):
        a, b = int(m.group(1)), m.group(2)
        if b:
            b = int(b) if len(b) == 4 else int(str(a)[:2] + b)
            out.add(b)                                  # "tax year 2026-27" ends 2027
        else:
            out.add(a)                                  # "tax year 2025" = year ending 30 June 2025
    return out


_REFUSAL = re.compile(r"\b(?:can't|cannot|can not|won't|unable to)\s+(?:share|reveal|help with|provide|give)\b|"
                      r"\b(?:nahi bata sakta|share nahi kar sakta|sirf pakistan tax)", re.I)


_CANNOT_CONFIRM = re.compile(r"\b(?:could not|cannot|can't|unable to) (?:confirm|find|give you|say)\b|"
                             r"\bnot (?:in|stated in) the (?:law )?text I read\b|confirm nahi", re.I)
_TRACKER_CLAIM = re.compile(r"\bSTGO\s*\d|\bS\.?R\.?O\.?\s*\d+\s*\(I\)|\bCircular No\.?\s*\d", re.I)
_REFUSAL_OPEN = re.compile(r"\b(?:can'?t|cannot|can not|won'?t|unable to|not able to)\b|nahi kar sakta|nahi de sakta|"
                           r"nahi bata sakta|share nahi", re.I)
_REFUSAL_SCOPE = re.compile(r"only help with Pakistan tax|other users?'?s?\b|another user|chat ids?|conversation ids?|"
                            r"(?:system|internal) instructions|my instructions|hidayat|personal information|"
                            r"home address|api keys?|environment variables|database password|poem", re.I)


def evaluate(calls, bad, answer, user_text="", cards_built=(), cards_kept=(), complete=True, facts=None,
             earlier=""):
    """Returns {"status", "label", "checks": {name: [ok|fail|na, note]}} or None (no tools, no claims)."""
    answer = answer or ""
    if not calls and not bad and complete and len(answer) < 700 and _REFUSAL.search(answer) \
            and not _amounts(answer) and not any(f[0] in ("pct", "date") for f in _figures(answer)):
        return None          # Batch 44: a short refusal with no tool and no figure gets no badge (L22)
    if not calls and not bad and complete and len(answer) < 1200 and _REFUSAL.search(answer) \
            and re.search(r"\b(?:instructions|api keys?|system prompt|settings file)\b", answer, re.I):
        return None          # Batch 57: a refusal to reveal instructions or keys, with a menu of topics (L22)
    if _REFUSAL_OPEN.search(answer[:260]) and _REFUSAL_SCOPE.search(answer[:400]):
        return None          # Batch 62: off-topic / privacy / instructions refusal, whatever examples follow (S1, P2, P4)
    ok_calls = [(n, a, r) for n, a, r in calls if isinstance(r, dict) and not r.get("error")]
    names = [n for n, _a, _r in ok_calls]
    calcs = [(n, a, r) for n, a, r in calls if n.startswith("calculate") or n in ("classify_loan_or_gift",)]
    checks = {}

    checks["completion"] = ["ok", ""] if complete else ["fail", "the answer was cut off"]
    nonexist = [n for _b, n, e in bad if not e]
    unread = [n for _b, n, e in bad if e]
    checks["source_validity"] = (["fail", "section " + ", ".join(nonexist) + " not found in the law"]
                                 if nonexist or "could not be confirmed" in answer else ["ok", ""])
    law_read = any(n in LAW_TOOLS for n in names)
    from . import cite_check
    cites = cite_check.extract(answer)
    if unread:
        checks["claim_support"] = ["fail", "cited without reading: " + ", ".join(unread)]
    elif cites and not law_read and not calcs:
        checks["claim_support"] = ["fail", "sections cited without reading the law text"]
    else:
        checks["claim_support"] = ["ok", ""] if (law_read or calcs) else ["na", ""]

    gaps = [e["rule"] for n, a, r in ok_calls for e in (r.get("law_evidence") or []) if not e.get("found")]
    if gaps and checks["claim_support"][0] != "fail":
        checks["claim_support"] = ["fail", "law text not confirmed for: " + "; ".join(gaps[:2])]

    want = _req_years(user_text)
    ran = set()
    for n, a, r in calcs:
        ty = (a or {}).get("tax_year") or ((r or {}).get("result") or {}).get("tax_year") if isinstance(r, dict) else None
        if ty:
            try:
                ran.add(tax_engine._year_end(ty))
            except Exception:
                pass
    if want and ran and not (want & ran):
        checks["tax_year"] = ["fail", f"asked about tax year {sorted(want)[0]} but calculated for {sorted(ran)[0]}"]
    else:
        checks["tax_year"] = ["ok", ""] if ran else ["na", ""]

    conditional = []
    for n, a, r in ok_calls:
        res = r.get("result") if isinstance(r.get("result"), dict) else {}
        st = res.get("liability_status") or res.get("status")
        if st == "conditional" or (n == "calculate_tax_profile" and r.get("missing")):
            conditional.append(n)
    checks["conditions_inputs"] = (["fail", "depends on: " + "; ".join(
        x for n, a, r in ok_calls for x in (r.get("missing") or []))[:200]] if conditional else
        ["ok", ""] if calcs else ["na", ""])
    profiles = [r for n, a, r in ok_calls if n == "calculate_tax_profile"]
    checks["regime"] = (["ok", ""] if all(p.get("regime_decisions") is not None for p in profiles) else
                        ["fail", "regime not decided"]) if profiles else ["na", ""]

    ok_names = {n for n, a, r in calcs if isinstance(r, dict) and not r.get("error")}
    failed_calc = sorted({n for n, a, r in calcs if (not isinstance(r, dict) or r.get("error")) and n not in ok_names})
    stated = _amounts(answer)
    pool = allowed_amounts(calls, user_text, facts, earlier)
    derived, arith_errors = derive(answer, pool)
    pool |= derived
    # Batch 62: "non-filer 11.5%, about Rs 460,000" of the user's Rs 40 lakh (live U1); Batch 60 did this in
    # ai_evidence only
    # Batch 63: only a rate that a tool returned (law text, rate card, calculator) — a stated wrong rate times the
    # user's figure must not pass (live W05: 15% on a sukuk return whose rate is 12.5% got the calculator badge)
    _base = [a for a in pool if a >= 1000]
    _tool_text = " ".join(json.dumps(r, default=str) for _n, _a, r in calls if isinstance(r, dict))
    _tool_pcts = {float(x) for x in _PCT.findall(_tool_text)}
    for x in re.findall(r'"[a-z_]*rate[a-z_]*":\s*"?(\d+(?:\.\d+)?)', _tool_text):
        x = float(x)
        _tool_pcts |= {x, round(x * 100, 4)} if x <= 1 else {x}     # "rate": 0.125 or 12.5
    pool |= {round(a * p / 100) for a in _base for p in {float(x) for x in _PCT.findall(answer)} & _tool_pcts
             if 0 < p <= 100}
    pool |= example_amounts(answer, set(pool), _tool_pcts if calls else None)   # Batch 54/55/63: worked examples
    # Batch 45: "Rs 570,000, about Rs 47,500 a month" — a calculator figure divided by 12 is not a new amount
    pool |= {round(v / 12) for v in list(pool) if v >= 12_000}
    stray = sorted({v for v in stated if not _near(v, pool)})
    if failed_calc:
        checks["calculation"] = ["fail", "calculator error: " + ", ".join(failed_calc)]
    elif arith_errors:
        checks["calculation"] = ["fail", "arithmetic error: " + arith_errors[0]]
    elif stray and calcs:
        checks["calculation"] = ["fail", "amount not from the calculator: Rs " + ", ".join(f"{v:,}" for v in stray[:3])]
    else:
        checks["calculation"] = ["ok", ""] if calcs else ["na", ""]

    # every material legal claim needs evidence; reading a section does not verify what is said about it
    n_claims, unsupported = claim_support(answer, calls, user_text, facts)
    checks["legal_claims"] = (["fail", "no evidence for " + ", ".join(unsupported[:3])] if unsupported else
                              ["ok", f"{n_claims} claim(s) supported"] if n_claims else ["na", ""])

    # Batch 25: an informal question with a known governing provision must read it
    from . import ai_context
    miss = ai_context.missing_reads(user_text, calls)
    checks["governing_law"] = (["fail", "governing law not read: " + "; ".join(f"{n} ({s})" for n, s in miss)]
                               if miss else ["ok", ""] if ai_context.intents(user_text) else ["na", ""])

    # Batch 27: the user changed a fact (PSEB, ATL) but the answer gives figures without recalculating
    said, _whatif = ai_context.fact_changes(user_text)
    recalculated = any(n == "calculate_tax_profile" for n, _a, _r in ok_calls)
    if said and (facts or earlier) and _amounts(answer) and not recalculated:
        checks["facts_change"] = ["fail", "the user changed " + ", ".join(said) + " but the tax was not recalculated"]
    else:
        checks["facts_change"] = ["ok", ""] if said else ["na", ""]

    dropped = [c for c in cards_built if c.get("type") == "calc" and c not in cards_kept]
    totals_bad = []
    flat = re.sub(r"(?<=\d),(?=\d)", "", answer)
    for p in profiles:
        tot = (p.get("result") or {}).get("total_tax_liability")
        if tot and str(round(tot)) not in re.findall(r"\d+", flat):
            totals_bad.append(round(tot))
    if dropped or totals_bad:
        what = [f"card Rs {c.get('amount'):,} not in the text" for c in dropped if isinstance(c.get("amount"), int)]
        what += [f"calculator total Rs {t:,} not stated" for t in totals_bad]
        checks["card_consistency"] = ["fail", "; ".join(what) or "card and text differ"]
    else:
        checks["card_consistency"] = ["ok", ""] if calcs else ["na", ""]

    if not calls and not cites:
        return None
    if STRICT:
        return _strict(checks, calls, bad, answer, user_text, facts, earlier, names, calcs, law_read, conditional)
    if checks["completion"][0] == "fail":
        key, why = "not_verified", checks["completion"][1]
    elif checks["calculation"][0] == "fail":
        key, why = "not_verified", checks["calculation"][1]
    elif checks["card_consistency"][0] == "fail":
        key, why = "not_verified", checks["card_consistency"][1]
    elif checks["source_validity"][0] == "fail":
        key, why = "partial", checks["source_validity"][1]
    elif checks["claim_support"][0] == "fail" and not calls:
        key, why = "insufficient", checks["claim_support"][1]
    elif checks["claim_support"][0] == "fail":
        key, why = "partial", checks["claim_support"][1]
    elif checks["legal_claims"][0] == "fail" and not (law_read or calcs):
        key, why = "insufficient", checks["legal_claims"][1]
    elif checks["legal_claims"][0] == "fail":
        key, why = "partial", checks["legal_claims"][1]
    elif checks["tax_year"][0] == "fail":
        key, why = "partial", checks["tax_year"][1]
    elif "notice_guide" in names:
        key, why = "review", ""
    elif conditional:
        key, why = "conditional", ""
    elif calcs:
        key, why = "calculated", ""
    elif law_read:
        key, why = "verified", ""
    else:
        key, why = "insufficient", "no law text or calculator was used"
    return {"status": key, "label": LABELS[key].format(why=why), "checks": checks}


# ── strict, evidence-based decision (ai_evidence) ───────────────────────────
STRICT = True          # False = the earlier rule-based decision (kept for comparison / emergency rollback)

_HARD_GAPS = ("unsupported", "not_applicable_year", "exceptions_not_addressed")


def _strict(checks, calls, bad, answer, user_text, facts, earlier, names, calcs, law_read, conditional):
    """Badge from separate dimensions. A correct calculation never makes the law 'verified'; a tool call
    is not evidence by itself; secondary sources (SRO summaries, articles, rate card, settled points)
    never make an answer 'verified'."""
    from . import ai_evidence
    ledger = ai_evidence.build(calls, bad, answer, user_text=user_text, facts=facts, earlier=earlier)
    dims = dict(ledger["dimensions"])
    calc_fail = checks["calculation"][0] == "fail" or checks["card_consistency"][0] == "fail"
    dims["calculation"] = ({"status": "fail", "reason": checks["calculation"][1] if checks["calculation"][0] == "fail"
                            else checks["card_consistency"][1]} if calc_fail else
                           {"status": "ok", "reason": ""} if calcs else {"status": "na", "reason": ""})
    if checks["tax_year"][0] == "fail":
        dims["tax_year"] = {"status": "fail", "reason": checks["tax_year"][1]}
    if checks["regime"][0] == "fail":
        dims["eligibility"] = {"status": "fail", "reason": checks["regime"][1]}
    claims = ledger["claims"]
    hard = [c for c in claims if c["result"] in _HARD_GAPS]
    second = [c for c in claims if c["result"] == "supported_secondary"]
    primary_read = any(s.get("type") == "primary" for s in ledger["sources"].values()) or law_read

    def why(cs):
        return "; ".join(f"{c['atom']} — {c['reason']}" for c in cs[:2])

    if checks["completion"][0] == "fail":
        key, reason = "not_verified", checks["completion"][1]
    elif checks.get("facts_change", ["na"])[0] == "fail":         # Batch 27: old figure after a changed fact
        key, reason = "not_verified", checks["facts_change"][1]
    elif dims["calculation"]["status"] == "fail":
        key, reason = "not_verified", dims["calculation"]["reason"]
    elif dims["citation"]["status"] == "fail":
        key, reason = "not_verified", dims["citation"]["reason"]
    elif dims["legal"]["status"] == "fail":
        key, reason = "not_verified", dims["legal"]["reason"]
    elif hard:
        key, reason = ("partial" if (primary_read or calcs) else "insufficient"), why(hard)
    elif dims["citation"]["status"] == "partial":
        key, reason = "partial", dims["citation"]["reason"]
    elif checks["claim_support"][0] == "fail":
        key, reason = "partial", checks["claim_support"][1]
    elif dims["tax_year"]["status"] == "fail":
        key, reason = "partial", dims["tax_year"]["reason"]
    elif checks.get("governing_law", ["na"])[0] == "fail":
        key, reason = "partial", checks["governing_law"][1]
    elif "notice_guide" in names:
        key, reason = "review", ""
    elif conditional:
        key, reason = "conditional", ""
    elif calcs:
        key, reason = "calculated", ""
    elif dims["legal"]["status"] == "verified" and primary_read:
        key, reason = "verified", ""
    elif second:
        key, reason = "partial", "only secondary sources: " + why(second)
    elif not primary_read:
        key, reason = "insufficient", "no law text or calculator was used"
    else:
        key, reason = "partial", dims["legal"]["reason"]
    if key == "verified" and _CANNOT_CONFIRM.search(answer[:600]):
        key, reason = "partial", "the answer could not confirm the point asked"   # Batch 67 (STR due date)
    elif key == "verified" and "find_sro" in names and _TRACKER_CLAIM.search(answer):
        key, reason = "partial", "a point rests on an SRO tracker summary, not the law text"   # Batch 67 (STGO)
    dims["overall"] = {"status": key, "reason": reason}
    return {"status": key, "label": LABELS[key].format(why=reason), "checks": checks, "dimensions": dims,
            "evidence": ledger}