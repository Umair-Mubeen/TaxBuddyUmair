"""
TaxBuddyApp/st_engine.py — sales tax arithmetic done by code, not by the language model.

Input tax adjustment for one tax period (Sales Tax Act 1990 as amended by the Finance Act 2026,
law_texts/sta_1990.txt):

  s.8B(1)  input tax may not be adjusted "in excess of ninety per cent of the output tax for that tax
           period"; first proviso: the restriction "shall not apply in case of fixed assets or Capital
           goods"; the Board may exclude persons, or raise / lower the limit (provisos), and s.8B(4)
           lets it prescribe other limits.
  s.8B(2)-(3) input not allowed under (1) may be adjusted or refunded on a YEARLY basis in the second
           month after the financial year: audited companies with an auditor's certificate of value
           addition below the limit; others only on Board conditions.
  s.8B(4A) locally manufactured EVs at the reduced Eighth Schedule rate: input limited to output tax,
           no refund or carry forward of the excess.
  s.8B(6)  Tier-1 retailer not integrated: adjustable input for the period reduced by 60%.
  s.10(1)  excess input over output from zero-rated supplies / exports is refunded; first proviso:
           excess input "against supplies other than zero-rated or exports ... may be carried forward
           to the next tax period, along with the input tax as is not adjustable in terms of sub-section
           (1) of section 8B, and shall be treated as input tax for that period".
  s.7, s.8, s.73 decide whether input is admissible at all — this calculator starts from input the
           user says is otherwise admissible ("eligible input").

Order used: the 90% limit applies to the input other than fixed assets / capital goods; fixed-asset
input is added in full; the total admissible is then set off against output tax, never beyond it.
"""
import re
from datetime import date

from . import company_tax as _C, tax_engine as E

LAW = ["s.8B(1) and provisos, Sales Tax Act 1990", "s.8B(2)-(3)", "s.10(1) and first proviso", "s.7, s.8, s.73"]


