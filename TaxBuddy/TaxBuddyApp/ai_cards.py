"""
TaxBuddyApp/ai_cards.py — Phase 4: structured answer cards for TaxBuddy Umair AI.

Cards are built from the TOOL RESULTS, not from the model's text, so every
number on a card is exactly what the tax engine computed:

  calc     one calculator result: headline amount, tax nature, working, law
  compare  the same calculation for a filer and a non-filer side by side
  law      a section / schedule entry that was read, with a short excerpt

Plus follow-up suggestions (in the user's language) and language detection
(English / Roman Urdu / Urdu script) used for the reply language and RTL layout.
"""
import re

# ── language ─────────────────────────────────────────────────────────────────
_URDU = re.compile(r"[؀-ۿ]")
_ROMAN = set("""hai hain hoon hun ho kya kia kitna kitni kitne kaise kese kab kahan mera meri mere
mujhe mjhe aap ap apna apni ka ki ke ko se me mein main par pe aur ya bhi nahi nhi tha thi
karna karein krna kro kar raha rahi wala wali agar to jo yeh ye woh wo sakta sakti chahiye
batao bataen bataein lagega lagta banega katta kat dena milta mila gaya""".split())


_BOTH = set("to me main par pe ho kar kat jo ye se ya mila ka".split())   # also English words / names
_ENGLISH = set("""the a an is are was were be been of to in on for with by from that this these those it its
i my me we our you your he she they them his her what which who whom how why when where whether do does did
not no and or but if than then so as at any all under explain calculate tax income section""".split())


def detect_lang(text):
    """'ur' (Urdu script), 'roman' (Roman Urdu) or 'en'."""
    t = str(text or "")
    letters = [c for c in t if c.isalpha()]
    if letters and sum(1 for c in letters if _URDU.match(c)) / len(letters) > 0.3:
        return "ur"
    words = re.findall(r"[a-z]+", t.lower())
    if not words:
        return "en"
    hits = sum(1 for w in words if w in _ROMAN and w not in _BOTH)
    weak = sum(1 for w in words if w in _BOTH)
    eng = sum(1 for w in words if w in _ENGLISH)
    if len(words) <= 4:
        return "roman" if hits >= 1 else "en"
    # "told me that … to declare" has two Roman-looking words but is English: weigh against English words
    return "roman" if hits >= 2 and hits + weak / 2 >= eng * 0.35 else "en"


# ── stray letters from another script ───────────────────────────────────────
# The model sometimes slips a Hindi (Devanagari) or Urdu letter into a Roman Urdu
# word ("sालana", "kaatا"). Such a word is written back in Latin letters.
_DEV_C = dict(zip("कखगघचछजझटठडढणतथदधनपफबभमयरलवशषसह",
                  "k kh g gh ch chh j jh t th d dh n t th d dh n p ph b bh m y r l v sh sh s h".split()))
_DEV_V = dict(zip("अआइईउऊएऐओऔ", "a aa i ee u oo e ai o au".split()))
_DEV_M = dict(zip("ािीुूेैोौ", "aa i ee u oo e ai o au".split()))
_UR_L = dict(zip("ابپتٹثجچحخدڈذرڑزژسشصضطظعغفقکگلمنںوہھیےئآة",
                 "a b p t t s j ch h kh d d z r r z zh s sh s z t z a gh f q k g l m n n o h h i e i aa h".split()))
_DEV = re.compile(r"[\u0900-\u097F]")
_UR_ANY = re.compile(r"[\u0600-\u06FF]")
_MIXED = re.compile(r"[\w\u0900-\u097F\u0600-\u06FF]+")


def _deva(word):
    out, n = [], len(word)
    for i, ch in enumerate(word):
        nxt = word[i + 1] if i + 1 < n else ""
        if ch in _DEV_C:
            out.append(_DEV_C[ch] + ("a" if nxt in _DEV_C else ""))
        elif ch in _DEV_V:
            out.append(_DEV_V[ch])
        elif ch in _DEV_M:
            out.append(_DEV_M[ch])
        elif ch in "ंँ":
            out.append("n")
        elif _DEV.match(ch):
            continue                       # virama, nukta, other signs
        else:
            out.append(ch)
    return "".join(out)


# ── Batch 28: internal tool names never reach the user ──────────────────────
_TOOL_WORDS = {
    "tax_regime": "the regime table", "get_law_section": "the law text", "get_law_schedule": "the Schedule text",
    "search_law": "a law search", "get_definition": "the definitions section", "find_wht_rates": "the rate card",
    "calculate_wht": "the withholding calculator", "calculate_tax_profile": "the tax calculator",
    "calculate_income_tax": "the tax calculator", "update_case_facts": "your saved facts",
    "find_verified_answer": "our checked answers", "find_sro": "the SRO tracker", "find_blog": "our articles",
    "check_atl": "the ATL check", "notice_guide": "the notice guide", "classify_loan_or_gift": "the gift / loan rules",
}
_TOOL_RX = re.compile(r"`?\b(" + "|".join(sorted(_TOOL_WORDS, key=len, reverse=True)) + r"|calculate_[a-z_]+)\b`?"
                      r"(?:\s*\([^)=\n]{0,40}=[^)\n]{0,80}\))?")   # only an argument list "(book=ITO, number=170)"


