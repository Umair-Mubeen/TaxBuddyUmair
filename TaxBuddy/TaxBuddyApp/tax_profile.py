"""
TaxBuddyApp/tax_profile.py — one person's whole-year income tax, worked out by
rules, not by the language model.

The model extracts the facts; this module decides the regime of every income,
applies the law and does the arithmetic. It returns the inputs, the regime
decisions with their legal basis, each formula, the totals, and three lists the
answer must keep apart: confirmed facts, assumptions, and missing information.

Rules applied (text checked in law_texts/, ITO as amended by the Finance Act 2026):
  * Salary + business (+ exports taken out of final tax): one normal-regime
    taxable income. Salaried rates (clause (2), Division I) only when salary is
    MORE than 75% of taxable income, else clause (1) rates for the whole.
  * Business income is profit, not receipts: receipts without expenses give only
    an upper limit, never an exact tax.
  * s.154A exports: deducted at Division IVA rates (0.25% for PSEB-certified IT
    exporters for tax years 2024-2029, 1% otherwise). Final tax only when
    s.154A(2) is met: (a) return filed, (b) withholding statements filed if
    required, (c) sales tax returns filed if required — not a condition for the
    PSEB exporter (proviso), (d) no credit for foreign tax. s.154A(3): not final
    when a condition fails or the person opts out (option every year with the return).
  * Persons not on the ATL: deduction at twice the rate (Tenth Schedule, rule 1);
    where the tax is final, the final tax stays at the First Schedule rate and the
    excess is adjustable if the return is filed (s.169(4)).
  * Final-tax income stays out of taxable income (s.169(2)) but is still declared
    in the return.
  * Surcharge s.4AB: 10% of Division I tax above Rs 10 million; none for an
    individual deriving salary income (proviso).
"""
from . import tax_engine as E

PSEB_RATE, OTHER_RATE = 0.0025, 0.01
PSEB_YEARS = range(2024, 2030)          # Division IVA: "for tax years 2024 up to tax year 2029"


def _num(v, name):
    return None if v is None or v == "" else E._num(v, name)


def _bool(v):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "y", "haan", "ha", "ji")