def input_tax_adjustment(output_tax, eligible_input_tax, fixed_asset_input=0, limit_percent=90,
                         excluded_from_8B=False, zero_rated_or_export=False, ev_reduced_rate=False,
                         tier1_not_integrated=False):
    out = E._num(output_tax, "Output tax")
    inp = E._num(eligible_input_tax, "Eligible input tax")
    fa = fa_in = E._num(fixed_asset_input or 0, "Fixed asset input")
    if fa > inp:
        raise E.EngineError("Fixed asset input cannot be more than the total eligible input tax.")
    lim = float(E._num(limit_percent, "Limit percent"))
    working, notes = [], []
    other = inp - fa
    working.append(f"Other input (not fixed assets) = {E._rs(inp)} − {E._rs(fa)} = {E._rs(other)}")

    if tier1_not_integrated:
        cut = E.rupees(inp * 0.60)
        working.append(f"s.8B(6) Tier-1 retailer not integrated: adjustable input reduced by 60% ({E._rs(cut)})")
        fa = E.rupees(fa * 0.40)
        other = E.rupees(other * 0.40)

    if excluded_from_8B:
        cap = other
        working.append("Excluded from s.8B(1) by Board notification: no 90% limit")
    else:
        cap = E.rupees(out * lim / 100)
        working.append(f"Statutory limit s.8B(1) = {lim:g}% × output {E._rs(out)} = {E._rs(cap)} "
                       "(fixed assets / capital goods outside it, first proviso)")
    other_allowed = min(other, cap)
    restricted = other - other_allowed
    if restricted:
        working.append(f"Restricted input = {E._rs(other)} − {E._rs(cap)} = {E._rs(restricted)}")
    admissible = other_allowed + fa
    working.append(f"Admissible input before the output limit = {E._rs(other_allowed)} + fixed assets {E._rs(fa)} "
                   f"= {E._rs(admissible)}")
    actual = min(admissible, out)
    excess = admissible - actual
    payable = out - actual
    working.append(f"Input actually adjusted = lower of {E._rs(admissible)} and output {E._rs(out)} = {E._rs(actual)}")
    working.append(f"Sales tax payable = {E._rs(out)} − {E._rs(actual)} = {E._rs(payable)}")
    lost = (inp - (fa + other)) if tier1_not_integrated else 0      # input lost under s.8B(6)
    unadjusted = restricted + excess
    if excess:
        working.append(f"Excess admissible input = {E._rs(admissible)} − {E._rs(actual)} = {E._rs(excess)}")
    working.append(f"Total unadjusted input = restricted {E._rs(restricted)} + excess {E._rs(excess)} = "
                   f"{E._rs(unadjusted)}")

    # invariants: the maths must close; if not, return an error instead of an answer
    if not (actual <= out and payable >= 0 and unadjusted == restricted + excess
            and abs(unadjusted - (inp - lost - actual)) < 1):
        raise E.EngineError("Input tax calculation did not balance — please check the figures.")

    if ev_reduced_rate:
        carry, refund = "No: s.8B(4A) — EV at the reduced rate: no refund or carry forward of excess input", "No"
        notes.append("s.8B(4A): input limited to output tax for locally manufactured EVs at the reduced rate")
    else:
        carry = ("Yes: s.10(1) first proviso — the excess input and the input not adjustable under s.8B(1) "
                 "are carried forward to the next tax period and treated as input tax of that period "
                 "(still subject to the s.8B limit there)") if unadjusted else "Nothing to carry forward"
        refund = ("Excess from zero-rated supplies / exports: refundable under s.10(1) (Board procedure). "
                  if zero_rated_or_export and excess else "No refund of the excess for supplies other than "
                  "zero-rated / exports (s.10(1)): carried forward. ")
        if restricted:
            refund += ("Restricted input (s.8B(1)): adjustable or refundable only on a yearly basis in the "
                       "second month after the financial year (s.8B(3)) — audited company with an auditor's "
                       "certificate of value addition below the limit, or other persons on Board conditions "
                       "(s.8B(2)).")
    if lim != 90:
        notes.append(f"Limit {lim:g}% used: the Board may raise or lower the 90% limit by notification "
                     "(provisos to s.8B(1), s.8B(4)) — confirm the notification.")
    notes.append("Starts from input the user says is admissible: s.7 (invoice in the buyer's name and "
                 "registration number), s.8 (inadmissible input) and s.73 (payments above Rs 50,000 through "
                 "banking channel) must already be met.")
    return {"result": {"output_tax": E.rupees(out), "eligible_input": E.rupees(inp),
                       "fixed_asset_input": E.rupees(fa_in),
                       "other_input": E.rupees(inp - fa_in), "input_lost_s8B6": E.rupees(lost),
                       "statutory_limit_percent": lim, "statutory_adjustment_limit": E.rupees(cap),
                       "admissible_input": E.rupees(admissible), "actual_adjustment": E.rupees(actual),
                       "restricted_input": E.rupees(restricted), "excess_admissible_input": E.rupees(excess),
                       "total_unadjusted_input": E.rupees(unadjusted), "payable_sales_tax": E.rupees(payable),
                       "carry_forward": carry, "refund": refund},
            "working": working, "law": LAW, "notes": notes,
            "tax_nature": {"type": "sales tax", "why": "Output tax less admissible input tax for the tax period."}}


SCHEMA = {
    "name": "calculate_input_tax_adjustment",
    "description": "Sales Tax Act s.8B / s.10: input tax adjustment for one tax period — 90% limit on input other "
                   "than fixed assets / capital goods, set-off against output, payable tax, restricted and excess "
                   "input, carry forward and refund. Use it for every s.8B question; never do this arithmetic "
                   "yourself.",
    "input_schema": {"type": "object", "properties": {
        "output_tax": {"type": "number"},
        "eligible_input_tax": {"type": "number", "description": "total admissible input incl. fixed assets"},
        "fixed_asset_input": {"type": "number", "description": "input on fixed assets / capital goods"},
        "limit_percent": {"type": "number", "description": "90 unless a Board notification changes it"},
        "excluded_from_8B": {"type": "boolean"},
        "zero_rated_or_export": {"type": "boolean", "description": "excess arises from zero-rated supplies / exports"},
        "ev_reduced_rate": {"type": "boolean"},
        "tier1_not_integrated": {"type": "boolean"}},
        "required": ["output_tax", "eligible_input_tax"]},
}



