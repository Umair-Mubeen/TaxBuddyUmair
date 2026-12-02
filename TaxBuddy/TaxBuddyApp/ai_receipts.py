"""
TaxBuddyApp/ai_receipts.py — loans, advances, deposits and gifts under s.39, decided by rules.

Law (ITO as amended by the Finance Act 2026, checked in law_texts/ito_2001.txt):

  s.39(3)  "Subject to sub-section (4), any amount received as a loan, advance, deposit for
           issuance of shares or gift by a person in a tax year from another person (not being a
           banking company or financial institution) otherwise than by a crossed cheque drawn on a
           bank or through a banking channel or through digital means as defined in section 2
           from a person holding a National Tax Number shall be treated as income chargeable to
           tax under the head 'Income from Other Sources' for the tax year in which it was received."
  s.39(4)  s.39(3) does not apply to an advance payment for the sale of goods or supply of services.
  s.39(1)(Ia) subject to s.39(3), a gift / amount received without consideration is income,
           "other than gift received from relative as defined in sub-section (5) of section 85".
  s.85(5)  relative: an ancestor, a descendant of any of the grandparents, or an adopted child, of
           the individual or of the spouse; or a spouse of the individual or of any such person.

So the receipt escapes s.39(3) only when BOTH hold: it came by crossed cheque / banking channel /
digital means, AND it came from a person holding an NTN. Cash is caught whatever the lender's NTN.
"""
from . import tax_engine as E

KINDS = ("loan", "advance", "deposit_for_shares", "gift")
MODES = ("cash", "crossed_cheque", "banking_channel", "digital")
LAW = ["s.39(3)", "s.39(4)", "s.39(1)(Ia)", "s.85(5)", "s.116"]


def _yn(v):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "y", "haan", "ha", "ji")


def classify_receipt(kind, mode, from_ntn_holder=None, lender_is_bank=False, from_relative=None,
                     advance_for_goods_or_services=False, amount=None):
    kind = str(kind or "").lower().replace(" ", "_")
    mode = str(mode or "").lower().replace(" ", "_")
    if kind not in KINDS:
        raise E.EngineError(f"kind must be one of {', '.join(KINDS)}.")
    if mode not in MODES:
        raise E.EngineError(f"mode must be one of {', '.join(MODES)}.")
    ntn, rel, bank = _yn(from_ntn_holder), _yn(from_relative), bool(_yn(lender_is_bank))
    amt = E._num(amount, "Amount") if amount not in (None, "") else None
    steps, missing = [], []

    def out(taxable, head, why, status="exact"):
        ws = {"loan": "Show as a liability (loan payable) in the wealth statement (s.116); keep the agreement and "
                      "payment trail. On repayment, show the outflow.",
              "advance": "Show as a liability / advance received in the wealth statement (s.116).",
              "deposit_for_shares": "Show as share deposit money / liability until shares are issued (s.116).",
              "gift": "Show as a receipt (gift) in the wealth statement reconciliation (s.116) with the donor's "
                      "name and the bank record."}[kind]
        if taxable is True:
            ws = "Declare it as income under 'Income from Other Sources' in the return for the year received; " + ws
        return {"result": {"taxable": taxable, "head": head, "status": status,
                           **({"amount_added_to_income": amt if taxable is True else 0} if amt is not None else {})},
                "decision": why, "steps": steps, "missing": missing,
                "wealth_statement": ws, "law": LAW,
                "notes": ["Base the answer on 'decision' — the condition in s.39(3) is the channel AND the "
                          "sender's NTN together; never say a cash amount escapes because the lender has no NTN."]}

    if bank:
        steps.append("Received from a banking company / financial institution: outside s.39(3)")
        return out(False, None, "Not income under s.39(3): the lender is a bank / financial institution.")
    if kind == "advance" and _yn(advance_for_goods_or_services):
        steps.append("Advance for the sale of goods or supply of services: s.39(4) excludes it")
        return out(False, None, "Not income under s.39(3): s.39(4) — advance for goods or services.")

    safe_channel = mode in ("crossed_cheque", "banking_channel", "digital")
    steps.append(f"Mode of receipt: {mode.replace('_', ' ')} — "
                 + ("an allowed channel" if safe_channel else "NOT a crossed cheque / banking channel / digital means"))
    if not safe_channel:
        steps.append("Cash: s.39(3) applies whatever the sender's NTN status")
        return out(True, "Income from Other Sources",
                   f"Income under s.39(3): the {kind.replace('_', ' ')} was received in cash, i.e. otherwise than "
                   "by crossed cheque / banking channel / digital means. The sender's NTN does not matter."
                   + (" The relative exclusion in s.39(1)(Ia) is 'subject to sub-section (3)', so it does not help."
                      if kind == "gift" and rel else ""))
    if ntn is None:
        missing.append("Does the sender hold an NTN? (s.39(3) exempts a banking-channel receipt only from an NTN holder)")
        steps.append("Allowed channel, sender's NTN not known: outcome depends on it")
        return out(None, "Income from Other Sources (if the sender has no NTN)",
                   "Depends on the sender's NTN: through the bank from an NTN holder → outside s.39(3); from a "
                   "person without an NTN → income under s.39(3).", status="conditional")
    if not ntn:
        steps.append("Allowed channel but the sender has no NTN: s.39(3) still applies")
        return out(True, "Income from Other Sources",
                   "Income under s.39(3): it came through the bank / digital means but NOT from a person holding "
                   "an NTN; both conditions are needed to stay outside s.39(3)."
                   + (" A relative's gift is also caught: s.39(1)(Ia) is 'subject to sub-section (3)'."
                      if kind == "gift" and rel else ""))
    steps.append("Allowed channel AND sender holds an NTN: s.39(3) does not apply")
    if kind != "gift":
        return out(False, None, f"Not income: the {kind.replace('_', ' ')} came through an allowed channel from an "
                                "NTN holder, so s.39(3) does not apply; it is a liability, not income.")
    if rel is None:
        missing.append("Is the donor a relative under s.85(5) (ancestor, descendant of the grandparents, adopted "
                       "child, or a spouse of any of them / of you)?")
        return out(None, "Income from Other Sources (if not from a relative)",
                   "Outside s.39(3); then s.39(1)(Ia) taxes a gift unless it is from a relative (s.85(5)).",
                   status="conditional")
    if rel:
        steps.append("Gift from a relative (s.85(5)): excluded from s.39(1)(Ia)")
        return out(False, None, "Not income: gift from a relative (s.85(5)) through an allowed channel from an "
                                "NTN holder — outside both s.39(3) and s.39(1)(Ia).")
    steps.append("Gift from a non-relative: s.39(1)(Ia) applies")
    return out(True, "Income from Other Sources",
               "Income under s.39(1)(Ia): a gift from a person who is not a relative is income even when it came "
               "through the bank from an NTN holder.")


SCHEMA = {
    "name": "classify_loan_or_gift",
    "description": "Decide by rule whether a loan, advance, share deposit or gift received is income under "
                   "s.39(3) / s.39(1)(Ia), with the wealth statement treatment. Call it for every such question "
                   "(one call per receipt). Leave from_ntn_holder / from_relative out when not known.",
    "input_schema": {"type": "object", "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "mode": {"type": "string", "enum": list(MODES)},
        "from_ntn_holder": {"type": "boolean", "description": "does the sender / lender hold an NTN"},
        "lender_is_bank": {"type": "boolean"},
        "from_relative": {"type": "boolean", "description": "relative as defined in s.85(5)"},
        "advance_for_goods_or_services": {"type": "boolean"},
        "amount": {"type": "number"}},
        "required": ["kind", "mode"]},
}