def compute_tax_profile(tax_year=E.CURRENT_TAX_YEAR, taxpayer="individual",
                        salary_income=0, business_profit=None, business_receipts=None, business_expenses=None,
                        export_proceeds=0, export_expenses=None, pseb_registered=None, on_atl=None,
                        return_filed=None, wht_statements_filed=None, sales_tax_returns_filed=None,
                        opt_out_154A=False, foreign_tax_credit_claimed=None,
                        tax_deducted_salary=None, tax_deducted_exports=None, other_adjustable_tax=0,
                        slabs=None, **_ignored):
    ty = E._year_end(tax_year)
    tax_year = f"{ty - 1}-{ty}"
    taxpayer = (taxpayer or "individual").lower()
    if taxpayer not in ("individual", "aop"):
        raise E.EngineError("taxpayer must be individual or aop (companies: use the company calculators).")
    salary = _num(salary_income, "Salary") or 0
    if taxpayer == "aop" and salary:
        raise E.EngineError("An AOP has no salary income.")
    exports = _num(export_proceeds, "Export proceeds") or 0
    atl = _bool(on_atl)
    pseb = _bool(pseb_registered)

    facts, assumptions, missing, decisions, components, working, law = [], [], [], [], [], [], []
    conditional = False

    def fact(label, value):
        facts.append(f"{label}: {value}")

    fact("Tax year", tax_year)
    fact("Taxpayer", taxpayer)
    if salary:
        fact("Salary", E._rs(salary))
    if atl is None:
        assumptions.append("On the Active Taxpayers List (ATL) — not stated")
        atl_eff = True
    else:
        atl_eff = atl
        fact("On ATL", "yes" if atl else "no")

    # ── business income: profit, never receipts ─────────────────────────────
    bp = _num(business_profit, "Business profit")
    br = _num(business_receipts, "Business receipts")
    be = _num(business_expenses, "Business expenses")
    if bp is None and br is not None:
        if be is not None:
            bp = max(0, br - be)
            fact("Business receipts", E._rs(br))
            fact("Allowable business expenses", E._rs(be))
            working.append(f"Business profit = receipts {E._rs(br)} − expenses {E._rs(be)} = {E._rs(bp)}")
        else:
            bp = br
            conditional = True
            missing.append("Allowable business expenses (s.20) — receipts are not taxable profit")
            working.append(f"Business expenses unknown: receipts {E._rs(br)} used as the HIGHEST possible profit")
    elif bp is not None:
        fact("Business profit", E._rs(bp))
    bp = bp or 0
    if bp:
        decisions.append({"income": "Business profit", "regime": "normal",
                          "basis": "s.18 income from business; taxed with other normal income"})

    # ── exports under s.154A ─────────────────────────────────────────────────
    export_final = 0
    export_normal = 0
    final_tax = 0
    wht_exports = 0
    export_adjustable = 0
    alternatives = {}
    if exports:
        fact("Export proceeds (s.154A)", E._rs(exports))
        law += ["s.154A", "Division IVA of Part III of the First Schedule"]
        if pseb is None:
            conditional = True
            missing.append("Is the exporter registered with and certified by PSEB? (0.25% if yes, 1% if not)")
            alternatives = {"if_pseb": E.rupees(exports * PSEB_RATE), "if_not_pseb": E.rupees(exports * OTHER_RATE)}
            rate = PSEB_RATE
            assumptions.append("PSEB-certified (rate 0.25%) — not stated; 1% applies if not")
        else:
            fact("PSEB registered", "yes" if pseb else "no")
            rate = PSEB_RATE if pseb else OTHER_RATE
        if rate == PSEB_RATE and ty not in PSEB_YEARS:
            rate = OTHER_RATE
            working.append(f"0.25% PSEB rate covers tax years 2024-2029 only; {tax_year} → 1%")
        rate_basis = "0.25% (PSEB-certified IT / IT-enabled services)" if rate == PSEB_RATE else "1% (any other case)"
        ded_rate = rate * (1 if atl_eff else 2)
        wht_exports = E.rupees(exports * ded_rate)
        working.append(f"Deduction by the bank: {ded_rate * 100:g}% × {E._rs(exports)} = {E._rs(wht_exports)}"
                       + ("" if atl_eff else " (not on ATL: rate doubled, Tenth Schedule rule 1)"))
        actual = _num(tax_deducted_exports, "Tax deducted from exports")
        if actual is not None and actual != wht_exports:
            working.append(f"Tax actually deducted per the bank certificate: {E._rs(actual)} (used for credit)")
            wht_exports = actual

        # s.154A(2) conditions
        conds = {"(a) return filed": _bool(return_filed),
                 "(b) withholding statements filed (if required)": _bool(wht_statements_filed),
                 "(c) sales tax returns filed (if required)": (True if pseb else _bool(sales_tax_returns_filed)),
                 "(d) no credit claimed for foreign tax": (None if foreign_tax_credit_claimed is None
                                                         else not _bool(foreign_tax_credit_claimed))}
        failed = [k for k, v in conds.items() if v is False]
        unknown = [k for k, v in conds.items() if v is None]
        if pseb:
            working.append("Condition (c) does not apply to a PSEB exporter (proviso to s.154A(2)(c))")
        opt = _bool(opt_out_154A)
        if opt or failed:
            why = "opted out under s.154A(3)" if opt else "condition not met: " + "; ".join(failed)
            decisions.append({"income": "Export proceeds", "regime": "normal (not final)",
                              "basis": f"s.154A(3) — {why}"})
            ee = _num(export_expenses, "Export expenses")
            if ee is None:
                conditional = True
                missing.append("Expenses of earning the export income (it becomes business income outside final tax)")
                export_normal = exports
                working.append(f"Export expenses unknown: proceeds {E._rs(exports)} used as the HIGHEST possible profit")
            else:
                export_normal = max(0, exports - ee)
                working.append(f"Export profit = {E._rs(exports)} − {E._rs(ee)} = {E._rs(export_normal)}")
            export_adjustable = wht_exports
        else:
            if unknown:
                conditional = True
                assumptions.append("s.154A(2) conditions met: " + "; ".join(unknown))
            decisions.append({"income": "Export proceeds", "regime": "final tax",
                              "basis": "s.154A(2) read with s.169: not added to taxable income; declared in the "
                                       "return under final tax"})
            export_final = exports
            final_tax = E.rupees(exports * rate)
            working.append(f"Final tax = {rate_basis} × {E._rs(exports)} = {E._rs(final_tax)}")
            if wht_exports > final_tax:
                export_adjustable = wht_exports - final_tax
                law.append("s.169(4)")
                working.append(f"Excess deducted {E._rs(export_adjustable)} is adjustable if the return is filed "
                               "(s.169(4))")
        components.append({"income": "Exports (s.154A)", "amount": exports,
                           "regime": "final" if export_final else "normal",
                           "tax": final_tax if export_final else None, "deducted": wht_exports})

    # ── normal regime: salary + business (+ exports out of final tax) ─────────
    other_normal = bp + export_normal
    normal_income = salary + other_normal
    tax = surcharge = 0
    rate_type = None
    if normal_income:
        if taxpayer == "aop":
            rate_type = "aop"
        elif salary and salary / normal_income > 0.75:
            rate_type = "salary"
        else:
            rate_type = "business"
        if salary:
            share = salary / normal_income * 100
            decisions.append({"income": "Salary", "regime": "normal",
                              "basis": f"salary is {share:.1f}% of taxable income → "
                                       + ("more than 75%: salaried rates, clause (2) of Division I"
                                          if rate_type == "salary" else
                                          "not more than 75%: clause (1) rates of Division I for the whole")})
        table = slabs.get(rate_type) if isinstance(slabs, dict) else slabs
        table = table if table is not None else E._load_slabs(rate_type, tax_year)
        tax, slab = E.slab_tax(normal_income, table)
        working.append(f"Taxable income (normal regime) = {E._rs(salary)} salary + {E._rs(other_normal)} other "
                       f"= {E._rs(normal_income)}")
        if slab and slab[2]:
            working.append(f"{E._rs(slab[4])} + {slab[2] * 100:g}% × ({E._rs(normal_income)} − {E._rs(slab[3])}) "
                           f"= {E._rs(tax)}")
        else:
            working.append("Within the 0% band → Rs 0")
        law.append(("Clause (2)" if rate_type == "salary" else "Clause (1)")
                   + " of Division I of Part I of the First Schedule")
        sr = E.surcharge_rate(tax_year, "salary" if salary else "business")
        if normal_income > E.SURCHARGE_THRESHOLD and sr:
            surcharge = E.rupees(tax * sr)
            working.append(f"Surcharge s.4AB {sr * 100:g}% × {E._rs(tax)} = {E._rs(surcharge)}")
            law.append("s.4AB")
        elif normal_income > E.SURCHARGE_THRESHOLD and salary:
            working.append("No s.4AB surcharge: individual deriving salary income (proviso)")
        components.append({"income": "Normal-regime income", "amount": normal_income, "regime": "normal",
                           "rates": rate_type, "tax": tax + surcharge})

    # ── credits and balance ──────────────────────────────────────────────────
    ded_sal = _num(tax_deducted_salary, "Tax deducted from salary")
    if salary and ded_sal is None:
        missing.append("Tax deducted by the employer under s.149 (from the salary certificate)")
    other_adj = _num(other_adjustable_tax, "Other adjustable tax") or 0
    credits = (ded_sal or 0) + export_adjustable + other_adj
    normal_total = tax + surcharge
    balance = normal_total - credits
    if ded_sal is not None or not salary:
        working.append(f"Balance = normal tax {E._rs(normal_total)} − adjustable credits {E._rs(credits)} = "
                       f"{E._rs(balance)}" + (" (refundable)" if balance < 0 else ""))

    status = "conditional" if (conditional or missing) else "exact"
    return {
        "result": {"tax_year": tax_year, "status": status,
                   "normal_taxable_income": round(normal_income), "rates_used": rate_type,
                   "normal_tax": tax, "surcharge": surcharge, "final_tax": final_tax,
                   "total_tax_liability": normal_total + final_tax,
                   "export_tax_deducted": wht_exports, "adjustable_credits": credits,
                   "balance_payable": balance if (ded_sal is not None or not salary) else None,
                   **({"alternatives": alternatives} if alternatives else {})},
        "regime_decisions": decisions,
        "components": components,
        "confirmed_facts": facts,
        "assumptions": assumptions,
        "missing": missing,
        "working": working,
        "law": sorted(set(law), key=law.index),
        "tax_nature": {"type": "profile", "why": "Each income under its own regime; final tax kept out of "
                                                 "taxable income (s.169) but declared in the return."},
        "notes": (["Status is CONDITIONAL: present the figures as depending on the assumptions / missing items."]
                  if status == "conditional" else []),
    }