# ═════════════════════ Batch 37: s.3 tax on a supply, s.33 penalties, s.34 default surcharge ═════════════════════
# Read from law_texts/sta_1990.txt (STA 1990 as amended up to 30 June 2026):
#   s.3(1)   sales tax "at the rate of eighteen per cent of the value of" taxable supplies and imports.
#   s.3(1A)  supplies to "a person who has not obtained registration number or he is not an active taxpayer":
#            "further tax at the rate of four percent of the value in addition to the rate" — subject to s.8(6)
#            and to notifications that exclude supplies from further tax.
#   s.2(46)  value of supply = consideration "excluding the amount of tax" (Third Schedule: retail price).
#   s.33     Table — each penalty is a fixed sum or a percentage of "the amount of tax involved, whichever is
#            higher"; serial 1 and 5 provisos (per-day penalty within ten days); serial 5 second proviso (no
#            penalty for a first miscalculation in the year); serial 21: a repeated offence pays twice.
#   s.34(1)(a) default surcharge "twelve percent per annum or KIBOR plus three percent per annum, whichever is
#            higher"; s.34(1)(c) tax fraud: "two per cent per month ... till such time the entire liability ...
#            is paid"; s.34(2)(a) inadmissible credit / refund: from the date of adjustment / receipt;
#            s.34(2)(b) non-payment: "from the 16th day of a month (following the due date of the tax period
#            to which the default relates) to the day preceding the date on which the tax due is actually paid".
#            Explanation: tax due does not include penalty.
# Readings recorded: s.34(2)(b) is read as the 16th of the month after the tax period (tax for a period is paid
# by the 15th of the next month) — the user can give the start date instead; "per annum" on a 365-day year;
# "per month" pro rata by days (12/365), with the whole-month figure shown beside it.
STANDARD_RATE = 18.0          # s.3(1)
FURTHER_TAX_RATE = 4.0        # s.3(1A)


def sales_tax_on_supply(value, rate_percent=STANDARD_RATE, buyer_registered_active=True, value_includes_tax=False,
                        further_tax_excluded=False):
    amt = E._num(value, "Value")
    rate = float(E._num(rate_percent, "Rate"))
    if rate > 100:
        raise E.EngineError("Rate must be a percentage, e.g. 18.")
    further = 0.0 if (buyer_registered_active or further_tax_excluded or rate == 0) else FURTHER_TAX_RATE
    working, notes = [], []
    law = ["s.3(1)", "s.2(46)"] + (["s.3(1A)"] if not buyer_registered_active else [])
    if value_includes_tax:
        base = amt / (1 + (rate + further) / 100)
        working.append(f"Value excluding tax (s.2(46)): {E._rs(amt)} ÷ {1 + (rate + further) / 100:g} = {E._rs(base)}")
    else:
        base = amt
    tax = E.rupees(base * rate / 100)
    ftax = E.rupees(base * further / 100)
    working.append(f"Sales tax: {E._rs(base)} × {rate:g}% = {E._rs(tax)}")
    if further:
        working.append(f"Further tax s.3(1A) (buyer not registered / not an active taxpayer): "
                       f"{E._rs(base)} × {further:g}% = {E._rs(ftax)}")
    elif not buyer_registered_active:
        notes.append("No further tax: " + ("the rate is 0%." if rate == 0 else
                                          "a notification excludes this supply from further tax (s.3(1A) proviso)."))
    if rate != STANDARD_RATE:
        notes.append(f"{rate:g}% is not the s.3(1) standard rate of 18%: it must come from the Schedule / "
                     "notification that applies to the goods (e.g. Eighth Schedule, Third Schedule retail price).")
    notes.append("Third Schedule goods: tax is charged on the printed retail price (s.3(2)(a)), so pass the "
                 "retail price as the value.")
    return E._out({"value_excluding_tax": E.rupees(base), "rate_percent": rate, "sales_tax": tax,
                   "further_tax_percent": further, "further_tax": ftax, "total_tax": tax + ftax,
                   "invoice_total": E.rupees(base) + tax + ftax},
                  working, law, {"type": "sales tax", "why": "Charged on the value of a taxable supply (s.3)."},
                  notes, "sales_tax")


