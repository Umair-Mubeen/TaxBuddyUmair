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


def detect_lang(text):
    """'ur' (Urdu script), 'roman' (Roman Urdu) or 'en'."""
    t = str(text or "")
    letters = [c for c in t if c.isalpha()]
    if letters and sum(1 for c in letters if _URDU.match(c)) / len(letters) > 0.3:
        return "ur"
    words = re.findall(r"[a-z]+", t.lower())
    if not words:
        return "en"
    hits = sum(1 for w in words if w in _ROMAN)
    return "roman" if hits >= 2 or (len(words) <= 4 and hits >= 1) else "en"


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
}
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
    for k, lab in (("rate_percent", "Rate"), ("capital_gain", "Gain" if not ru else "Munafa")):
        if r.get(k) not in (None, ""):
            extra.append([lab, (f"{r[k]:g}%" if k == "rate_percent" else _amount(r[k]))])
    if r.get("due_date"):
        extra.append(["Due date" if not ru else "Aakhri tareekh", r["due_date"]])
    nature = result.get("tax_nature") or {}
    ntype = nature.get("type", "")
    sub = _subtitle(name, args)
    if name in ("calculate_property_advance_tax", "calculate_vehicle_tax", "calculate_cgt_property",
                "calculate_cgt_securities"):
        sub = (sub + " · " if sub else "") + (("Filer" if _atl(args) else "Non-filer"))
    return {
        "type": "calc", "tool": name,
        "title": title_ru if ru else title_en, "subtitle": sub,
        "label": lab_ru if ru else lab_en, "amount": head,
        "extra": [e for e in extra if e[1] not in (None, "")],
        "nature": {"type": ntype, "label": (_NATURE_RU.get(ntype, ntype.title()) if ru else ntype.title()),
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
                "rows": [["Filer (ATL)", filer["amount"], next((e[1] for e in filer["extra"] if e[0] == "Rate"), "")],
                         ["Non-filer", non["amount"], next((e[1] for e in non["extra"] if e[0] == "Rate"), "")]],
                "saving": non["amount"] - filer["amount"],
                "saving_label": "Filer banne se bachat" if ru else "Saving by filing",
                "law": sorted(set(filer["law"]) | set(non["law"]))[:5], "link": filer["link"],
            })
            used |= {i, j}
    return out, used


def law_card(name, args, result):
    if not isinstance(result, dict) or result.get("error"):
        return None
    text = re.sub(r"\s+", " ", str(result.get("text") or "")).strip()
    excerpt = text[:420] + ("…" if len(text) > 420 else "")
    if name == "get_law_section":
        ref = f"{result.get('unit', 'Section')} {result.get('section')}"
        title = result.get("title") or ""
    elif name == "get_law_schedule":
        ref, title = result.get("schedule") or "Schedule", ""
    else:
        return None
    return {"type": "law", "ref": ref, "title": title, "book": result.get("book"),
            "edition": result.get("edition"), "excerpt": excerpt}


def build(calls, lang="en"):
    """calls = [(tool name, args, result)] in the order they ran. Returns a list of cards."""
    cards, used = compare_cards(calls, lang)
    for i, (name, args, res) in enumerate(calls):
        if i in used:
            continue
        c = calc_card(name, args, res, lang)
        if c:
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
    "calculate_income_tax": {
        "en": ["How can I reduce my salary tax legally?", "What if I also have rental income?"],
        "roman": ["Salary tax legally kaise kam karun?", "Agar rent ki income bhi ho to?"]},
    "calculate_cgt_property": {
        "en": ["How much advance tax (236C) will the seller pay?", "What if I am a non-filer?"],
        "roman": ["Seller ka 236C advance tax kitna hoga?", "Non-filer ho to kya farq padega?"]},
    "calculate_property_advance_tax": {
        "en": ["What is the FBR value of my property?", "Is this tax adjustable or final?"],
        "roman": ["Meri property ki FBR value kitni hai?", "Ye tax adjust kaise hota hai?"]},
    "calculate_vehicle_tax": {
        "en": ["What is the annual token tax for this car?", "How do I become a filer?"],
        "roman": ["Is gaari ka saalana token tax kitna hai?", "Filer kaise banun?"]},
    "calculate_super_tax": {
        "en": ["What counts as income for super tax?", "When is advance tax under s.147 due?"],
        "roman": ["Super tax ke liye income me kya shamil hai?", "Advance tax (147) kab jama karna hai?"]},
    "calculate_advance_tax_147": {
        "en": ["What happens if I don't pay advance tax?", "Who is exempt from s.147?"],
        "roman": ["Advance tax na dun to kya hoga?", "147 kin logon par lagu nahi?"]},
    "calculate_cgt_securities": {
        "en": ["Is dividend tax final?", "How is CGT on mutual funds taxed?"],
        "roman": ["Dividend ka tax final hai?", "Mutual fund ke CGT ka kya hukam hai?"]},
    "find_wht_rates": {
        "en": ["Calculate it on my amount", "Is this tax final or adjustable?"],
        "roman": ["Meri raqam par calculate karein", "Ye tax final hai ya adjustable?"]},
    "get_law_section:182": {
        "en": ["How do I calculate my late-filing penalty?", "How do I get back on the ATL?"],
        "roman": ["Meri late filing penalty kitni banegi?", "ATL me wapas kaise aaun?"]},
    "check_atl": {
        "en": ["How do I become active on the ATL?", "What are the disadvantages of a non-filer?"],
        "roman": ["ATL me active kaise banun?", "Non-filer ke kya nuqsanat hain?"]},
}
_GENERIC = {"en": ["Show me the calculation for my own figures", "Which section of the law covers this?"],
            "roman": ["Meri apni figures par hisaab lagayein", "Ye kis section me likha hai?"]}


def followups(calls, lang="en"):
    key_lang = "en" if lang == "en" else "roman"
    for name, args, res in calls:
        k = name
        if name == "get_law_section" and str((args or {}).get("number", "")).upper() in ("182", "182A"):
            k = "get_law_section:182"
        if k in _FOLLOW and not (isinstance(res, dict) and res.get("error")):
            return _FOLLOW[k][key_lang]
    return _GENERIC[key_lang] if calls else []