def scrub_tools(text, lang="en"):
    """Replace internal tool names ("tax_regime / s.170 dekhna hoga", "read it with get_law_section") with
    plain words. Section numbers, amounts and the rest of the text are untouched."""
    def word(m):
        w = _TOOL_WORDS.get(m.group(1), "the tax calculator")
        return w[4:] if lang == "roman" and w.startswith("the ") else w   # Batch 35: "law text se", not "the law text se"
    text = _TOOL_RX.sub(word, text or "")
    return _RS_DUP.sub(lambda m: "Rs" if m.group(0).endswith("Rs") else "", text)   # Batch 41: "RRs 10 lakh", "Rs. Rs 500"


_RS_DUP = re.compile(r"\bR+Rs\b|\bRs\.?\s+(?=Rs\b)")


def fix_script(text, lang="en"):
    """Rewrite words that mix Latin letters with Devanagari or (outside Urdu answers)
    Arabic-script letters. Whole Urdu words and Urdu answers are left alone."""
    def one(m):
        w = m.group(0)
        latin = re.search(r"[A-Za-z]", w)
        if _DEV.search(w):
            w = _deva(w)
        if lang != "ur" and latin and _UR_ANY.search(w):
            w = "".join(_UR_L.get(c, "" if _UR_ANY.match(c) else c) for c in w)
        return w
    t = str(text or "")
    if not (_DEV.search(t) or _UR_ANY.search(t)):
        return t
    t = _MIXED.sub(one, t)
    return roman_only(t) if lang == "roman" else t


# Batch 35: whole Urdu-script words inside a Roman Urdu line ("teen saal ke andar di جائے۔")
_UR_WORDS = {"جائے": "jaye", "جائیں": "jayen", "ہے": "hai", "ہیں": "hain", "کے": "ke", "کی": "ki", "کا": "ka",
             "میں": "mein", "اور": "aur", "سے": "se", "کو": "ko", "پر": "par", "نہیں": "nahi", "ہو": "ho",
             "گا": "ga", "گی": "gi", "کر": "kar", "یہ": "yeh", "وہ": "woh", "۔": "."}
_UR_RUN = re.compile(r"[\u0600-\u06FF]+[۔]?|۔")
# Batch 43: heading words in a short Roman line ("Ahm نکات:") — too short for the 3:1 Latin rule above
_UR_HEAD = {"اہم": "aham", "نکات": "nukaat", "نکتہ": "nukta", "خلاصہ": "khulasa", "نتیجہ": "nateeja",
            "حساب": "hisaab", "شرائط": "sharait", "مثال": "misaal", "تفصیل": "tafseel"}


def roman_only(text):
    """In a Roman Urdu answer, rewrite Urdu-script words that sit in a mainly Latin line."""
    out = []
    for line in str(text or "").split("\n"):
        latin = len(re.findall(r"[A-Za-z]", line))
        urdu = len(re.findall(r"[\u0600-\u06FF]", line))
        words = _UR_RUN.findall(line)
        head = urdu and latin >= 2 and all(w.rstrip("۔") in _UR_HEAD for w in words)
        if urdu and (latin > 3 * urdu or head):
            def one(m):
                w = m.group(0)
                stop = "." if w.endswith("۔") else ""
                w = w.rstrip("۔")
                return (_UR_WORDS.get(w) or _UR_HEAD.get(w) or "".join(_UR_L.get(c, "") for c in w) if w else "") + stop
            line = _UR_RUN.sub(one, line)
        out.append(line)
    return "\n".join(out)


LANG_HINT = {
    "ur": "[Reply in Urdu script.]",
    "roman": "[Reply in Roman Urdu.]",
    "en": "[Reply in English.]",
}