SCHEMA = {
    "name": "calculate_tax_profile",
    "description": "Whole-year income tax for an individual or AOP with several incomes (salary, business, "
                   "s.154A exports): decides the regime of each income (normal / final), applies the 75% salary "
                   "test, s.154A(2)/(3) conditions, Tenth Schedule for non-ATL, s.4AB surcharge, credits and the "
                   "balance payable. Returns confirmed facts, assumptions and missing information. Facts already "
                   "saved for this chat are used automatically; pass only what the user gave or changed.",
    "input_schema": {"type": "object", "properties": {
        "tax_year": {"type": "string", "description": "e.g. 2026-2027"},
        "taxpayer": {"type": "string", "enum": ["individual", "aop"]},
        "salary_income": {"type": "number"},
        "business_profit": {"type": "number", "description": "taxable business profit, if known"},
        "business_receipts": {"type": "number", "description": "gross receipts, if profit is not known"},
        "business_expenses": {"type": "number"},
        "export_proceeds": {"type": "number", "description": "s.154A foreign exchange proceeds"},
        "export_expenses": {"type": "number"},
        "pseb_registered": {"type": "boolean"},
        "on_atl": {"type": "boolean"},
        "return_filed": {"type": "boolean"},
        "wht_statements_filed": {"type": "boolean"},
        "sales_tax_returns_filed": {"type": "boolean"},
        "opt_out_154A": {"type": "boolean"},
        "foreign_tax_credit_claimed": {"type": "boolean"},
        "tax_deducted_salary": {"type": "number", "description": "s.149 tax deducted by the employer"},
        "tax_deducted_exports": {"type": "number"},
        "other_adjustable_tax": {"type": "number", "description": "other adjustable tax paid (231B, 236K, 147 ...)"},
        "hypothetical": {"type": "boolean", "description": "true for a 'what if ...' question: works on a copy, "
                                                           "the user's confirmed facts stay unchanged"},
        "scenario": {"type": "string", "description": "what-if branch name to create / continue"},
        "switch_to": {"type": "string", "description": "'base' = back to the user's real facts"}},
        "required": []},
}
_CONTROL = ("hypothetical", "scenario", "switch_to")
FACT_KEYS = [k for k in SCHEMA["input_schema"]["properties"] if k not in _CONTROL]
