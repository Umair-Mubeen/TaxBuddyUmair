"""
TaxBuddyApp/ai_notice.py — Phase 8: FBR notice helper for TaxBuddy Umair AI.

Tool `notice_guide` — for a notice under the ITO or STA it returns:
  what the notice means, the time limits written in the law, what happens if it
  is ignored (with the s.182 / s.33 entry to read), documents to collect,
  points for the reply, where to appeal, and — when dates are given — how many
  days are left. Every time limit here was checked against the amended text
  (ITO / STA as amended by the Finance Act 2026); the agent still reads the
  section with get_law_section before citing it.

The answer then ends with a reply draft in a ```reply block, which the chat shows
as a card with Copy and Download (Word) buttons.
"""
import re
from datetime import date, datetime, timedelta

# law, section -> facts. "read" = sections the agent must read before citing.
NOTICES = {
    ("ito", "114(4)"): dict(
        name="Notice to file a return of income",
        meaning="The Commissioner thinks you had to file a return for the year(s) named in the notice but did not.",
        limits=["File within 30 days from service of the notice, or the longer / shorter period written in the "
                "notice or allowed by the Commissioner (s.114(4)).",
                "The notice can cover the last 5 completed tax years; the last 10 if no return was filed for any of "
                "the last 5 (s.114(5))."],
        ignore="Penalty under s.182 Table entry 1 (late / no return) and a best-judgment assessment under "
               "s.121(1)(ab).",
        documents=["Salary certificate / income details for the year", "Bank statements and profit certificates",
                   "Withholding tax certificates (bank, utility, vehicle, property)", "Wealth statement figures"],
        reply=["File the return (and wealth statement) on IRIS and send the acknowledgement with the reply",
               "Or explain why no return was required (s.114(1) does not apply), with evidence",
               "If more time is needed, ask in writing for an extension before the date in the notice"],
        appeal="An assessment made after this (s.121 / s.122) can be appealed under s.127 within 30 days.",
        read=[("ito", "114"), ("ito", "121")]),
    ("ito", "116"): dict(
        name="Notice to file a wealth statement",
        meaning="The Commissioner asks for your assets, liabilities and expenses (wealth statement) and the "
                "reconciliation of wealth.",
        limits=["File on the date specified in the notice (s.116(1))."],
        ignore="Penalty under s.182 Table entry 1AA and a best-judgment assessment under s.121(1)(c).",
        documents=["List of assets with cost and date (property, vehicles, bank balances, shares, cash)",
                   "Liabilities (loans) with evidence", "Household / personal expenses",
                   "Sources of any increase in wealth (income, gifts with evidence, inheritance, loans)"],
        reply=["File the wealth statement and reconciliation on IRIS",
               "Explain any increase in wealth from declared sources with documents"],
        appeal="Any assessment that follows can be appealed under s.127 within 30 days.",
        read=[("ito", "116"), ("ito", "121")]),
    ("ito", "120(3)"): dict(
        name="Notice of deficiencies in the return (incomplete return)",
        meaning="Your return is treated as incomplete; the notice lists what is missing.",
        limits=["Provide the information by the date specified in the notice (s.120(3)).",
                "If you fully comply by that date, the return counts as complete from the day it was filed "
                "(s.120(5)).",
                "No such notice can be issued after 180 days from the end of the financial year in which the "
                "return was filed (s.120(6))."],
        ignore="If you do not fully comply by the due date the return is treated as invalid, as if never filed "
               "(s.120(4)).",
        documents=["Each document or statement named in the notice", "Revised wealth statement if asked"],
        reply=["Answer every deficiency point by point", "Attach the missing documents; file a revised return "
               "under s.114(6) if figures change"],
        appeal="",
        read=[("ito", "120")]),
    ("ito", "122(9)"): dict(
        name="Show cause notice before amending an assessment",
        meaning="The Commissioner proposes to amend your deemed / earlier assessment (s.122) and asks why it "
                "should not be done.",
        limits=["You must be given an opportunity of being heard before any amendment (s.122(9)).",
                "The amended order must be made within 1 year of the show cause notice, extendable by the "
                "Commissioner by at most 90 days with written reasons; periods of stay, ADR, agreed assessment "
                "(s.122D) and taxpayer adjournments up to 60 days are excluded (provisos to s.122(9)).",
                "An assessment can be amended within 5 years from the end of the financial year in which it was "
                "issued (s.122(2))."],
        ignore="The amendment is made on the information the department has, usually with a tax demand.",
        documents=["The return and wealth statement for the year", "Books / bank statements behind each item "
                   "questioned", "Evidence for every addition proposed (invoices, agreements, certificates)"],
        reply=["Check the time limit first: was the notice issued within 5 years (s.122(2))? Is there 'definite "
               "information' or an audit as s.122(5) requires?",
               "Reply to every proposed addition separately, with evidence",
               "Ask for a personal hearing; ask for adjournment in writing if documents need time"],
        appeal="Against the amended order: appeal to the Commissioner (Appeals) under s.127 within 30 days of "
               "service of the demand notice.",
        read=[("ito", "122"), ("ito", "127")]),
    ("ito", "111"): dict(
        name="Notice to explain unexplained income or assets",
        meaning="An amount credited, an investment / asset, an expense, or concealed income has not been "
                "explained; you are asked to explain its nature and source.",
        limits=["Reply by the date given in the notice."],
        ignore="If the explanation is not satisfactory, the amount is added to your taxable income (s.111(1)) in "
               "the year set by s.111(2).",
        documents=["Source of funds: bank statements, sale deeds, gift deeds with donor's evidence, loan "
                   "agreements, inheritance papers", "Foreign remittance certificates (s.111(4))",
                   "Returns / wealth statements showing the asset"],
        reply=["Explain the nature and source of each item with documents",
               "Where foreign remittance is the source, attach the bank certificate (s.111(4): up to Rs 5 million "
               "a year through banking channels)"],
        appeal="Any amended order can be appealed under s.127 within 30 days.",
        read=[("ito", "111")]),
    ("ito", "176"): dict(
        name="Notice to furnish information or attend",
        meaning="The Commissioner asks for information or documents, or for you to attend and be examined.",
        limits=["Comply by the time and place written in the notice (s.176(1))."],
        ignore="Penalty under s.182 Table entry 9 (first and later defaults).",
        documents=["Exactly the information or records named in the notice"],
        reply=["Give the information asked, nothing beyond it", "If it is not available, say so with reasons and "
               "ask for time"],
        appeal="",
        read=[("ito", "176")]),
    ("ito", "177"): dict(
        name="Audit notice (records and documents called)",
        meaning="Your income tax affairs were selected for audit; records are called.",
        limits=["The Commissioner must record reasons and communicate them to you.",
                "Records cannot be called after 6 years from the end of the tax year (s.177(1) provisos)."],
        ignore="Penalty under s.182 Table entry 8 for not producing records (first, second, third notice) and "
               "best-judgment assessment (s.121(1)(d)).",
        documents=["Books of account and records kept under s.174 (kept for 6 years, s.174(3))",
                   "Bank statements, invoices, withholding certificates"],
        reply=["Check that reasons were communicated and the year is within 6 years",
               "Produce the records listed; keep a signed list of what was handed over"],
        appeal="The amended assessment after audit can be appealed under s.127 within 30 days.",
        read=[("ito", "177"), ("ito", "174")]),
    ("ito", "161"): dict(
        name="Show cause for withholding tax default",
        meaning="You were required to deduct / collect tax and the department says you did not deduct it, or "
                "did not deposit it.",
        limits=["You must be given an opportunity of being heard before an order (s.161(1A))."],
        ignore="You become personally liable for the tax (s.161(1)), plus default surcharge (s.205) and penalty "
               "(s.182).",
        documents=["Payment vouchers and the tax deducted on each", "CPR / challans of deposit",
                   "Exemption or reduced-rate certificates of payees", "Withholding statements filed (s.165)"],
        reply=["Reconcile the department's list with your records item by item",
               "Show deposit (CPR) for tax deducted; exemption certificates where no tax was deducted",
               "If tax was later paid by the payee, say so (s.161(1B) — default surcharge still applies)"],
        appeal="Order under s.161 can be appealed under s.127 within 30 days.",
        read=[("ito", "161"), ("ito", "205")]),
    ("ito", "182"): dict(
        name="Show cause for penalty",
        meaning="The department proposes a penalty for an offence listed in the s.182 Table.",
        limits=["You are entitled to be heard; check the entry of the Table the notice relies on."],
        ignore="The penalty order is passed as proposed.",
        documents=["Proof of compliance (late return acknowledgement, statements filed, records produced)",
                   "Reasons for delay (illness, system issues) with evidence"],
        reply=["Show reasonable cause; ask that the penalty be dropped or reduced",
               "Point out reductions written in the entry (e.g. return filed within 1-3 months of the due date)"],
        appeal="Penalty order can be appealed under s.127 within 30 days.",
        read=[("ito", "182")]),
    ("ito", "137"): dict(
        name="Notice of demand (tax payable)",
        meaning="An order created tax payable; this notice asks you to pay it.",
        limits=["Pay within 30 days from the date of service of the notice (s.137(2))."],
        ignore="Recovery proceedings (s.138, s.140) and default surcharge (s.205).",
        documents=["The order that created the demand", "Proof of payments / adjustments already made"],
        reply=["If you disagree, file an appeal under s.127 within 30 days and ask the Commissioner (Appeals) "
               "for stay of recovery (s.128(1A): up to 30 days, plus a further 30 days under s.128(1AA))",
               "If there is a mistake apparent from the record, apply for rectification (s.221)"],
        appeal="Appeal under s.127 within 30 days of service of the demand notice.",
        read=[("ito", "137"), ("ito", "127"), ("ito", "128")]),
    ("ito", "138"): dict(
        name="Recovery notice",
        meaning="Tax due has not been paid; the Commissioner gives a final time before recovery.",
        limits=["Pay within the time written in the notice (s.138(1))."],
        ignore="Attachment and sale of property, receiver, arrest (s.138(2)), recovery from your bank or debtors "
               "(s.140).",
        documents=["Payment proof, or stay order from the appellate forum"],
        reply=["Pay, or submit the stay order / proof that the demand is not final"],
        appeal="",
        read=[("ito", "138"), ("ito", "140")]),
    ("ito", "221"): dict(
        name="Rectification of a mistake in an order",
        meaning="An order has a mistake apparent from the record (calculation, credit not given, etc.).",
        limits=["No rectification order after 5 years from the date of the order (s.221(4)).",
                "If you point out a mistake and no order is made before the end of the next financial year, it is "
                "treated as rectified (s.221(3))."],
        ignore="",
        documents=["The order", "Evidence of the mistake (CPRs, certificates, the return)"],
        reply=["Apply in writing, pointing to the exact mistake and the correct figure"],
        appeal="",
        read=[("ito", "221")]),
    ("ito", "170"): dict(
        name="Refund application / refund order",
        meaning="Refund of excess tax paid.",
        limits=["The Commissioner must pass an order within 60 days of the refund application, after a hearing "
                "(s.170(4))."],
        ignore="If no order is passed in time, you can appeal (s.170(5)).",
        documents=["Return showing refund", "CPRs / withholding certificates for every credit claimed"],
        reply=["Give the evidence of each tax credit; ask for the order within 60 days"],
        appeal="Appeal under s.127 against the order, or its absence after 60 days (s.170(5)).",
        read=[("ito", "170")]),
    ("sta", "11E"): dict(
        name="Sales tax show cause (tax short paid / input tax / refund)",
        meaning="The officer says sales tax was not paid or short paid, input tax or refund was not admissible, "
                "or refund was not due.",
        limits=["An order can be passed only after a show cause notice (s.11E(1))."],
        ignore="Order to recover the tax with penalty (s.33) and default surcharge (s.34).",
        documents=["Sales tax returns and annexures", "Purchase invoices and proof of payment through banking "
                   "channel", "Supplier's registration / active status at the time", "Ledgers and stock records"],
        reply=["Answer each item of the show cause with invoices and payment proof",
               "Input tax can be disallowed if invoices / records are not produced (s.11E(2)) — attach them"],
        appeal="Appeal to the Commissioner Inland Revenue (Appeals) under s.45B within 30 days of receiving the "
               "order.",
        read=[("sta", "11E"), ("sta", "45B")]),
    ("sta", "25"): dict(
        name="Sales tax audit notice",
        meaning="Your sales tax affairs were selected for audit.",
        limits=["The Commissioner records reasons and communicates them in the notice (s.25(1)-(2))."],
        ignore="Assessment of tax with penalty and default surcharge after the audit (s.11E, s.33, s.34).",
        documents=["Sales tax returns, invoices, ledgers, stock records, bank statements"],
        reply=["Check the reasons were given; produce the records called; keep a list of what was handed over"],
        appeal="An order after audit can be appealed under s.45B within 30 days.",
        read=[("sta", "25")]),
}