# ── calculator cards ─────────────────────────────────────────────────────────
_CALC = {   # tool -> (title EN, title Roman Urdu, headline key, headline label EN, label RU)
    "calculate_income_tax": ("Income tax", "Income tax", "annual_tax", "Annual tax", "Saalana tax"),
    "calculate_super_tax": ("Super tax (s.4C)", "Super tax (s.4C)", "super_tax", "Super tax", "Super tax"),
    "calculate_advance_tax_147": ("Advance tax (s.147)", "Advance tax (s.147)", "payable", "Payable this quarter", "Is quarter ki qist"),
    "calculate_cgt_property": ("Capital gains tax — property", "Property ka CGT", "cgt", "CGT", "CGT"),
    "calculate_cgt_securities": ("Capital gains tax — shares", "Shares ka CGT", "cgt", "CGT", "CGT"),
    "calculate_property_advance_tax": ("Property advance tax", "Property advance tax", "advance_tax", "Advance tax", "Advance tax"),
    "calculate_vehicle_tax": ("Vehicle tax", "Gaari ka tax", "advance_tax", "Advance tax", "Advance tax"),
    "calculate_karachi_fmv": ("FBR value — Karachi", "FBR value — Karachi", "fmv", "Fair market value", "Fair market value"),
    "calculate_input_tax_adjustment": ("Sales tax — input adjustment (s.8B)", "Sales tax — input adjustment (s.8B)",
                                       "payable_sales_tax", "Sales tax payable", "Qabil-e-adaigi sales tax"),
}
_CALC_UR = {   # tool -> (title, headline label) for Urdu-script answers
    "calculate_income_tax": ("انکم ٹیکس", "سالانہ ٹیکس"),
    "calculate_super_tax": ("سپر ٹیکس (4C)", "سپر ٹیکس"),
    "calculate_advance_tax_147": ("ایڈوانس ٹیکس (147)", "اس سہ ماہی کی قسط"),
    "calculate_cgt_property": ("جائیداد پر کیپیٹل گین ٹیکس", "کیپیٹل گین ٹیکس"),
    "calculate_cgt_securities": ("شیئرز پر کیپیٹل گین ٹیکس", "کیپیٹل گین ٹیکس"),
    "calculate_property_advance_tax": ("جائیداد ایڈوانس ٹیکس", "ایڈوانس ٹیکس"),
    "calculate_vehicle_tax": ("گاڑی کا ٹیکس", "ایڈوانس ٹیکس"),
    "calculate_karachi_fmv": ("ایف بی آر ویلیو — کراچی", "فیئر مارکیٹ ویلیو"),
    "calculate_input_tax_adjustment": ("سیلز ٹیکس — ان پٹ ایڈجسٹمنٹ (8B)", "قابلِ ادائیگی سیلز ٹیکس"),
}
_EXTRA_UR = {"Mahana": "ماہانہ", "Rate": "شرح", "Munafa": "منافع", "Aakhri tareekh": "آخری تاریخ"}
_NATURE_UR = {"final": "حتمی ٹیکس", "minimum": "کم از کم ٹیکس", "adjustable": "قابلِ ایڈجسٹ",
              "separate block": "الگ بلاک", "separate tax": "الگ ٹیکس", "separate table": "الگ ٹیبل",
              "advance tax (adjustable)": "ایڈوانس ٹیکس (قابلِ ایڈجسٹ)", "normal tax regime": "عام سلیب ٹیکس",
              "valuation": "ویلیوایشن"}
_NATURE_RU = {"final": "Final tax", "minimum": "Minimum tax", "adjustable": "Adjustable",
              "separate block": "Separate block", "separate tax": "Alag tax",
              "advance tax (adjustable)": "Advance tax (adjustable)", "normal tax regime": "Normal slab tax",
              "valuation": "Valuation"}


def _amount(v):
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return None


def _subtitle(name, args):
    a = args or {}
    if name == "calculate_income_tax":
        return f"{a.get('income_type', '').title()} · {a.get('tax_year') or '2026-2027'}"
    if name == "calculate_property_advance_tax":
        return ("Sale · s.236C" if a.get("side") == "sale" else "Purchase · s.236K")
    if name == "calculate_vehicle_tax":
        return f"{str(a.get('kind', '')).replace('_', ' ').title()} · {a.get('engine_cc', '')}cc"
    if name == "calculate_cgt_property":
        return f"{str(a.get('property_type', '')).title()}"
    if name == "calculate_karachi_fmv":
        return str(a.get("area", ""))
    return ""


def _atl(args):
    v = (args or {}).get("on_atl", True)
    return str(v).strip().lower() not in ("false", "0", "no", "non_filer", "nonfiler")


_INCOME_L = {
    "en": {"title": "Individual Income Tax", "title_aop": "AOP Income Tax",
           "mixed": "Mixed Income", "salary": "Salary Income", "business": "Business Income",
           "rental": "Property Income", "aop": "AOP Income",
           "profit_on_debt": "Profit on Debt (bank profit)", "other_sources": "Income from Other Sources",
           "exports": "Export Income", "exports_final": "Export Income (s.154A)",
           "dividend": "Dividend Income (s.5)", "capital_gains": "Capital Gains",
           "r_salary": "Salaried Rates", "r_business": "Non-Salaried Rates", "r_aop": "AOP Rates",
           "r_final": "Final / Separate Tax"},
    "roman": {"title": "Individual Income Tax", "title_aop": "AOP Income Tax",
              "mixed": "Mixed income", "salary": "Salary income", "business": "Business income",
              "rental": "Kiraye ki income", "aop": "AOP income",
              "profit_on_debt": "Bank profit (profit on debt)", "other_sources": "Doosre zaraye ki income",
              "exports": "Export ki income", "exports_final": "Export ki income (s.154A)",
              "dividend": "Dividend ki income (s.5)", "capital_gains": "Capital gains",
              "r_salary": "salaried rates", "r_business": "non-salaried rates", "r_aop": "AOP rates",
              "r_final": "final / alag tax"},
    "ur": {"title": "انفرادی انکم ٹیکس", "title_aop": "AOP انکم ٹیکس",
           "mixed": "مخلوط آمدنی", "salary": "تنخواہ کی آمدنی", "business": "کاروباری آمدنی",
           "rental": "کرایہ کی آمدنی", "aop": "AOP آمدنی",
           "profit_on_debt": "بینک منافع", "other_sources": "دیگر ذرائع کی آمدنی",
           "exports": "برآمدی آمدنی", "exports_final": "برآمدی آمدنی (s.154A)",
           "dividend": "ڈیویڈنڈ کی آمدنی (s.5)", "capital_gains": "کیپیٹل گین",
           "r_salary": "تنخواہ دار شرح", "r_business": "غیر تنخواہ دار شرح", "r_aop": "AOP شرح",
           "r_final": "حتمی / علیحدہ ٹیکس"},
}


