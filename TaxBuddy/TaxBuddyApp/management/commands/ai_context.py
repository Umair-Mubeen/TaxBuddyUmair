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
     "channel, encashed by a scheduled bank, bank certificate); get_law_section ito 39 (sub-section (3))"),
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


def turn_suffix(question, lang_hint):
    """Text appended to the user's turn: reply language, today's date, governing law to read."""
    parts = [lang_hint, today_line(), intent_hint(question)]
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
