"""
Batch 32 — company tax with s.113 minimum tax, s.205 default surcharge and the s.182 late-filing penalty
(gap P1-05). Every rule below is read from law_texts/ito_2001.txt (ITO as amended by the Finance Act 2026):

  Division II of Part I, First Schedule — rate on a company's taxable income:
      banking company 44% (TY2025), 43% (TY2026), 42% (TY2027 onwards); small company 20%; any other 29%.
  s.113(1)-(2) — a resident company (and a PE of a non-resident company) pays, instead of the actual tax, the
      Division IX percentage of turnover where its tax is less; s.113(2)(c) and its second proviso: the excess
      over the Division II tax is carried forward for two tax years. Explanation to s.113(1): tax under s.169
      (final) and s.4C is not counted as "tax payable or paid".
  Division IX — 1.25% in all other cases; 0.75%, 0.5% and 0.25% for the listed persons.
  s.205(1) — default surcharge at "twelve percent or KIBOR plus three percent per annum, whichever is higher"
      on the unpaid amount, from the due date to the date of payment. s.205(1A): advance tax under s.147 at 12%
      per annum, to the date paid or the return due date, whichever is earlier.
  s.182(1) Table entry 1 — late return: the higher of 0.1% of the tax payable per day of default or Rs 1,000
      per day; minimum Rs 10,000 (individual with 75% or more salary income) or Rs 50,000 (all others);
      maximum 200% of the tax payable; reduced by 75%, 50% and 25% if the return is filed within one, two and
      three months after the due date. Explanation: "tax payable" is the higher of the assessed tax or the tax
      payable for the preceding year for which a return was duly filed.

Reading recorded where the text leaves an order open (s.182 entry 1): the higher of (a) / (b) is worked out, the
minimum and then the maximum are applied, and the reduction is applied to that amount. Where the 200% maximum is
below the minimum (little or no tax payable), the text does not say which prevails: the result is conditional and
gives both figures.
"""
import calendar
from datetime import date

from . import tax_engine as E

BANKING_RATE = {2025: 0.44, 2026: 0.43}          # TY2027 onwards: 42%
COMPANY_RATE = {"small": 0.20, "other": 0.29}
MINIMUM_RATES = {                                # Division IX, column (3)
    "general": (0.0125, "S. No. 4 — in all other cases"),
    "0.75": (0.0075, "S. No. 1 — SSGC / SNGPL (turnover above Rs 1 billion), PIA, poultry industry"),
    "0.5": (0.005, "S. No. 2 — oil refineries, motorcycle dealers registered under the STA, oil marketing companies"),
    "0.25": (0.0025, "S. No. 3 — petroleum agents and distributors, rice mills and dealers, integrated Tier-1 FMCG "
                     "retailers, e-commerce supplies, used-vehicle dealers, flour mills"),
}
SURCHARGE_MIN_RATE = 0.12                         # s.205(1): 12% or KIBOR + 3% p.a., whichever is higher


def _rate(company_type, ty):
    if company_type == "banking":
        return BANKING_RATE.get(ty, 0.42 if ty >= 2027 else None)
    return COMPANY_RATE.get(company_type)