def income_label(res, lang="en", year=""):
    """(title, subtitle) from the calculator's own income_composition and rates_used — never from words in
    the question or the tool's income_type argument. None when the result has no composition."""
    kind = res.get("income_composition")
    if not kind:
        return None
    L = _INCOME_L.get(lang, _INCOME_L["en"])
    rates = res.get("rates_used") or ("aop" if kind == "aop" else "business")
    if kind in ("exports_final", "profit_on_debt", "dividend", "capital_gains") and not res.get("taxable_income"):
        rates = "final"                       # Batch 28: no slab income — the tax is final / separate block
    title = L["title_aop"] if kind == "aop" else L["title"]
    sub = f"{L.get(kind, kind)} — {L.get('r_' + rates, rates)}"
    return title, sub + (f" · {year}" if year else "")


def calc_card(name, args, result, lang="en"):
    spec = _CALC.get(name)
    if not spec or not isinstance(result, dict) or result.get("error") or "result" not in result:
        return None
    title_en, title_ru, key, lab_en, lab_ru = spec
    r = result["result"]
    head = _amount(r.get(key))
    if head is None:
        return None
    ru = lang != "en"
    extra = []
    if name == "calculate_income_tax":
        extra.append(["Monthly" if not ru else "Mahana", _amount(r.get("monthly_tax"))])
        if r.get("vps_credit"):
            extra.append(["VPS credit (s.63)", _amount(r.get("vps_credit"))])
    if name == "calculate_input_tax_adjustment":
        for k, lab in (("admissible_input", "Admissible input"), ("actual_adjustment", "Input adjusted"),
                       ("restricted_input", "Restricted (s.8B(1))"), ("excess_admissible_input", "Excess input"),
                       ("total_unadjusted_input", "Carried forward (s.10)")):
            extra.append([lab, _amount(r.get(k))])
    for k, lab in (("rate_percent", "Rate"), ("capital_gain", "Gain" if not ru else "Munafa")):
        if r.get(k) not in (None, ""):
            extra.append([lab, (f"{r[k]:g}%" if k == "rate_percent" else _amount(r[k]))])
    if r.get("due_date"):
        extra.append(["Due date" if not ru else "Aakhri tareekh", r["due_date"]])
    nature = result.get("tax_nature") or {}
    ntype = nature.get("type", "")
    sub = _subtitle(name, args)
    own = income_label(r, lang, (args or {}).get("tax_year") or "2026-2027") if name == "calculate_income_tax" else None
    if name in ("calculate_property_advance_tax", "calculate_vehicle_tax", "calculate_cgt_property",
                "calculate_cgt_securities"):
        sub = (sub + " · " if sub else "") + (("Filer" if _atl(args) else "Non-filer"))
    title, label = (title_ru, lab_ru) if ru else (title_en, lab_en)
    nlabel = _NATURE_RU.get(ntype, ntype.title()) if ru else ntype.title()
    if lang == "ur":
        title, label = _CALC_UR.get(name, (title, label))
        extra = [[_EXTRA_UR.get(k, k), v] for k, v in extra]
        nlabel = _NATURE_UR.get(ntype, nlabel)
    if own:
        title, sub = own
    checks = [_amount(r.get("admissible_input"))] if name == "calculate_input_tax_adjustment" else []
    return {
        "type": "calc", "tool": name, "check_amounts": [c for c in checks if c],
        "title": title, "subtitle": sub,
        "label": label, "amount": head,
        "extra": [e for e in extra if e[1] not in (None, "")],
        "nature": {"type": ntype, "label": nlabel,
                   "why": nature.get("why", "")},
        "working": [str(w) for w in (result.get("working") or [])][:8],
        "law": [str(x) for x in (result.get("law") or []) if x][:5],
        "link": result.get("calculator"),
    }


