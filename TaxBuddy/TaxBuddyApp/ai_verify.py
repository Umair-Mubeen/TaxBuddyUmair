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
import re

from . import tax_engine

LABELS = {
    "verified": "Verified against the law text",
    "calculated": "Calculated by the TaxBuddy calculator and checked against the law",
    "conditional": "Conditional — depends on assumptions or missing facts listed in the answer",
    "partial": "Partially verified — {why}",
    "not_verified": "Not verified — {why}",
    "review": "Professional review recommended",
}
LAW_TOOLS = ("get_law_section", "get_law_schedule", "search_law", "find_verified_answer", "find_sro")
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
        if re.search(r"(section|s\.|rule|clause|sro|no\.|entry|serial)\s*$", before):
            continue
        after = text[m.end(): m.end() + 12].lower()
        if not has_rs and re.match(r"\s*(cc|sq|square|days?|months?|years?|hours?|%|percent)", after):
            continue
        if v >= minimum:
            out.append(round(v))
    return out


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
    singles = set(atoms) | set(_amounts(earlier, minimum=1))
    for t in texts:
        singles |= set(_amounts(t, minimum=1))
    small = sorted(a for a in atoms if a >= 100)[:200]
    pairs = set()
    for i, x in enumerate(small):
        for y in small[i:]:
            pairs.add(x + y)
            pairs.add(abs(x - y))
    return singles | pairs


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


def evaluate(calls, bad, answer, user_text="", cards_built=(), cards_kept=(), complete=True, facts=None,
             earlier=""):
    """Returns {"status", "label", "checks": {name: [ok|fail|na, note]}} or None (no tools, no claims)."""
    answer = answer or ""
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

    failed_calc = [n for n, a, r in calcs if not isinstance(r, dict) or r.get("error")]
    stated = _amounts(answer)
    pool = allowed_amounts(calls, user_text, facts, earlier)
    stray = sorted({v for v in stated if not _near(v, pool)})
    if failed_calc:
        checks["calculation"] = ["fail", "calculator error: " + ", ".join(failed_calc)]
    elif stray and calcs:
        checks["calculation"] = ["fail", "amount not from the calculator: Rs " + ", ".join(f"{v:,}" for v in stray[:3])]
    elif stray:
        checks["calculation"] = ["fail", "amounts not calculator-verified: Rs " + ", ".join(f"{v:,}" for v in stray[:3])]
    else:
        checks["calculation"] = ["ok", ""] if calcs else ["na", ""]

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

    if not calls and not cites and not stated:
        return None
    if checks["completion"][0] == "fail":
        key, why = "not_verified", checks["completion"][1]
    elif checks["calculation"][0] == "fail":
        key, why = ("not_verified" if calcs else "partial"), checks["calculation"][1]
    elif checks["card_consistency"][0] == "fail":
        key, why = "not_verified", checks["card_consistency"][1]
    elif checks["source_validity"][0] == "fail":
        key, why = "partial", checks["source_validity"][1]
    elif checks["claim_support"][0] == "fail":
        key, why = ("not_verified" if not calls else "partial"), checks["claim_support"][1]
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
        key, why = "not_verified", "no law text or calculator was used"
    return {"status": key, "label": LABELS[key].format(why=why), "checks": checks}