def company_tax(taxable_income, turnover=None, company_type="other", tax_year=E.CURRENT_TAX_YEAR,
                minimum_category="general", resident=True, adjustable_tax_deducted=None):
    ti = E._num(taxable_income, "Taxable income")
    to = E._num(turnover, "Turnover") if turnover not in (None, "") else None
    ty = E._year_end(tax_year)
    if company_type not in ("other", "small", "banking"):
        raise E.EngineError("company_type must be other, small or banking.")
    rate = _rate(company_type, ty)
    if rate is None:
        raise E.EngineError(f"No banking company rate recorded for tax year {ty}.")
    if minimum_category not in MINIMUM_RATES:
        raise E.EngineError("minimum_category must be general, 0.75, 0.5 or 0.25 (Division IX).")
    working, notes, law, missing = [], [], ["Division II of Part I of the First Schedule"], []
    normal = E.rupees(max(ti, 0) * rate)
    working.append(f"Tax on taxable income: {rate * 100:g}% × {E._rs(ti)} = {E._rs(normal)} "
                   f"({company_type.replace('other', 'any other')} company)")
    minimum = carry = 0
    tax = normal
    applies_113 = resident
    if not applies_113:
        notes.append("s.113 applies to a resident company and a permanent establishment of a non-resident "
                     "company; confirm whether this company has a PE in Pakistan.")
    if to is None:
        missing.append("Turnover for the year (s.113(3)) — needed for the minimum tax comparison")
    elif applies_113:
        law += ["s.113", "Division IX of Part I of the First Schedule"]
        mrate, mrow = MINIMUM_RATES[minimum_category]
        minimum = E.rupees(to * mrate)
        working.append(f"Minimum tax s.113: {mrate * 100:g}% × turnover {E._rs(to)} = {E._rs(minimum)} ({mrow})")
        if minimum > normal:
            tax = minimum
            carry = minimum - normal
            working.append(f"Minimum tax is higher, so it is payable instead (s.113(2)(b)); excess "
                           f"{E._rs(carry)} carried forward for two tax years against Division II tax "
                           "(s.113(2)(c) and its second proviso)")
        else:
            working.append("Tax on taxable income is not less than the minimum: no minimum tax")
    st = E.super_tax_4c(max(ti, 0), f"{ty - 1}-{ty}", "banking" if company_type == "banking" else "other")
    super_tax = st["result"]["super_tax"]
    if super_tax:
        law.append("s.4C")
        working.append(f"Super tax s.4C on taxable income (s.4C(2) may add other income): {E._rs(super_tax)}")
    notes.append("s.4C 'income' also includes dividends, capital gains and other s.4C(2) amounts; pass them in "
                 "taxable_income only if they are part of it.")
    total = tax + super_tax
    ded = E._num(adjustable_tax_deducted, "Adjustable tax deducted") if adjustable_tax_deducted not in (None, "") else None
    result = {"tax_year": f"{ty - 1}-{ty}", "rate_percent": round(rate * 100, 2), "tax_on_taxable_income": normal,
              "minimum_tax": minimum, "minimum_tax_applies": bool(carry), "minimum_tax_carried_forward": carry,
              "super_tax": super_tax, "total_tax_liability": total,
              "status": "conditional" if missing else "exact"}
    if ded is not None:
        result["balance_payable"] = max(0, total - ded)
        result["refundable"] = max(0, ded - total)
        working.append(f"Balance = {E._rs(total)} − adjustable tax deducted {E._rs(ded)} = "
                       f"{E._rs(total - ded)}")
    return E._out(result, working, law,
                  {"type": "normal / minimum tax", "why": "Company tax at the Division II rate, or the s.113 "
                                                          "minimum tax on turnover where that is higher."},
                  notes + ([f"Missing: {m}" for m in missing]), "company_tax", missing=missing)


def _date_of(value, name):
    return E._date(value, name) if not isinstance(value, date) else value


def default_surcharge(amount, due_date, payment_date, kibor_percent=None, advance_tax_147=False,
                      return_due_date=None):
    amt = E._num(amount, "Amount unpaid")
    due = _date_of(due_date, "Due date")
    paid = _date_of(payment_date, "Payment date")
    working, law, notes = [], ["s.205"], []
    if advance_tax_147:
        end = paid
        if return_due_date:
            rdue = _date_of(return_due_date, "Return due date")
            end = min(paid, rdue)
        rate = SURCHARGE_MIN_RATE
        rule = "s.205(1A): advance tax under s.147 — 12% per annum, to the date paid or the return due date, " \
               "whichever is earlier"
    else:
        end = paid
        if kibor_percent in (None, ""):
            rate = SURCHARGE_MIN_RATE
            rule = "s.205(1): 12% or KIBOR + 3% per annum, whichever is higher — KIBOR not given, so 12% (the floor)"
            notes.append("If KIBOR + 3% is above 12% for the period, the surcharge is higher: give KIBOR.")
        else:
            k = float(kibor_percent) / 100
            rate = max(SURCHARGE_MIN_RATE, k + 0.03)
            rule = (f"s.205(1): higher of 12% and KIBOR {float(kibor_percent):g}% + 3% = "
                    f"{(k + 0.03) * 100:g}% → {rate * 100:g}% per annum")
    days = max(0, (end - due).days)
    tax = E.rupees(amt * rate * days / 365)
    working += [rule, f"Days from due date {due.isoformat()} to {end.isoformat()}: {days}",
                f"{E._rs(amt)} × {rate * 100:g}% × {days}/365 = {E._rs(tax)}"]
    notes.append("Day count on a 365-day year; the section says 'per annum' and does not fix the day count.")
    return E._out({"rate_percent": round(rate * 100, 2), "days": days, "default_surcharge": tax},
                  working, law, {"type": "default surcharge", "why": "Payable on tax not paid by the due date."},
                  notes, "default_surcharge")