def compare_cards(calls, lang="en"):
    """Filer vs non-filer: the same calculator called twice with only on_atl different."""
    out, used = [], set()
    for i, (n1, a1, r1) in enumerate(calls):
        for j in range(i + 1, len(calls)):
            n2, a2, r2 = calls[j]
            if n1 != n2 or j in used or i in used:
                continue
            k1 = {k: v for k, v in (a1 or {}).items() if k != "on_atl"}
            k2 = {k: v for k, v in (a2 or {}).items() if k != "on_atl"}
            if k1 != k2 or _atl(a1) == _atl(a2):
                continue
            c1, c2 = calc_card(n1, a1, r1, lang), calc_card(n2, a2, r2, lang)
            if not c1 or not c2:
                continue
            filer, non = (c1, c2) if _atl(a1) else (c2, c1)
            ru = lang != "en"
            out.append({
                "type": "compare", "title": filer["title"], "subtitle": re.sub(r"\s·\s(Filer|Non-filer)$", "", filer["subtitle"]),
                "rows": [["Filer (ATL)" if lang != "ur" else "فائلر (اے ٹی ایل)", filer["amount"],
                          next((e[1] for e in filer["extra"] if e[0] in ("Rate", "شرح")), "")],
                         ["Non-filer" if lang != "ur" else "نان فائلر", non["amount"],
                          next((e[1] for e in non["extra"] if e[0] in ("Rate", "شرح")), "")]],
                "saving": non["amount"] - filer["amount"],
                "saving_label": ("فائلر بننے سے بچت" if lang == "ur" else
                                 "Filer banne se bachat" if ru else "Saving by filing"),
                "law": sorted(set(filer["law"]) | set(non["law"]))[:5], "link": filer["link"],
            })
            used |= {i, j}
    return out, used


def law_card(name, args, result):
    if not isinstance(result, dict) or result.get("error"):
        return None
    text = re.sub(r"\s+", " ", str(result.get("text") or "")).strip()
    excerpt = text[:420] + ("…" if len(text) > 420 else "")
    if name == "get_law_section" and result.get("omitted"):
        ref = f"Section {result.get('section')}"
        return {"type": "law", "ref": ref, "title": "Omitted — not in force", "book": result.get("book") or "",
                "edition": "", "excerpt": " ".join(result.get("history") or [])[:420]}
    if name == "get_law_section":
        ref = f"{result.get('unit', 'Section')} {result.get('section')}"
        title = result.get("title") or ""
    elif name == "get_law_schedule":
        ref, title = result.get("schedule") or "Schedule", ""
    else:
        return None
    return {"type": "law", "ref": ref, "title": title, "book": result.get("book"),
            "edition": result.get("edition"), "excerpt": excerpt}


_NOTICE_L = {
    "en": ("Notice", "Reply by", "Days left", "Served on", "Documents to collect", "If ignored"),
    "roman": ("Notice", "Jawab ki tareekh", "Din baqi", "Notice mila", "Documents jama karein", "Jawab na diya to"),
    "ur": ("نوٹس", "جواب کی تاریخ", "باقی دن", "نوٹس ملا", "دستاویزات جمع کریں", "جواب نہ دیا تو"),
}


def notice_card(name, args, res, lang="en"):
    if name != "notice_guide" or not isinstance(res, dict) or res.get("error"):
        return None
    L = _NOTICE_L.get(lang, _NOTICE_L["en"])
    d = res.get("dates") or {}
    def dmy(x):                    # 2026-12-10 -> 10-12-2026
        return "-".join(reversed(x.split("-"))) if re.fullmatch(r"\d{4}-\d\d-\d\d", x or "") else x
    due = dmy(d.get("compliance_date") or d.get("30_days_from_service") or "")
    left = d.get("days_left")
    extra = []
    if due:
        extra.append([L[1], due])
    if left is not None:
        extra.append([L[2], str(left) if left >= 0 else f"{left} (overdue)"])
    if d.get("served_on"):
        extra.append([L[3], dmy(d["served_on"])])
    return {"type": "notice", "title": f"{L[0]}: s.{res.get('section')} — {res.get('name')}",
            "subtitle": res.get("law", ""), "extra": extra, "overdue": left is not None and left < 0,
            "limits": res.get("limits", []), "docs_label": L[4], "documents": res.get("documents", []),
            "ignore_label": L[5], "ignore": res.get("ignore", ""), "appeal": res.get("appeal", "")}


_PROFILE_L = {
    "en": dict(title="Total income tax", normal="Normal tax", surcharge="Surcharge (s.4AB)", sep="Profit on debt tax (s.7B)",
               final="Final tax", minimum="Minimum tax (extra)", super="Super tax (s.4C)",
               deducted="Tax already deducted", bal="Balance payable", refund="Refundable",
               pending="Balance: waiting for tax deducted", exact="Exact", cond="Conditional",
               why="Depends on the assumptions / missing items listed in the answer",
               left_out="Some income given is NOT included in this figure — the tax may be understated",
               salaried="salaried rates", non="non-salaried rates", aop="AOP rates"),
    "roman": dict(title="Kul income tax", normal="Normal tax", surcharge="Surcharge (s.4AB)", sep="Munafa par tax (s.7B)",
                  final="Final tax", minimum="Minimum tax (izafi)", super="Super tax (s.4C)",
                  deducted="Pehle se kata hua tax", bal="Baqi qabil-e-adaigi", refund="Wapsi (refund)",
                  pending="Baqi: kate hue tax ka intezar", exact="Pakka", cond="Mashroot",
                  why="Jawab mein likhe mafroozaat / ghair mojood maloomat par mabni",
                  left_out="Di gayi kuch income is figure mein shamil NAHI — tax kam dikh sakta hai",
                  salaried="salaried rates", non="non-salaried rates", aop="AOP rates"),
    "ur": dict(title="کل انکم ٹیکس", normal="نارمل ٹیکس", surcharge="سرچارج (4AB)", sep="منافع پر ٹیکس (7B)",
               final="حتمی ٹیکس", minimum="کم از کم ٹیکس (اضافی)", super="سپر ٹیکس (4C)",
               deducted="پہلے سے کٹا ہوا ٹیکس", bal="باقی قابلِ ادائیگی", refund="واپسی (ریفنڈ)",
               pending="باقی: کٹے ہوئے ٹیکس کا انتظار", exact="حتمی", cond="مشروط",
               why="جواب میں لکھے گئے مفروضوں اور نامکمل معلومات پر منحصر",
               left_out="دی گئی کچھ آمدنی اس رقم میں شامل نہیں — ٹیکس کم دکھ سکتا ہے",
               salaried="تنخواہ دار شرح", non="غیر تنخواہ دار شرح", aop="AOP شرح"),
}


