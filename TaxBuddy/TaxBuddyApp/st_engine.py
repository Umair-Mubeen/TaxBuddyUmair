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
from . import tax_engine as E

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
