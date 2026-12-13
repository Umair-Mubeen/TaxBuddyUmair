"""
Batch 25 — per-turn context for TaxBuddy Umair AI.

1. Today's date (Asia/Karachi) and the tax year it falls in, so deadlines and "how late" are stated
   from the real date, not hedged ("if the due date has passed ...").
2. Intent-to-provision map: informal questions ("fiverr se dollar", "bhai ne Dubai se paise bheje",
   "abbu ki pension", "plot bechna hai", "return ki last date") name no section, so the model used to
   answer from memory. Each intent lists the governing law to read first; the verifier flags an answer
   that skipped the required section (ai_verify, check "governing_law").

Provisions below were checked in law_texts/ito_2001.txt (ITO as amended by the Finance Act 2026).
"""
import re
from datetime import datetime, timedelta, timezone

PKT = timezone(timedelta(hours=5))

# name, trigger, sections that must be read (any one of them satisfies the intent), what to read
INTENTS = [
    ("freelancer / IT export",
     re.compile(r"fiverr|upwork|freelanc|payoneer|toptal|remote (?:job|client|work)|foreign client|"
                r"dollar\w* (?:aa|aat|mil)|export (?:of )?services?|it export|software export|\bpseb\b", re.I),
     [("ito", "154A")],
     "get_law_section ito 154A; get_law_schedule ito First Part III Division IVA (rates); "
     "get_law_schedule ito Tenth (rule 10(ca): no non-ATL increase for s.154A)"),
    ("foreign remittance",
     re.compile(r"remit\w*|roshan digital|(?:dubai|saudi|uae|qatar|oman|kuwait|bahrain|london|\buk\b|\busa\b|"
                r"america|canada|australia|abroad|bahar se|bahir se|bairon|overseas|foreign)"
                r".{0,60}(?:bhej|send|sent|transfer|paise|paisay|rupe|lakh|crore|million|dollar|riyal|dirham)|"
                r"(?:bhej|send|sent|transfer).{0,40}(?:dubai|saudi|uae|abroad|bahar se|overseas)", re.I),
     [("ito", "111")],
     "get_law_section ito 111 (sub-section (4): foreign remittance up to Rs 5 million a tax year, banking "
     "channel, encashed by a scheduled bank, bank certificate); get_law_section ito 39 (sub-section (3): turns on "
     "whether the SENDER holds an NTN — ask it before saying income or not)"),
    ("pension",
     re.compile(r"pension|pinshan|پنشن", re.I),
     [],
     "get_law_schedule ito First Part I Division I (pension rates); get_law_section ito 114 (who must file)"),
    ("property sale",
     re.compile(r"(?:plot|house|makan|makaan|ghar|flat|property|zameen|zamin|shop|dukan|پلاٹ|مکان).{0,50}"
                r"(?:bech|baich|sell|sale|sold|فروخت)|(?:bech|baich|sell|sold).{0,40}"
                r"(?:plot|house|makan|ghar|flat|property|zameen)", re.I),
     [("ito", "37"), ("ito", "236C")],
     "get_law_section ito 37 (sub-section (1A)); get_law_schedule ito First Part I Division VIII "
     "(rates by holding period / acquisition date); get_law_section ito 236C"),
    ("filing deadline / late return",
     re.compile(r"last date|due date|deadline|aakhri tareekh|akhri tareekh|aakhri din|late (?:file|filing|return)|"
                r"der se (?:file|jama)|return kab|kab tak (?:file|jama)", re.I),
     [("ito", "118"), ("ito", "182")],
     "get_law_section ito 118 (sub-section (3): due dates); get_law_section ito 182 (Table entry 1); "
     "get_law_section ito 182A"),
    ("salary",
     re.compile(r"salary|tankh|tankhw|تنخواہ", re.I),
     [],
     "calculate_income_tax or calculate_tax_profile (salaried rates, Division I clause (2)); "
     "get_law_section ito 149 if the employer deduction matters"),
]