def profile_card(name, args, res, lang="en"):
    """The whole-year tax from calculate_tax_profile: every component, the liability and the balance,
    all from the one calculator result (the answer must state the same total)."""
    if name != "calculate_tax_profile" or not isinstance(res, dict) or res.get("error"):
        return None
    r = res.get("result") or {}
    L = _PROFILE_L.get(lang, _PROFILE_L["en"])
    extra = [[L["normal"], _amount(r.get("normal_tax", 0))]]
    for key, lab in (("surcharge", "surcharge"), ("separate_block_tax", "sep"), ("final_tax", "final"),
                     ("minimum_tax_extra", "minimum"), ("super_tax", "super")):
        if r.get(key):
            extra.append([L[lab], _amount(r[key])])
    # only CONFIRMED deductions are shown as deducted; expected / unknown ones never are
    ded = r.get("confirmed_withholding")
    if ded is None:
        ded = (r.get("adjustable_credits") or 0) + (r.get("final_tax_settled") or 0)
    if ded:
        extra.append([L["deducted"], _amount(ded)])
    pay, ref = r.get("remaining_payable", r.get("balance_payable")), r.get("potential_refund", r.get("refundable"))
    if pay is None and ref is None:
        extra.append([L["pending"], "—"])
    elif ref:
        extra.append([L["refund"], _amount(ref)])
    else:
        extra.append([L["bal"], _amount(pay or 0)])
    cond = (r.get("liability_status") or r.get("status")) != "exact"
    left_out = bool(res.get("unrecognised_inputs"))
    own = income_label(r, lang, r.get("tax_year", ""))
    title, sub = own if own else (L["title"], r.get("tax_year", ""))
    return {"type": "calc", "tool": name, "title": title, "subtitle": sub,
            "label": L["title"], "amount": _amount(r.get("total_tax_liability")),
            "extra": extra, "conditional": cond,
            "nature": {"type": "conditional" if cond else "exact", "label": L["cond"] if cond else L["exact"],
                       "why": L["left_out"] if left_out else (L["why"] if cond else "")},
            "working": [str(w) for w in (res.get("working") or [])][:12],
            "law": [str(x) for x in (res.get("law") or []) if x][:8], "link": _profile_link(r)}


def _profile_link(r):
    """A site calculator that can actually redo this case: the single-income pages handle one slab income;
    anything mixed (or with exports / profit on debt) goes to the AI calculator, which takes the whole case."""
    from .tax_engine import LINKS
    simple = not (r.get("final_tax") or r.get("separate_block_tax") or r.get("super_tax"))
    kind = r.get("income_composition")
    if simple and kind in ("salary", "business", "aop"):
        return LINKS[kind]
    return LINKS["mixed"]


_DIGITS_UR = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _norm_num(t):
    return re.sub(r"(?<=\d)[,\u066c](?=\d)", "", str(t or ""))


def section_cited(ref, answer):
    """True when the answer cites the section / rule named in ref ("Section 61", "Rule 81B").
    Uses the citation reader (s.61, sections 9, 10 and 61, Rule 81B), so a bare number in the
    text ("2. Deductible allowance", "Rs 2 million") does not count. Other refs (schedules) pass."""
    m = re.match(r"^\s*(Section|Rule|Sec\.?)\s+(\d+[A-Z]{0,4})\b", str(ref or ""), re.I)
    if not m:
        return True
    from . import cite_check
    want = m.group(2).upper()
    return any(num == want for _b, num, _u, _l in cite_check.extract(answer or ""))