_ALIASES = {"114": "114(4)", "120": "120(3)", "122": "122(9)", "122(5a)": "122(9)", "11": "11E", "36": "11E"}


def _key(law, section):
    law = "sta" if str(law).lower() in ("sta", "sales tax", "sales_tax") else "ito"
    s = re.sub(r"\s+", "", str(section or "")).lower().replace("section", "").replace("s.", "")
    s = _ALIASES.get(s, s).lower()
    for (lw, sec) in NOTICES:
        if lw == law and sec.lower() == s:
            return (lw, sec)
    base = re.match(r"\d+[a-z]*", s)
    for (lw, sec) in NOTICES:
        if lw == law and base and re.match(r"\d+[a-z]*", sec.lower()).group(0) == base.group(0):
            return (lw, sec)
    return None


def _date(s):
    if not s:
        return None
    s = str(s).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d %B %Y", "%d %b %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def notice_guide(law="ito", section="", compliance_date="", service_date="", today=None):
    """Facts for a notice + days left. Dates as YYYY-MM-DD or DD-MM-YYYY."""
    k = _key(law, section)
    if not k:
        return {"error": f"No guide for {law} section {section}. Read the section with get_law_section instead.",
                "known": [f"{lw.upper()} {sec}" for lw, sec in NOTICES]}
    n = NOTICES[k]
    today = today or date.today()
    out = {"law": "Income Tax Ordinance 2001" if k[0] == "ito" else "Sales Tax Act 1990",
           "section": k[1], **{f: n[f] for f in ("name", "meaning", "limits", "ignore", "documents", "reply",
                                                  "appeal")},
           "read_first": [f"{b} {s}" for b, s in n["read"]],
           "today": today.isoformat()}
    cd, sd = _date(compliance_date), _date(service_date)
    dates = {}
    if cd:
        left = (cd - today).days
        dates["compliance_date"] = cd.isoformat()
        dates["days_left"] = left
        dates["status"] = ("date has passed — reply at once and ask for condonation / extension in writing"
                           if left < 0 else "due today" if left == 0 else f"{left} days left")
    if sd:
        dates["served_on"] = sd.isoformat()
        if k in (("ito", "114(4)"), ("ito", "137")):
            due = sd + timedelta(days=30)
            dates["30_days_from_service"] = due.isoformat()
            dates.setdefault("days_left", (due - today).days)
        if k == ("ito", "122(9)"):
            dates["order_due_by"] = (sd + timedelta(days=365)).isoformat() + " (1 year of the notice; +90 days max)"
    if compliance_date and not cd or service_date and not sd:
        dates["note"] = "A date could not be read; give it as DD-MM-YYYY."
    if dates:
        out["dates"] = dates
    return out


SCHEMA = {
    "name": "notice_guide",
    "description": "Guide for an FBR notice the user received (or attached): meaning, time limits from the law, "
                   "consequences, documents to collect, reply points, appeal route, and days left. Call it for any "
                   "notice / show cause / demand / audit question, then read the sections in read_first. "
                   "ITO: 114(4), 116, 120(3), 122(9), 111, 176, 177, 161, 182, 137, 138, 221, 170. STA: 11E, 25.",
    "input_schema": {"type": "object", "properties": {
        "law": {"type": "string", "enum": ["ito", "sta"]},
        "section": {"type": "string", "description": "e.g. 114(4), 122(9), 177, 11E"},
        "compliance_date": {"type": "string", "description": "Date to comply / hearing date written in the notice (DD-MM-YYYY)"},
        "service_date": {"type": "string", "description": "Date the notice was received / served (DD-MM-YYYY)"}},
        "required": ["section"]},
}