def _add_months(d, n):
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def late_filing_penalty(tax_payable, due_date, filing_date, salary_75_percent=False,
                        preceding_year_tax=None):
    tp = E._num(tax_payable, "Tax payable")
    prev = E._num(preceding_year_tax, "Preceding year tax") if preceding_year_tax not in (None, "") else 0
    base = max(tp, prev or 0)
    due = _date_of(due_date, "Due date")
    filed = _date_of(filing_date, "Filing date")
    days = max(0, (filed - due).days)
    working, notes = [], []
    law = ["s.182(1) Table entry 1", "s.114", "s.118"]
    if not days:
        return E._out({"days_late": 0, "penalty": 0, "status": "exact"}, ["Filed by the due date: no penalty"],
                      law, {"type": "penalty", "why": "No default."}, [], "late_filing_penalty")
    if prev and prev > tp:
        working.append(f"Tax payable = higher of assessed {E._rs(tp)} and preceding year {E._rs(prev)} "
                       f"= {E._rs(base)} (Explanation to entry 1)")
    a = E.rupees(base * 0.001 * days)
    b = 1000 * days
    raw = max(a, b)
    working.append(f"(a) 0.1% × {E._rs(base)} × {days} days = {E._rs(a)}; (b) Rs 1,000 × {days} = {E._rs(b)}; "
                   f"higher = {E._rs(raw)}")
    floor = 10_000 if salary_75_percent else 50_000
    cap = 2 * base
    status = "exact"
    pen = max(raw, floor)
    if pen != raw:
        working.append(f"Minimum penalty {E._rs(floor)} (first proviso)")
    if pen > cap:
        if cap < floor:
            status = "conditional"
            notes.append(f"The 200% maximum ({E._rs(cap)}) is below the minimum ({E._rs(floor)}); the entry does "
                         "not say which prevails. The figure does not apply the maximum; with the maximum it would "
                         f"be {E._rs(cap)}.")
        else:
            pen = cap
            working.append(f"Maximum 200% of tax payable = {E._rs(cap)} (second proviso)")
    cut = 0
    if filed <= _add_months(due, 1):
        cut = 0.75
    elif filed <= _add_months(due, 2):
        cut = 0.50
    elif filed <= _add_months(due, 3):
        cut = 0.25
    final = E.rupees(pen * (1 - cut))
    if cut:
        working.append(f"Filed within {int({0.75: 1, 0.5: 2, 0.25: 3}[cut])} month(s) after the due date: "
                       f"reduced by {cut * 100:g}% → {E._rs(final)} (third proviso)")
    notes.append("Reading recorded: higher of (a)/(b), then the minimum, then the maximum, then the reduction.")
    notes.append("Late filing also takes the person off the ATL until the s.182A surcharge is paid.")
    return E._out({"days_late": days, "penalty_before_reduction": pen, "reduction_percent": cut * 100,
                   "penalty": final, "status": status},
                  working, law, {"type": "penalty", "why": "Return not furnished by the due date."},
                  notes, "late_filing_penalty")


_TY = {"type": "string", "description": "e.g. 2026-2027 (default)"}
_DATE = {"type": "string", "description": "YYYY-MM-DD"}
SCHEMAS = [
    {"name": "calculate_company_tax",
     "description": "Company income tax: Division II rate (29% other, 20% small company, banking 42% TY2027), "
                    "s.113 minimum tax on turnover (Division IX) where higher, and s.4C super tax.",
     "input_schema": {"type": "object", "properties": {
         "taxable_income": {"type": "number"}, "turnover": {"type": "number", "description": "s.113(3) turnover"},
         "company_type": {"type": "string", "enum": ["other", "small", "banking"]},
         "tax_year": _TY,
         "minimum_category": {"type": "string", "enum": ["general", "0.75", "0.5", "0.25"],
                              "description": "Division IX row: general 1.25%; 0.75 / 0.5 / 0.25 only for the listed persons"},
         "resident": {"type": "boolean", "description": "false for a non-resident without a PE"},
         "adjustable_tax_deducted": {"type": "number"}},
         "required": ["taxable_income"]}},
    {"name": "calculate_default_surcharge",
     "description": "s.205 default surcharge on tax / penalty paid late: higher of 12% or KIBOR + 3% p.a.; "
                    "s.147 advance tax at 12% p.a.",
     "input_schema": {"type": "object", "properties": {
         "amount": {"type": "number"}, "due_date": _DATE, "payment_date": _DATE,
         "kibor_percent": {"type": "number", "description": "KIBOR for the period, if known"},
         "advance_tax_147": {"type": "boolean"}, "return_due_date": _DATE},
         "required": ["amount", "due_date", "payment_date"]}},
    {"name": "calculate_late_filing_penalty",
     "description": "s.182(1) Table entry 1 penalty for a late return: higher of 0.1% of tax payable per day or "
                    "Rs 1,000 per day; minimum Rs 10,000 / 50,000; maximum 200%; 75/50/25% reduction.",
     "input_schema": {"type": "object", "properties": {
         "tax_payable": {"type": "number"}, "due_date": _DATE, "filing_date": _DATE,
         "salary_75_percent": {"type": "boolean", "description": "individual with 75% or more salary income"},
         "preceding_year_tax": {"type": "number", "description": "tax payable for the last year a return was filed"}},
         "required": ["tax_payable", "due_date", "filing_date"]}},
]
FUNCTIONS = {"calculate_company_tax": company_tax, "calculate_default_surcharge": default_surcharge,
             "calculate_late_filing_penalty": late_filing_penalty}