def consistent(cards, answer):
    """Keep a calculation card only when the answer states the same amount, so the card
    and the text never disagree; keep a law card only when the answer cites that section.
    (A tool run for a hypothetical the answer dropped gives no card.)"""
    numbers = set(re.findall(r"\d+", _norm_num(answer).translate(_DIGITS_UR)))
    from .ai_verify import _amounts                     # Batch 55: "about Rs 40 million" states 40000000 (Q33)
    numbers |= {str(v) for v in _amounts(answer)}
    out = []
    for c in cards:
        if c.get("type") == "calc":
            amt = str(c.get("amount") or "")
            if amt and amt != "0" and amt not in numbers:
                continue
            if any(str(x) not in numbers for x in c.get("check_amounts") or []):
                continue
        if c.get("type") == "law":
            if not section_cited(c.get("ref", ""), answer):
                continue
        out.append(c)
    return out


def build(calls, lang="en"):
    """calls = [(tool name, args, result)] in the order they ran. Returns a list of cards."""
    cards = [c for c in (notice_card(n, a, r, lang) for n, a, r in calls) if c][:1]
    prof = [c for c in (profile_card(n, a, r, lang) for n, a, r in calls) if c]
    cards += prof[-1:]                          # the last profile = the latest facts
    more, used = compare_cards(calls, lang)
    cards += more
    shown = {(c["title"], c["subtitle"], c["amount"]) for c in cards if c.get("type") == "calc"}
    for i, (name, args, res) in enumerate(calls):
        if i in used:
            continue
        c = calc_card(name, args, res, lang)
        key = c and (c["title"], c["subtitle"], c["amount"])
        if c and key not in shown:               # the same tool run twice gives one card
            shown.add(key)
            cards.append(c)
    seen = set()
    for name, args, res in calls:
        c = law_card(name, args, res)
        if c and c["ref"] not in seen:
            seen.add(c["ref"])
            cards.append(c)
    return cards[:5]


# ── follow-up questions ──────────────────────────────────────────────────────
_FOLLOW = {
    "notice_guide": {
        "en": ["How do I file an appeal if the order goes against me?", "Can I ask for more time to reply?"],
        "roman": ["Order khilaf aaye to appeal kaise karun?", "Jawab ke liye mazeed waqt maang sakta hoon?"],
        "ur": ["آرڈر خلاف آئے تو اپیل کیسے کروں؟", "کیا جواب کے لیے مزید وقت مانگ سکتا ہوں؟"]},
    "calculate_income_tax": {
        "en": ["How can I reduce my salary tax legally?", "What if I also have rental income?"],
        "roman": ["Salary tax legally kaise kam karun?", "Agar rent ki income bhi ho to?"],
        "ur": ["تنخواہ پر ٹیکس قانونی طور پر کیسے کم کروں؟", "اگر کرائے کی آمدنی بھی ہو تو؟"]},
    "calculate_income_tax:rental": {
        "en": ["How much tax will the withholding agent deduct from my rent under s.155?", "Can I deduct repairs from my rental income?"],
        "roman": ["Withholding agent s.155 me mere kiraye se kitna tax kaatega?", "Kiraye ki income se repair ka kharcha minus ho sakta hai?"],
        "ur": ["ودہولڈنگ ایجنٹ سیکشن 155 کے تحت میرے کرائے سے کتنا ٹیکس کاٹے گا؟", "کیا کرائے کی آمدنی سے مرمت کا خرچ منہا ہو سکتا ہے؟"]},
    "calculate_income_tax:business": {
        "en": ["When is advance tax under s.147 due?", "Which business expenses can I deduct?"],
        "roman": ["Advance tax (147) kab jama karna hai?", "Business ke kaunse kharche minus ho sakte hain?"],
        "ur": ["ایڈوانس ٹیکس (147) کب جمع کرنا ہے؟", "کاروبار کے کون سے اخراجات منہا ہو سکتے ہیں؟"]},
    "calculate_income_tax:pension": {
        "en": ["Is commuted (lump-sum) pension taxable?", "Do I still have to file a return?"],
        "roman": ["Commutation (lump-sum) pension par tax hai?", "Kya phir bhi return file karna zaroori hai?"],
        "ur": ["کیا کمیوٹیشن (یکمشت) پنشن پر ٹیکس ہے؟", "کیا پھر بھی ریٹرن فائل کرنا ضروری ہے؟"]},
    "calculate_cgt_property": {
        "en": ["How much advance tax (236C) will the seller pay?", "What if I am a non-filer?"],
        "roman": ["Seller ka 236C advance tax kitna hoga?", "Non-filer ho to kya farq padega?"],
        "ur": ["بیچنے والے کا 236C ایڈوانس ٹیکس کتنا ہوگا؟", "نان فائلر ہوں تو کیا فرق پڑے گا؟"]},
    "calculate_property_advance_tax": {
        "en": ["What is the FBR value of my property?", "How much capital gains tax on the sale?"],
        "roman": ["Meri property ki FBR value kitni hai?", "Bechne par capital gain tax kitna hoga?"],
        "ur": ["میری جائیداد کی ایف بی آر ویلیو کتنی ہے؟", "بیچنے پر کیپیٹل گین ٹیکس کتنا ہوگا؟"]},
    "calculate_vehicle_tax": {
        "en": ["What is the annual token tax for this car?", "Tax on transferring this car?", "How do I become a filer?"],
        "roman": ["Is gaari ka saalana token tax kitna hai?", "Gaari transfer karne par tax kitna hai?", "Filer kaise banun?"],
        "ur": ["اس گاڑی کا سالانہ ٹوکن ٹیکس کتنا ہے؟", "گاڑی ٹرانسفر کرنے پر ٹیکس کتنا ہے؟", "فائلر کیسے بنوں؟"]},
    "calculate_super_tax": {
        "en": ["What counts as income for super tax?", "When is advance tax under s.147 due?"],
        "roman": ["Super tax ke liye income me kya shamil hai?", "Advance tax (147) kab jama karna hai?"],
        "ur": ["سپر ٹیکس کے لیے آمدنی میں کیا شامل ہے؟", "ایڈوانس ٹیکس (147) کب جمع کرنا ہے؟"]},
    "calculate_advance_tax_147": {
        "en": ["What happens if I don't pay advance tax?", "Who is exempt from s.147?"],
        "roman": ["Advance tax na dun to kya hoga?", "147 kin logon par lagu nahi?"],
        "ur": ["ایڈوانس ٹیکس نہ دوں تو کیا ہوگا؟", "147 کن لوگوں پر لاگو نہیں؟"]},
    "calculate_cgt_securities": {
        "en": ["Is dividend tax final?", "How is CGT on mutual funds taxed?"],
        "roman": ["Dividend ka tax final hai?", "Mutual fund ke CGT ka kya hukam hai?"],
        "ur": ["کیا ڈیویڈنڈ کا ٹیکس فائنل ہے؟", "میوچل فنڈ کے کیپیٹل گین پر ٹیکس کیسے ہے؟"]},
    "find_wht_rates": {
        "en": ["Calculate it on my amount", "Is this tax final or adjustable?"],
        "roman": ["Meri raqam par calculate karein", "Ye tax final hai ya adjustable?"],
        "ur": ["میری رقم پر حساب لگائیں", "یہ ٹیکس فائنل ہے یا ایڈجسٹ ایبل؟"]},
    "get_law_section:182": {
        "en": ["How do I calculate my late-filing penalty?", "How do I get back on the ATL?"],
        "roman": ["Meri late filing penalty kitni banegi?", "ATL me wapas kaise aaun?"],
        "ur": ["میری لیٹ فائلنگ پینلٹی کتنی بنے گی؟", "اے ٹی ایل میں واپس کیسے آؤں؟"]},
    "check_atl": {
        "en": ["How do I become active on the ATL?", "What are the disadvantages of a non-filer?"],
        "roman": ["ATL me active kaise banun?", "Non-filer ke kya nuqsanat hain?"],
        "ur": ["اے ٹی ایل میں ایکٹو کیسے بنوں؟", "نان فائلر کے کیا نقصانات ہیں؟"]},
}
_GENERIC = {"en": ["Show me the calculation for my own figures", "Which section of the law covers this?"],
            "roman": ["Meri apni figures par hisaab lagayein", "Ye kis section me likha hai?"],
            "ur": ["میرے اپنے اعداد پر حساب لگائیں", "یہ قانون کی کس سیکشن میں ہے؟"]}