# serial -> (offence, fixed Rs, percent of tax involved or None, sections of the Act)
PENALTIES = {
    "1": ("Return not furnished by the due date", 50_000, None, "26"),
    "2": ("Invoice not issued when required", 25_000, 5, "23"),
    "3": ("Unauthorised invoice showing an amount of tax", 50_000, 10, "3, 7 and 23"),
    "4": ("Changes of a material nature in registration not notified", 5_000, None, "14"),
    "5": ("Tax due not deposited in the time or manner laid down", 50_000, 5, "3, 6, 7 and 48"),
    "6": ("Erroneous calculation repeated in the return during a year (less tax paid)", 5_000, 3, "7 and 26"),
    "7": ("No application for registration before making taxable supplies", 50_000, 5, "14"),
    "8": ("Records required under the Act / rules not maintained", 50_000, 5, "22 and 24"),
    "10": ("Information required by the Board under s.26(5) not furnished", 10_000, None, "26"),
    "12": ("Access to premises / records denied or obstructed", 25_000, 100, "25, 38, 38A and 40B"),
    "14": ("Embargo on removal of goods violated", 25_000, 10, "48"),
    "15": ("Authorised officer obstructed", 25_000, 100, "31 and General"),
    "16": ("Payment not made in the manner of s.73", 5_000, 3, "73"),
    "17": ("Condition / limitation / restriction of a notification not fulfilled", 5_000, 3, "71 and General"),
    "19": ("Contravention for which no penalty is specifically provided", 5_000, 3, "General"),
}
_RECORD_NOTICE = {1: 5_000, 2: 10_000, 3: 50_000}     # serial 9 (s.25): first, second, third notice
_PROSECUTION = {
    "5": "Tax still unpaid 60 days after a notice by an officer not below Assistant Commissioner: on conviction "
         "by a Special Judge, imprisonment up to three years, or fine up to the tax involved, or both.",
    "7": "Not registered within 60 days of starting the taxable activity: on conviction by a Special Judge, "
         "imprisonment up to three years, or fine up to the tax involved, or both.",
    "12": "Also, on conviction by a Special Judge, imprisonment up to five years, or fine up to the tax evaded, "
          "or both.",
    "14": "Also, on conviction by a Special Judge, imprisonment up to one year, or fine up to the tax evaded, "
          "or both.",
}


def sales_tax_penalty(serial, tax_involved=0, days_late=None, first_miscalculation_in_year=False, repeat=False,
                      notice_number=None):
    sn = str(serial).strip().upper().lstrip("S.NO").strip(". ")
    if sn == "9":
        n = int(E._num(notice_number or 0, "Notice number"))
        if n not in _RECORD_NOTICE:
            raise E.EngineError("Serial 9 needs notice_number 1, 2 or 3 (record not produced on that notice).")
        offence, pen, working = ("Record not produced under s.25 without reasonable cause", _RECORD_NOTICE[n],
                                 [f"s.33 serial 9({'abc'[n - 1]}): notice {n} → {E._rs(_RECORD_NOTICE[n])}"])
        sections = "25"
    elif sn in PENALTIES:
        offence, fixed, pct, sections = PENALTIES[sn]
        tax = E._num(tax_involved or 0, "Tax involved")
        working = []
        if pct is None:
            pen = fixed
            working.append(f"s.33 serial {sn}: {E._rs(fixed)}")
        else:
            share = E.rupees(tax * pct / 100)
            pen = max(fixed, share)
            working.append(f"s.33 serial {sn}: higher of {E._rs(fixed)} and {pct:g}% of tax involved "
                           f"{E._rs(tax)} ({E._rs(share)}) = {E._rs(pen)}")
        if sn in ("1", "5"):
            if days_late not in (None, ""):
                d = int(E._num(days_late, "Days late"))
                per_day = 2_000 if sn == "1" else 5_000
                if d == 0:
                    pen = 0
                    working.append("Not late: no penalty.")
                elif d <= 10:
                    pen = per_day * d
                    working.append(f"Proviso: within ten days of the due date — {E._rs(per_day)} × {d} days "
                                   f"= {E._rs(pen)}")
                else:
                    working.append(f"{d} days late: more than ten days, so the proviso does not apply.")
        if sn == "5" and first_miscalculation_in_year:
            pen = 0
            working.append("Second proviso: no penalty when a miscalculation is made for the first time "
                           "during a year.")
    else:
        raise E.EngineError("Unknown s.33 serial. Supported: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 15, 16, 17, 19. "
                            "Read s.33 for the others (e.g. 13 tax fraud, 24-25B integration, 29-31).")
    if repeat and pen:
        pen *= 2
        working.append(f"Serial 21: the offence is repeated — twice the penalty = {E._rs(pen)}")
    notes = ["Penalty is in addition to the tax due and to default surcharge under s.34 (s.34 Explanation: "
             "tax due does not include penalty)."]
    if sn in _PROSECUTION:
        notes.append(_PROSECUTION[sn])
    if sn == "1":
        notes.append("Serial 1 has no percentage: the penalty is the same whatever the tax in the return.")
    return E._out({"serial": sn, "offence": offence, "penalty": E.rupees(pen)},
                  working, [f"s.33 serial {sn}", f"STA section(s) {sections}"] + (["s.33 serial 21"] if repeat else []),
                  {"type": "penalty", "why": "Fixed by the s.33 Table for the offence."}, notes, "sales_tax")