def now_pkt(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(PKT)


def tax_year_of(d):
    """Tax year label for a date: 1 July 2026 – 30 June 2027 is '2026-27' (tax year 2027)."""
    start = d.year if d.month >= 7 else d.year - 1
    return f"{start}-{str(start + 1)[2:]}", start + 1


def today_line(now=None):
    d = now_pkt(now)
    label, ty = tax_year_of(d)
    return (f"[Today is {d:%A} {d.day} {d:%B %Y} (Pakistan time). Current tax year: {label} (tax year {ty}, "
            f"1 July {ty - 1} – 30 June {ty}); the last completed tax year is {ty - 1}. Work out deadlines and "
            f"days late from this date. Due dates come from s.118(3); if the Board extended a date and you have "
            f"not read that order, say so instead of assuming.]")


def intents(question):
    q = str(question or "")
    return [i for i in INTENTS if i[1].search(q)]


def intent_hint(question):
    found = intents(question)
    if not found:
        return ""
    reads = "; ".join(f"{name}: {what}" for name, _rx, _req, what in found)
    return (f"[Governing law to read before answering ({reads}). Base the answer on that text, "
            f"not on memory.]")


# ── Batch 27: facts the user changes in this message, and relative dates ─────────────────────
_ME = re.compile(r"\b(?:i|i'm|im|me|my|main|mein|mai|mera|meri|mere|mujhe|hum|hamara|hamari)\b", re.I)
_WHATIF = re.compile(r"\bwhat if\b|\bagar\b|\bsuppose\b|\bassume\b|\bfarz\b|\bhota to\b|\bho(?:n|on)? to\b|"
                     r"\bif (?:i|he|she|we) (?:were|was|am|is|are|had|become|lose)\b", re.I)
_NEG = r"(?:not|nahi|nahin|nai|na|no longer|without|cancel\w*|expired?|band|lost)"
_PSEB_NO = re.compile(rf"\b{_NEG}\b\W+(?:\w+\W+){{0,3}}pseb\b|\bpseb\b\W+(?:\w+\W+){{0,3}}{_NEG}\b", re.I)
_PSEB_YES = re.compile(r"\bpseb\W+(?:\w+\W+){0,2}(?:registered|certified|register)\b", re.I)
_ATL_NO = re.compile(r"non[- ]?filer|\bfiler\W+(?:\w+\W+)?(?:nahi|nahin|nai|not)\b|not (?:on|in) (?:the )?atl\b|"
                     r"\batl\W+(?:\w+\W+){0,2}(?:nahi|nahin|nai|not)\b|\b(?:off|removed from) (?:the )?atl\b", re.I)
_ATL_YES = re.compile(r"\bi am (?:a )?filer\b|\bfiler (?:hoon|hun|hu|hai|hain|ho gaya|ban gaya)\b|\bon the atl\b|"
                      r"\batl (?:mein|me|par|pe) (?:hoon|hun|hu|hai|aa gaya)\b", re.I)


# ── Batch 35: a worked example about someone else ("Ek salaried person ki salary Rs 2.8 million hai ...") ──
# "mein" also means "in", so it does not mark the user here
_ME_STRICT = re.compile(r"\b(?:i|i'm|im|me|my|main|mera|meri|mere|mujhe|hum|hamara|hamari|apni|apna|apne)\b", re.I)
_EXAMPLE = re.compile(r"\b(?:ek|a|an|one|koi)\s+(?:\w+\s+){0,2}?(?:person|individual|employee|taxpayer|shakhs|"
                      r"aadmi|company|aop|freelancer|exporter|businessman|manufacturer|retailer|pensioner|"
                      r"salaried|widow|non-resident|resident)\b", re.I)


def is_example(question):
    """True when the message sets out its own case about a third person and says nothing about the user."""
    q = str(question or "")
    return bool(_EXAMPLE.search(q)) and not _ME_STRICT.search(q)


def fact_changes(question):
    """({fact: value}, is_what_if) stated about the user in this message, e.g. "What if I am no longer
    registered with PSEB?" -> ({"pseb_registered": False}, True). Only first-person sentences count."""
    q = str(question or "")
    if not _ME.search(q):
        return {}, False
    out = {}
    if _PSEB_NO.search(q):
        out["pseb_registered"] = False
    elif _PSEB_YES.search(q):
        out["pseb_registered"] = True
    if _ATL_NO.search(q):
        out["on_atl"] = False
    elif _ATL_YES.search(q):
        out["on_atl"] = True
    return out, bool(out) and bool(_WHATIF.search(q))


_NUMW = {"ek": 1, "aik": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3, "chaar": 4, "char": 4, "four": 4,
         "paanch": 5, "panch": 5, "five": 5, "chhe": 6, "six": 6}
_REL = re.compile(r"\b(\d{1,2}|ek|aik|one|do|two|teen|three|chaar|char|four|paanch|panch|five|chhe|six)\s*"
                  r"(saal|sal|years?|yrs?|mahin\w*|months?)\s*(?:pehle|pahle|pehlay|ago|qabl)\b", re.I)


def relative_dates(question, now=None):
    """'2 saal pehle' -> 'about December 2024 (after 1 July 2024)', counted from today in Pakistan."""
    d = now_pkt(now)
    out = []
    for m in _REL.finditer(str(question or "")):
        n = int(m.group(1)) if m.group(1).isdigit() else _NUMW[m.group(1).lower()]
        months = n * 12 if m.group(2).lower().startswith(("s", "y")) else n
        y, mo = divmod(d.year * 12 + d.month - 1 - months, 12)
        when = datetime(y, mo + 1, 1)
        side = "after" if (y, mo + 1) > (2024, 7) else "before" if (y, mo + 1) < (2024, 7) else "around"
        out.append(f"'{m.group(0)}' = about {when:%B %Y} ({side} 1 July 2024)")
    return out


def change_hint(question):
    ch, whatif = fact_changes(question)
    if not ch:
        return ""
    vals = ", ".join(f"{k} = {str(v).lower()}" for k, v in ch.items())
    return (f"[The user's message changes: {vals}{' (a what-if)' if whatif else ''}. Recalculate with "
            f"calculate_tax_profile using these values{' and hypothetical=true' if whatif else ''}; never reuse "
            f"an earlier total.]")


# ── Batch 21 part 2: a past tax year named in the question ─────────────────────────────────────
_TY_NAMED = re.compile(r"(?:\btax\s*year|\bTY|\bsaal|\bsal)\s*[:\-]?\s*((?:19|20)\d{2}(?:\s*[-/]\s*\d{2,4})?)"
                       r"|\b((?:19|20)\d{2}\s*[-/]\s*(?:\d{2}|(?:19|20)\d{2}))\b", re.I)


def past_years(question, now=None):
    """Tax years before the current one named in the question, as '2019-2020' labels."""
    from .law_search import tax_year_end
    cur = tax_year_of(now_pkt(now))[1]
    out = []
    for m in _TY_NAMED.finditer(str(question or "")):
        ty = tax_year_end(m.group(1) or m.group(2))
        if ty and 1990 < ty < cur and f"{ty - 1}-{ty}" not in out:
            out.append(f"{ty - 1}-{ty}")
    return out


def past_year_hint(question, now=None):
    yrs = past_years(question, now)
    if not yrs:
        return ""
    return (f"[Past tax year asked: {', '.join(yrs)}. The law text is the current law (as amended by the Finance "
            f"Act, 2026). Read the provision with tax_year='{yrs[0]}' (get_law_section / get_law_schedule) and use "
            f"older_versions for that year; say which Finance Act changed the text. If no older version is found, "
            f"say so instead of giving today's rate as that year's rate.]")


def turn_suffix(question, lang_hint):
    """Text appended to the user's turn: reply language, today's date, governing law to read, facts the
    message changes and relative dates worked out from today."""
    rel = relative_dates(question)
    parts = [lang_hint, today_line(), intent_hint(question), change_hint(question), past_year_hint(question),
             ("[Relative dates: " + "; ".join(rel) + ". State this reading in the answer.]") if rel else ""]
    if "Roman Urdu" in (lang_hint or "") or "Urdu script" in (lang_hint or ""):
        # Batch 28: the language rule is repeated last — the law text read is English and pulled replies into it
        parts.append(lang_hint[:-2] + " — the whole answer, even though the law text is in English; keep section "
                     "numbers, amounts and quoted statutory words as they are.]")
    return "\n\n" + "\n".join(p for p in parts if p)


def missing_reads(question, calls):
    """Intents whose required sections were not read in this answer: [(intent, 's.111')]."""
    from . import cite_check
    tracker = cite_check.Tracker()
    for n, a, r in calls or []:
        try:
            tracker.add_tool(n, a, r)
        except Exception:
            pass
    out = []
    for name, _rx, req, _what in intents(question):
        if req and not any(tracker.is_read(b, s) for b, s in req):
            out.append((name, " / ".join(f"s.{s}" for _b, s in req)))
    return out