_SKIP_BY_ARGS = {   # suggestion index to drop when it repeats what was just calculated
    ("calculate_vehicle_tax", "token"): 0, ("calculate_vehicle_tax", "token_lump_sum"): 0,
    ("calculate_vehicle_tax", "transfer"): 1,
}


def _norm_q(t):
    return re.sub(r"[^\w]+", " ", str(t or "").lower()).strip()


def followups(calls, lang="en", asked=""):
    """Two follow-up questions in the user's language, never the one just asked."""
    key_lang = lang if lang in ("en", "roman", "ur") else "en"
    asked_n = _norm_q(asked)
    for name, args, res in calls:
        k = name
        if name == "get_law_section" and str((args or {}).get("number", "")).upper() in ("182", "182A"):
            k = "get_law_section:182"
        if name in ("calculate_income_tax", "calculate_tax_profile"):
            r = (res or {}).get("result") or {} if isinstance(res, dict) else {}
            # from what the calculator found (salary + business = mixed), not from the income_type argument
            it = r.get("income_composition") or str((args or {}).get("income_type", "")).lower()
            it = {"aop": "business", "mixed": "business"}.get(it, it)
            name = "calculate_income_tax"
            k = f"{name}:{it}" if f"{name}:{it}" in _FOLLOW else name
        if k in _FOLLOW and not (isinstance(res, dict) and res.get("error")):
            items = list(_FOLLOW[k][key_lang])
            skip = _SKIP_BY_ARGS.get((name, str((args or {}).get("kind", ""))))
            if skip is not None and skip < len(items):
                items.pop(skip)
            items = [q for q in items if _norm_q(q) != asked_n]
            if re.search(r"\b(?:rent|kiraya|kiraye|kirayah)\b|کرای", str(asked or ""), re.I):
                items = [q for q in items if not re.search(r"\brent\b|kiraye|کرائے", q, re.I)] or items
            return items[:2]
    return [q for q in _GENERIC[key_lang] if _norm_q(q) != asked_n] if calls else []