def _period_start(tax_period):
    m = re.fullmatch(r"\s*(\d{4})-(\d{1,2})\s*", str(tax_period or ""))
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise E.EngineError("tax_period must look like 2026-07.")
    first = date(int(m.group(1)), int(m.group(2)), 1)
    return _C._add_months(first, 1).replace(day=16)


def st_default_surcharge(amount, payment_date, tax_period=None, start_date=None, kibor_percent=None,
                         tax_fraud=False, inadmissible_credit=False):
    amt = E._num(amount, "Amount")
    paid = _C._date_of(payment_date, "Payment date")
    working, notes = [], []
    if start_date:
        start = _C._date_of(start_date, "Start date")
        working.append(("s.34(2)(a): from the date the credit was adjusted / refund received: "
                        if inadmissible_credit else "Default reckoned from: ") + start.isoformat())
    elif tax_period and not inadmissible_credit:
        start = _period_start(tax_period)
        working.append(f"s.34(2)(b): from the 16th of the month after tax period {tax_period}: {start.isoformat()}")
        notes.append("Read as: tax for a period is due by the 15th of the next month, so default runs from the "
                     "16th. If a notification extended the due date, give start_date instead.")
    else:
        raise E.EngineError("Give tax_period (e.g. 2026-07) for unpaid tax, or start_date (the date the credit "
                            "was adjusted / refund received) for inadmissible credit or refund.")
    days = max(0, (paid - start).days)     # to the day preceding payment: start inclusive, payment day excluded
    working.append(f"Days {start.isoformat()} to the day before {paid.isoformat()}: {days}")
    law = ["s.34(1)", "s.34(2)"]
    result = {"days": days}
    if tax_fraud:
        months = days * 12 / 365
        tax = E.rupees(amt * 0.02 * months)
        whole = -(-days * 12 // 365) if days else 0
        working.append(f"s.34(1)(c) tax fraud: {E._rs(amt)} × 2% × {months:.2f} months = {E._rs(tax)}")
        notes.append(f"Per month read pro rata by days. Counting each part month as a whole month "
                     f"({whole} months) gives {E._rs(E.rupees(amt * 0.02 * whole))}.")
        result.update(rate_percent=2.0, rate_basis="per month", default_surcharge=tax)
        law.append("s.34(1)(c)")
    else:
        if kibor_percent in (None, ""):
            rate = 0.12
            working.append("s.34(1)(a): 12% or KIBOR + 3% per annum, whichever is higher — KIBOR not given, "
                           "so 12% (the floor)")
            notes.append("If KIBOR + 3% is above 12% for the period, the surcharge is higher: give KIBOR.")
        else:
            k = float(kibor_percent) / 100
            rate = max(0.12, k + 0.03)
            working.append(f"s.34(1)(a): higher of 12% and KIBOR {float(kibor_percent):g}% + 3% = "
                           f"{(k + 0.03) * 100:g}% → {rate * 100:g}% per annum")
        tax = E.rupees(amt * rate * days / 365)
        working.append(f"{E._rs(amt)} × {rate * 100:g}% × {days}/365 = {E._rs(tax)}")
        notes.append("Day count on a 365-day year; the section says 'per annum' and does not fix the day count.")
        result.update(rate_percent=round(rate * 100, 2), rate_basis="per annum", default_surcharge=tax)
        law.append("s.34(1)(a)")
    notes.append("Charged on the tax (or refund / credit) only — not on any penalty (s.34 Explanation).")
    return E._out(result, working, law,
                  {"type": "default surcharge", "why": "Payable on sales tax not paid in time, or on inadmissible "
                                                       "credit / refund (s.34)."}, notes, "sales_tax")


_DATE = {"type": "string", "description": "YYYY-MM-DD"}
SCHEMAS_37 = [
    {"name": "calculate_sales_tax",
     "description": "Sales Tax Act s.3: tax on one supply — 18% standard rate (or the Schedule rate given) and "
                    "s.3(1A) further tax 4% when the buyer is not registered / not an active taxpayer. Works from "
                    "a value excluding tax, or splits a tax-inclusive amount.",
     "input_schema": {"type": "object", "properties": {
         "value": {"type": "number"},
         "rate_percent": {"type": "number", "description": "18 unless a Schedule / notification gives another rate"},
         "buyer_registered_active": {"type": "boolean", "description": "false: buyer unregistered or not on the ATL"},
         "value_includes_tax": {"type": "boolean"},
         "further_tax_excluded": {"type": "boolean", "description": "a notification excludes this supply"}},
         "required": ["value"]}},
    {"name": "calculate_sales_tax_penalty",
     "description": "Sales Tax Act s.33 Table penalty for one offence: serial 1 late return (Rs 50,000; Rs 2,000 "
                    "per day within 10 days), 2 no invoice, 3 unauthorised invoice, 4, 5 late payment (Rs 50,000 or "
                    "5%; Rs 5,000 per day within 10 days), 6, 7 no registration, 8 records, 9 record not produced "
                    "(notice 1/2/3), 10, 12, 14, 15, 16, 17, 19; repeat (serial 21) doubles.",
     "input_schema": {"type": "object", "properties": {
         "serial": {"type": "string", "description": "s.33 Table serial number, e.g. '1', '5'"},
         "tax_involved": {"type": "number"},
         "days_late": {"type": "integer", "description": "serial 1 and 5: days after the due date"},
         "first_miscalculation_in_year": {"type": "boolean", "description": "serial 5 second proviso"},
         "repeat": {"type": "boolean", "description": "the offence is repeated (serial 21)"},
         "notice_number": {"type": "integer", "description": "serial 9: 1, 2 or 3"}},
         "required": ["serial"]}},
    {"name": "calculate_st_default_surcharge",
     "description": "Sales Tax Act s.34 default surcharge: higher of 12% or KIBOR + 3% per annum; tax fraud 2% "
                    "per month. Unpaid tax runs from the 16th of the month after the tax period; inadmissible "
                    "credit / refund from the date of adjustment / receipt.",
     "input_schema": {"type": "object", "properties": {
         "amount": {"type": "number"}, "payment_date": _DATE,
         "tax_period": {"type": "string", "description": "YYYY-MM, for unpaid tax"},
         "start_date": _DATE, "kibor_percent": {"type": "number"},
         "tax_fraud": {"type": "boolean"}, "inadmissible_credit": {"type": "boolean"}},
         "required": ["amount", "payment_date"]}},
]
FUNCTIONS_37 = {"calculate_sales_tax": sales_tax_on_supply, "calculate_sales_tax_penalty": sales_tax_penalty,
                "calculate_st_default_surcharge": st_default_surcharge}

