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
  * Persons not on the ATL: NO increase for s.154A — rule 10(ca) of the Tenth Schedule
    ("the provisions of this Schedule shall not apply on tax ... deducted under section 154A").
    The bank deducts the same 0.25% / 1% whether or not the exporter is on the ATL.
  * Final-tax income stays out of taxable income (s.169(2)) but is still declared
    in the return.
  * Surcharge s.4AB: tax_engine.surcharge_eligibility — 10% above Rs 10 million; for an individual
    deriving ANY salary income 9% in tax year 2026 (FA2025) and nil in tax year 2027 (FA2026).
  * Profit on debt of an individual / AOP: s.7B separate tax (Division IIIA: 20% bank
    accounts / deposits and, for persons other than individuals, Government securities;
    15% otherwise) where it does not exceed Rs 5 million; not part of taxable income
    (s.39(5)); the s.151 deduction is credited against it and is not minimum tax
    (s.151(3)(b)). Above Rs 5 million: Income from Other Sources at the normal rates,
    and the s.151 deduction is minimum tax on that profit (s.151(3)).
  * Rent of an individual / AOP (s.15): normal-regime income since the Finance Act 2021 omitted
    s.15(6) (no separate Division VIA rate). s.15A(1)(a): one-fifth of the gross rent is allowed for
    repairs; other s.15A deductions only when the user gives them. The s.155 deduction by the
    withholding agent is adjustable (s.155(2), which made it final, was omitted by the Finance Act 2010).
  * An input this calculator does not know is never dropped silently: it is listed in
    unrecognised_inputs, the liability becomes conditional and the answer must say it was left out.
  * Super tax s.4C on "income" (taxable income + profit on debt etc., s.4C(2)).
  * Liability and payable are kept apart. Withholding is kept as expected (what the law requires
    the payer to deduct), confirmed (what the user says was deducted) and assumed (never used: an
    unknown deduction stays None). Only confirmed deductions are credited; while any needed
    deduction is unknown, remaining_payable and potential_refund are None.
"""
from . import tax_engine as E

PSEB_RATE, OTHER_RATE = 0.0025, 0.01
PSEB_YEARS = range(2024, 2030)          # Division IVA: "for tax years 2024 up to tax year 2029"
DIVIDEND_RATES = {0.0, 7.5, 15.0, 25.0, 29.0, 35.0}   # Division III of Part I (s.5), clauses (a)-(d)
POD_7B_LIMIT = 5_000_000                # s.7B(3)(b): s.7B does not apply where profit on debt exceeds Rs 5 million
# Each s.154A rule the calculator applies, with the words it rests on. law_evidence() reads them from the
# law text at run time, so a rule whose words are missing is reported, never silently treated as verified.
EVIDENCE_154A = [
    ("final tax on fulfilment of conditions", "ito", "154A", None, "shall be a final tax on the income arising"),
    ("(a) return filed", "ito", "154A", None, "(a) return has been filed"),
    ("(b) withholding statements", "ito", "154A", None,
     "withholding tax statements for the relevant tax year have been filed if required"),
    ("(c) sales tax returns", "ito", "154A", None,
     "sales tax returns under Federal or Provincial laws have been filed, if required"),
    ("(c) proviso: not for PSEB exporters", "ito", "154A", None,
     "this condition shall not apply in case of an exporter mentioned in clause (a)"),
    ("(a) of (1): PSEB-registered IT exporter", "ito", "154A", None,
     "where the exporter is registered with and duly certified by the Pakistan Software Export Board"),
    ("(d) no foreign tax credit", "ito", "154A", None, "no credit for foreign taxes paid shall be allowed"),
    ("(3) not final if a condition fails or the person opts out", "ito", "154A", None,
     "who opts not to be subject to final taxation"),
    ("(3) proviso: option every year with the return", "ito", "154A", None,
     "the option shall be exercised every year at the time of filing of return"),
    ("Division IVA: 0.25% PSEB, tax years 2024-2029", "ito", None, ("First", "III", "IVA"), "0.25% of proceeds"),
    ("Division IVA: PSEB rate up to tax year 2029", "ito", None, ("First", "III", "IVA"), "2029"),
    ("Division IVA: 1% any other case", "ito", None, ("First", "III", "IVA"), "1% of proceeds"),
    ("Tenth Schedule rule 10(ca): no non-ATL increase for s.154A", "ito", None, ("Tenth", None, None, "154A"),
     "(ca) tax collected or deducted under section 154A"),
]


def _plain(t):
    import re as _re
    return " ".join(_re.sub(r"[\[\]]", "", str(t or "")).split()).lower()


def law_evidence(rules=None):
    """[{rule, source, quote, found}] — the words of each rule looked up in the law text now."""
    from . import law_search
    out = []
    for rule, book, sec, sched, words in rules or EVIDENCE_154A:
        if sec:
            text = (law_search.get_section(book, sec) or {}).get("text", "")
            src = f"s.{sec}"
        else:
            focus = sched[3] if len(sched) > 3 else None        # a long schedule is cut: read the part needed
            text = (law_search.get_schedule(book, sched[0], sched[1], division=sched[2], focus=focus) or {}).get("text", "")
            src = f"{sched[0]} Schedule" + (f" Part {sched[1]} Division {sched[2]}" if sched[1] else "")
        out.append({"rule": rule, "source": src, "quote": words, "found": _plain(words) in _plain(text)})
    return out


def pod_rate(ty, source, taxpayer):
    """Division IIIA (s.7B) / Division IA of Part III (s.151) rate. Substituted by FA2025 (tax year 2026 on);
    before that a single 15%."""
    if ty <= 2025:
        return 0.15, "15% (Division IIIA before the Finance Act 2025)"
    if source == "bank":
        return 0.20, "20% — profit paid by a banking company / financial institution on an account or deposit"
    if source == "government_security" and taxpayer != "individual":
        return 0.20, "20% — Government securities paid to a person other than an individual"
    return 0.15, "15% — other profit on debt"


def surcharge_for(ty, taxpayer, salary, rate_type=None):
    """(rate, None, reason) — the one s.4AB rule in tax_engine.surcharge_eligibility (above the threshold)."""
    e = E.surcharge_eligibility(f"{ty - 1}-{ty}", taxpayer, salary, E.SURCHARGE_THRESHOLD + 1)
    return e["rate"], None, e["reason"]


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
                        exports_are_goods=False,
                        return_filed=None, wht_statements_filed=None, sales_tax_returns_filed=None,
                        opt_out_154A=False, foreign_tax_credit_claimed=None,
                        tax_deducted_salary=None, tax_deducted_exports=None, other_adjustable_tax=0,
                        profit_on_debt=0, profit_on_debt_source="bank", tax_deducted_profit_on_debt=None,
                        rental_income=0, property_expenses=None, tax_deducted_rent=None,
                        other_income=0, dividend_income=0, dividend_rate=None, tax_deducted_dividend=None,
                        capital_gain=0, capital_gains_tax=None,
                        slabs=None, **unrecognised):
    ty = E._year_end(tax_year)
    tax_year = f"{ty - 1}-{ty}"
    taxpayer = (taxpayer or "individual").lower()
    if taxpayer not in ("individual", "aop"):
        raise E.EngineError("taxpayer must be individual or aop (companies: use the company calculators).")
    salary = _num(salary_income, "Salary") or 0
    if taxpayer == "aop" and salary:
        raise E.EngineError("An AOP has no salary income.")
    exports = _num(export_proceeds, "Export proceeds") or 0
    if _bool(exports_are_goods) and exports:
        # Batch 48: live 20 Dec — a garments export went through the s.154A services rate (0.25% card shown).
        # Goods exports are s.154 (1.25%, minimum tax): kept out of the s.154A figures and listed as NOT INCLUDED.
        unrecognised = {**unrecognised, "goods_exports_s154 (1.25% minimum tax, tax_regime 154)": exports}
        exports = 0
    atl = _bool(on_atl)
    pseb = _bool(pseb_registered)

    facts, assumptions, missing, decisions, components, working, law = [], [], [], [], [], [], []
    conditional = False
    warnings = []

    def fact(label, value):
        facts.append(f"{label}: {value}")

    # ── inputs this calculator does not know: never dropped silently ─────────
    unknown_inputs = {k: v for k, v in unrecognised.items() if v not in (None, "", 0, False, [], {})}
    if unknown_inputs:
        conditional = True
        listed = "; ".join(f"{k} = {E._rs(v) if isinstance(v, (int, float)) else v}" for k, v in unknown_inputs.items())
        warnings.append(f"NOT INCLUDED in this calculation (the calculator does not handle it): {listed}. "
                        "The tax shown leaves it out and may be understated.")
        missing.append("Treatment of: " + ", ".join(unknown_inputs) + " (not included in the figures)")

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
    wht_exports = None
    export_adjustable = 0
    alternatives = {}
    withholding = {}
    evidence, conditions_154A = [], []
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
        ded_rate = rate                      # Tenth Schedule rule 10(ca): no non-ATL increase for s.154A
        exp_expected = E.rupees(exports * ded_rate)
        working.append(f"Deduction the bank must make: {ded_rate * 100:g}% × {E._rs(exports)} = {E._rs(exp_expected)}"
                       + ("" if atl_eff else " (not on ATL: same rate — the Tenth Schedule does not apply to "
                                             "s.154A, rule 10(ca))"))
        if not atl_eff:
            law.append("Tenth Schedule rule 10(ca)")
        wht_exports = _num(tax_deducted_exports, "Tax deducted from exports")     # confirmed, or None
        withholding["exports (s.154A)"] = {"expected": exp_expected, "confirmed": wht_exports, "assumed": None}
        if wht_exports is not None:
            fact("Tax deducted from exports (confirmed)", E._rs(wht_exports))
            # Batch 46: the bank deducts the s.154A tax, so its deduction shows which rate it applied
            other = OTHER_RATE if rate == PSEB_RATE else PSEB_RATE
            if exports and abs(wht_exports - exp_expected) > 1 and abs(wht_exports - E.rupees(exports * other)) <= 1:
                assumptions.append(
                    f"The bank deducted {E._rs(wht_exports)} = {other * 100:g}% of {E._rs(exports)}, the rate for "
                    + ("an exporter NOT registered with PSEB" if other == OTHER_RATE else "a PSEB-certified exporter")
                    + f"; the facts used say {rate * 100:g}%. Confirm PSEB status: the bank's rate decides the final tax.")
                working.append(f"Bank deduction {E._rs(wht_exports)} matches {other * 100:g}%, not {rate * 100:g}%")

        evidence = law_evidence()
        missing_law = [e["rule"] for e in evidence if not e["found"]]
        if missing_law:
            conditional = True
            missing.append("Law text not confirmed for: " + "; ".join(missing_law))
        # s.154A(2) conditions
        conds = {"(a) return filed": _bool(return_filed),
                 "(b) withholding statements filed (if required)": _bool(wht_statements_filed),
                 "(c) sales tax returns filed (if required)": (True if pseb else _bool(sales_tax_returns_filed)),
                 "(d) no credit claimed for foreign tax": (None if foreign_tax_credit_claimed is None
                                                         else not _bool(foreign_tax_credit_claimed))}
        conditions_154A = [{"condition": k, "status": ("not applicable (PSEB exporter, proviso)" if k.startswith("(c)")
                                                       and pseb else {True: "met", False: "not met",
                                                                      None: "not confirmed"}[v])}
                           for k, v in conds.items()]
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
            export_adjustable = wht_exports or 0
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
            if wht_exports is not None and wht_exports > final_tax:
                export_adjustable = wht_exports - final_tax
                working.append(f"Bank deducted {E._rs(export_adjustable)} more than the Division IVA rate — "
                               "more than the law requires (no non-ATL increase, rule 10(ca)); credited here "
                               "as tax paid, claim it with the return")
                assumptions.append("Excess deduction on exports above the Division IVA rate credited as tax paid")
        components.append({"income": "Exports (s.154A)", "amount": exports,
                           "regime": "final" if export_final else "normal",
                           "tax": final_tax if export_final else None, "deducted": wht_exports})

    # ── rent: income from property (s.15 / s.15A) ────────────────────────────
    rent = _num(rental_income, "Rental income") or 0
    rent_income = 0
    wht_rent = None
    if rent:
        fact("Gross rent for the year (s.15)", E._rs(rent))
        law += ["s.15", "s.15A"]
        repairs = E.rupees(rent / 5)
        pe = _num(property_expenses, "Other property deductions (s.15A)")
        rent_income = max(0, rent - repairs - (pe or 0))
        working.append(f"Income from property = rent {E._rs(rent)} − repairs allowance 1/5 {E._rs(repairs)} "
                       "(s.15A(1)(a))" + (f" − other s.15A deductions {E._rs(pe)}" if pe else "")
                       + f" = {E._rs(rent_income)}")
        if pe is None:
            assumptions.append("No other s.15A deductions (insurance, local taxes, ground rent, mortgage profit, "
                               "collection charges up to 4% ...) — not stated")
        else:
            fact("Other s.15A deductions", E._rs(pe))
        decisions.append({"income": "Rent (income from property)", "regime": "normal",
                          "basis": "s.15 / s.15A; taxed with other normal income at Division I rates (s.15(6), "
                                   "the separate rental rate, was omitted by the Finance Act 2021)"})
        wht_rent = _num(tax_deducted_rent, "Tax deducted from rent")     # confirmed, or None
        withholding["rent (s.155)"] = {"expected": None, "confirmed": wht_rent, "assumed": None}
        if wht_rent is not None:
            fact("Tax deducted from rent under s.155 (confirmed)", E._rs(wht_rent))
            law.append("s.155")
        components.append({"income": "Rent (s.15)", "amount": rent, "taxable": rent_income, "regime": "normal",
                           "tax": None, "deducted": wht_rent})

    # ── profit on debt: s.7B separate block or normal head ───────────────────
    pod = _num(profit_on_debt, "Profit on debt") or 0
    pod_src = str(profit_on_debt_source or "bank").lower()
    pod_sep_tax = pod_normal = pod_deductible = 0
    pod_ded_known = True
    pod_min = False
    if pod:
        fact("Profit on debt", E._rs(pod) + f" ({pod_src.replace('_', ' ')})")
        law += ["s.7B", "s.151"]
        d = _num(tax_deducted_profit_on_debt, "Tax deducted from profit on debt")     # confirmed, or None
        prate, pbasis = pod_rate(ty, pod_src, taxpayer)
        pod_expected = E.rupees(pod * prate * (1 if atl_eff else 2))
        withholding["profit on debt (s.151)"] = {"expected": pod_expected, "confirmed": d, "assumed": None}
        working.append(f"s.151 deduction the bank must make: {prate * (1 if atl_eff else 2) * 100:g}% × "
                       f"{E._rs(pod)} = {E._rs(pod_expected)}")
        if d is None:
            pod_ded_known = False
        else:
            fact("Tax deducted from profit on debt (s.151, confirmed)", E._rs(d))

        pod_deductible = E.rupees(pod * prate)          # the s.151(3) minimum: tax deductible at the schedule rate
        if pod <= POD_7B_LIMIT:
            pod_sep_tax = E.rupees(pod * prate)
            decisions.append({"income": "Profit on debt", "regime": "separate block (s.7B)",
                              "basis": "s.7B: not more than Rs 5 million, so taxed separately at Division IIIA and "
                                       "not added to taxable income (s.39(5)); s.151 deduction is not minimum tax "
                                       "(s.151(3)(b)) — it is credited against the s.7B tax"})
            working.append(f"s.7B tax = {pbasis.split(' —')[0]} × {E._rs(pod)} = {E._rs(pod_sep_tax)}")
            law.append("Division IIIA of Part I of the First Schedule")
        else:
            pod_normal = pod
            pod_min = True
            decisions.append({"income": "Profit on debt", "regime": "normal (minimum tax under s.151(3))",
                              "basis": "s.7B(3)(b): more than Rs 5 million, so s.7B does not apply; income from "
                                       "other sources (s.39(1)(c)) at the normal rates, and the s.151 deduction is "
                                       "the minimum tax on it (s.151(3))"})
        components.append({"income": "Profit on debt", "amount": pod,
                           "regime": "separate (s.7B)" if pod_sep_tax or pod <= POD_7B_LIMIT else "normal / minimum",
                           "tax": pod_sep_tax if pod <= POD_7B_LIMIT else None,
                           "deducted": d})

    # ── Batch 31: income from other sources at the normal rates (s.39) ────────
    oth = _num(other_income, "Income from other sources") or 0
    if oth:
        fact("Income from other sources (s.39)", E._rs(oth))
        law.append("s.39")
        decisions.append({"income": "Income from other sources", "regime": "normal",
                          "basis": "s.39(1): taxed with the other normal income at the Division I rates"})
        components.append({"income": "Other sources (s.39)", "amount": oth, "regime": "normal", "tax": None})

    # ── Batch 31: dividends — s.5 tax, final under s.8(1) ────────────────────
    div = _num(dividend_income, "Dividend") or 0
    div_tax = div_settled = div_excess = 0
    div_ded = None
    if div:
        law += ["s.5", "s.8", "s.150", "Division III of Part I of the First Schedule"]
        fact("Dividend received", E._rs(div))
        if dividend_rate in (None, ""):
            drate = 15.0
            assumptions.append("Dividend rate 15% — the general case, Division III of Part I clause (b); 7.5% for "
                               "IPP pass-through dividends, 25% where the company paid no tax (clause (d)), 0% / "
                               "35% for SPV dividends (clause (c))")
        else:
            drate = float(dividend_rate)
            if drate not in DIVIDEND_RATES:
                raise E.EngineError("dividend_rate must be one of the Division III rates: "
                                    + ", ".join(f"{r:g}%" for r in sorted(DIVIDEND_RATES)))
            fact("Dividend rate (Division III of Part I)", f"{drate:g}%")
        div_tax = E.rupees(div * drate / 100)
        working.append(f"Dividend tax s.5 = {drate:g}% × {E._rs(div)} = {E._rs(div_tax)} "
                       "(final under s.8(1): not in taxable income)")
        withholding["dividend (s.150)"] = {"expected": E.rupees(div_tax * (1 if atl_eff else 2)),
                                           "confirmed": None, "assumed": None}
        div_ded = _num(tax_deducted_dividend, "Tax deducted from dividend")
        if div_ded is not None:
            withholding["dividend (s.150)"]["confirmed"] = div_ded
            fact("Tax deducted from dividend (s.150, confirmed)", E._rs(div_ded))
            div_settled = min(div_ded, div_tax)
            div_excess = max(0, div_ded - div_tax)
            if div_excess:
                working.append(f"Deducted {E._rs(div_ded)} is more than the s.5 tax: the excess {E._rs(div_excess)} "
                               "is adjustable when the return is filed (s.169(4), Tenth Schedule rule 4)")
        decisions.append({"income": "Dividend", "regime": "final (s.5 / s.8(1))",
                          "basis": "s.5(1)-(2): tax on the gross dividend at Division III of Part I; s.8(1): a "
                                   "final tax, not chargeable under any head, no expenses, no credits"})
        components.append({"income": "Dividend (s.5)", "amount": div, "regime": "final", "tax": div_tax,
                           "deducted": div_ded})

    # ── Batch 31: capital gains — tax from the CGT calculators, a separate block ──
    cg = _num(capital_gain, "Capital gain") or 0
    cg_tax = _num(capital_gains_tax, "Capital gains tax")
    if cg and cg_tax is None:
        conditional = True
        missing.append("Capital gains tax: work it out with calculate_cgt_property / calculate_cgt_securities "
                       "(needs acquisition date, cost and disposal date) and pass capital_gains_tax")
    cg_tax = E.rupees(cg_tax or 0)
    if cg or cg_tax:
        law += ["s.37", "s.37A"]
        fact("Capital gain", E._rs(cg) if cg else "not given")
        if cg_tax:
            fact("Capital gains tax (from the CGT calculator)", E._rs(cg_tax))
            working.append(f"Capital gains tax (s.37(1A) / s.37A, separate block, from the CGT calculator) = "
                           f"{E._rs(cg_tax)}")
        decisions.append({"income": "Capital gains", "regime": "separate block (s.37(1A) / s.37A)",
                          "basis": "property and securities gains are taxed at Division VIII / VII rates, apart "
                                   "from the slab income"})
        components.append({"income": "Capital gains", "amount": cg, "regime": "separate", "tax": cg_tax or None})

    # ── normal regime: salary + business (+ exports out of final tax) ─────────
    other_normal = bp + rent_income + export_normal + pod_normal + oth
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
            # Batch 44: the 75% line in rupees, so an answer that quotes it is backed by the calculator
            working.append(f"75% test: salary {E._rs(salary)} of taxable income {E._rs(normal_income)} = {share:.1f}%; "
                           f"75% of taxable income = {E._rs(E.rupees(normal_income * 0.75))}")
        table = slabs.get(rate_type) if isinstance(slabs, dict) else slabs
        table = table if table is not None else E._load_slabs(rate_type, tax_year)
        tax, slab = E.slab_tax(normal_income, table)
        working.append(f"Taxable income (normal regime) = {E._rs(salary)} salary + {E._rs(other_normal)} other "
                       f"= {E._rs(normal_income)}")
        if slab and slab[2]:
            # Batch 39: name the slab band, as calculate_income_tax does, so its limits come from the calculator
            band = f"{E._rs(slab[0])} – {E._rs(slab[1])}" if slab[1] is not None else f"above {E._rs(slab[0])}"
            working.append(f"Slab {band}: {E._rs(slab[4])} + {slab[2] * 100:g}% of income above {E._rs(slab[3])}")
            working.append(f"{E._rs(slab[4])} + {slab[2] * 100:g}% × ({E._rs(normal_income)} − {E._rs(slab[3])}) "
                           f"= {E._rs(tax)}")
        else:
            working.append("Within the 0% band → Rs 0")
        law.append(("Clause (2)" if rate_type == "salary" else "Clause (1)")
                   + " of Division I of Part I of the First Schedule")
        se = E.surcharge_eligibility(tax_year, taxpayer, salary, normal_income)
        if se["applies"]:
            law.append("s.4AB")
            surcharge = E.rupees(tax * se["rate"])
            working.append(f"Surcharge s.4AB {se['rate'] * 100:g}% × {E._rs(tax)} = {E._rs(surcharge)} ({se['reason']})")
        elif normal_income > E.SURCHARGE_THRESHOLD:
            law.append("s.4AB")
            working.append(f"No s.4AB surcharge: {se['reason']}")
        decisions.append({"income": "Surcharge (s.4AB)", "regime": "charged" if se["applies"] else "not charged",
                          "basis": se["reason"]})
        components.append({"income": "Normal-regime income", "amount": normal_income, "regime": "normal",
                           "rates": rate_type, "tax": tax + surcharge})

    # ── minimum tax on profit on debt above Rs 5 million (s.151(3)) ─────────
    minimum_extra = 0
    if pod_min and normal_income:
        share_tax = E.rupees(tax * pod_normal / normal_income)
        working.append(f"Normal tax attributable to profit on debt = {E._rs(tax)} × {E._rs(pod_normal)} / "
                       f"{E._rs(normal_income)} = {E._rs(share_tax)}")
        if pod_deductible > share_tax:
            minimum_extra = pod_deductible - share_tax
            working.append(f"s.151(3) minimum tax: tax deductible {E._rs(pod_deductible)} is more, so the extra "
                           f"{E._rs(minimum_extra)} is payable as minimum tax")
        else:
            working.append(f"s.151(3) minimum tax {E._rs(pod_deductible)} (deductible at the schedule rate) is "
                           "not more than that share: no extra tax")
        assumptions.append("Minimum tax on profit on debt (tax deductible under s.151 at the schedule rate) "
                           "compared with the normal tax attributable to it (proportionate share)")

    # ── super tax s.4C ───────────────────────────────────────────────────────
    super_tax = 0
    income_4c = normal_income + (pod if pod and pod <= POD_7B_LIMIT else 0) + export_final + div + cg
    if income_4c and ty >= 2022:
        try:
            st = E.super_tax_4c(income_4c, tax_year)
            super_tax = st["result"]["super_tax"]
            working.append(f"Super tax s.4C on income {E._rs(income_4c)} (taxable income + profit on debt + "
                           f"final-tax receipts, s.4C(2)): {st['result']['rate_percent']:g}% = {E._rs(super_tax)}")
            if super_tax:
                law.append("s.4C")
        except E.EngineError:
            pass
        if export_final:
            assumptions.append("For s.4C, final-tax export receipts are counted in full (imputable income, "
                               "s.4C(2)(iii), may be lower) — matters only near the super tax thresholds")

    # ── liability, credits and balance ───────────────────────────────────────
    ded_sal = _num(tax_deducted_salary, "Tax deducted from salary")       # confirmed, or None
    if salary:
        withholding["salary (s.149)"] = {"expected": None, "confirmed": ded_sal, "assumed": None}
    payable_missing = []
    if salary and ded_sal is None:
        payable_missing.append("Tax deducted by the employer under s.149 (from the salary certificate)")
    if pod and not pod_ded_known:
        payable_missing.append("Tax deducted by the bank under s.151 (deduction certificate)")
    if rent and wht_rent is None:
        payable_missing.append("Tax deducted from rent by the withholding agent under s.155 (0 if none was deducted)")
    if exports and wht_exports is None:
        payable_missing.append("Tax deducted by the bank from export proceeds under s.154A (bank certificate)")
    if div and div_ded is None:
        payable_missing.append("Tax deducted from the dividend under s.150 (dividend warrant / certificate)")
    other_adj = _num(other_adjustable_tax, "Other adjustable tax") or 0
    normal_total = tax + surcharge
    total_liability = normal_total + final_tax + minimum_extra + pod_sep_tax + super_tax + div_tax + cg_tax
    final_settled = (E.rupees(min(wht_exports, final_tax)) if wht_exports is not None else None) if export_final else 0
    final_short = final_tax - (final_settled or 0)
    pod_credit = d if pod and d is not None else 0
    adjustable = E.rupees((ded_sal or 0) + export_adjustable + other_adj + pod_credit + (wht_rent or 0) + div_excess)
    confirmed = E.rupees(sum(w["confirmed"] for w in withholding.values() if w["confirmed"] is not None) + other_adj)
    expected = E.rupees(sum(w["expected"] for w in withholding.values() if w["expected"] is not None))
    still_due = normal_total + minimum_extra + pod_sep_tax + super_tax + final_short + (div_tax - div_settled) + cg_tax
    balance = E.rupees(still_due - adjustable)
    payable_known = not payable_missing
    if payable_known:
        working.append(f"Balance = tax still due {E._rs(still_due)} − adjustable tax deducted {E._rs(adjustable)} = "
                       f"{E._rs(balance)}" + (" (refundable)" if balance < 0 else ""))
    else:
        working.append("Balance payable / refund not worked out: the tax actually deducted is not confirmed "
                       "(expected deductions are not credited)")
    if final_settled:
        working.append(f"Final tax {E._rs(final_settled)} already settled by the bank deduction on exports")

    liability_status = "conditional" if (conditional or missing) else "exact"
    status = liability_status
    return {
        "result": {"tax_year": tax_year, "status": status,
                   "liability_status": liability_status,
                   "payable_status": "determined" if payable_known else "undetermined",
                   "normal_taxable_income": round(normal_income), "rates_used": rate_type,
                   "normal_tax": tax, "surcharge": surcharge, "final_tax": final_tax,
                   "minimum_tax_extra": minimum_extra, "separate_block_tax": pod_sep_tax, "super_tax": super_tax,
                   "dividend_tax": div_tax, "capital_gains_tax": cg_tax,
                   "total_tax_liability": total_liability,
                   "tax_liability": total_liability,
                   "withholding": withholding,
                   "expected_withholding": expected,
                   "confirmed_withholding": confirmed,
                   "assumed_withholding": None,
                   "withholding_complete": payable_known,
                   "export_tax_deducted": wht_exports, "profit_on_debt_tax_deducted": d if pod else None,
                   "final_tax_settled": final_settled,
                   "adjustable_credits": adjustable,
                   "remaining_payable": (balance if balance > 0 else 0) if payable_known else None,
                   "potential_refund": (-balance if balance < 0 else 0) if payable_known else None,
                   "balance_payable": (balance if balance > 0 else 0) if payable_known else None,
                   "refundable": (-balance if balance < 0 else 0) if payable_known else None,
                   **E.composition("aop" if taxpayer == "aop" else ("salary" if salary else "business"),
                                   salary, other_normal, rate_type or ("aop" if taxpayer == "aop" else "business"),
                                   heads={"business": bp, "rental": rent_income, "other_sources": oth,
                                          "profit_on_debt": pod_normal or
                                          (pod if pod else 0), "exports": export_normal,
                                          "exports_final": exports if exports and not export_normal else 0,
                                          "dividend": div, "capital_gains": cg or cg_tax}),
                   "rates_used": rate_type,
                   **({"alternatives": alternatives} if alternatives else {})},
        "missing_for_balance": payable_missing,
        **({"unrecognised_inputs": unknown_inputs, "warnings": warnings} if unknown_inputs else {}),
        **({"conditions_154A": conditions_154A, "law_evidence": evidence} if exports else {}),
        "regime_decisions": decisions,
        "components": components,
        "confirmed_facts": facts,
        "assumptions": assumptions,
        "missing": missing,
        "working": working,
        "law": sorted(set(law), key=law.index),
        "tax_nature": {"type": "profile", "why": "Each income under its own regime; final tax kept out of "
                                                 "taxable income (s.169) but declared in the return."},
        "notes": (["Liability is CONDITIONAL: present the figures as depending on the assumptions / missing items."]
                  if status == "conditional" else
                  ["The TOTAL TAX LIABILITY is complete (exact). Only the balance payable / refundable waits for the "
                   "tax deducted listed in missing_for_balance — do not call the liability conditional for that."]
                  if payable_missing else []) + [
            "State total_tax_liability exactly as returned; never add tax deducted to the liability."]
                 + (["Tell the user plainly which inputs were NOT included (see warnings) and that the tax may be "
                     "understated; do not present the figure as complete."] if unknown_inputs else []),
    }


SCHEMA = {
    "name": "calculate_tax_profile",
    "description": "Whole-year income tax for an individual or AOP with several incomes (salary, business, "
                   "s.154A exports, rent s.15 / s.15A, profit on debt s.7B / s.151, s.4AB surcharge, s.4C super tax): decides the regime of each income (normal / final), applies the 75% salary "
                   "test, s.154A(2)/(3) conditions (no non-ATL increase for s.154A, Tenth Schedule rule 10(ca)), s.4AB surcharge, credits and the "
                   "balance payable. Returns confirmed facts, assumptions and missing information. Facts already "
                   "saved for this chat are used automatically; pass only what the user gave or changed.",
    "input_schema": {"type": "object", "properties": {
        "tax_year": {"type": "string", "description": "e.g. 2026-2027"},
        "taxpayer": {"type": "string", "enum": ["individual", "aop"]},
        "salary_income": {"type": "number"},
        "business_profit": {"type": "number", "description": "taxable business profit, if known"},
        "business_receipts": {"type": "number", "description": "gross receipts, if profit is not known"},
        "business_expenses": {"type": "number"},
        "export_proceeds": {"type": "number", "description": "s.154A proceeds from exporting computer software / IT / "
                            "IT-enabled SERVICES only. Never put exports of GOODS (garments, rice, any product) here: "
                            "they are s.154, 1.25% minimum tax (tax_regime 154) — Batch 48"},
        "exports_are_goods": {"type": "boolean", "description": "true if the export proceeds are from goods (s.154)"},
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
        "profit_on_debt": {"type": "number", "description": "gross bank / NSS / securities profit for the year"},
        "profit_on_debt_source": {"type": "string", "enum": ["bank", "government_security", "other"]},
        "tax_deducted_profit_on_debt": {"type": "number", "description": "s.151 tax deducted by the bank"},
        "rental_income": {"type": "number", "description": "gross rent received / receivable for the year (s.15)"},
        "other_income": {"type": "number", "description": "income from other sources taxed at normal rates (s.39), "
                         "e.g. a gift or loan that is income under s.39(3) / s.39(1)(Ia)"},
        "dividend_income": {"type": "number", "description": "gross dividend received (s.5, final under s.8(1))"},
        "dividend_rate": {"type": "number", "description": "Division III of Part I rate in %: 15 (general), 7.5 "
                          "(IPP pass-through), 25 (company paid no tax), 0 / 35 (SPV); omit for 15"},
        "tax_deducted_dividend": {"type": "number", "description": "s.150 tax deducted from the dividend"},
        "capital_gain": {"type": "number", "description": "capital gain of the year (property or securities)"},
        "capital_gains_tax": {"type": "number", "description": "the tax from calculate_cgt_property / "
                              "calculate_cgt_securities (a separate block)"},
        "property_expenses": {"type": "number", "description": "other s.15A deductions the user gives (insurance, "
                                                               "local taxes, mortgage profit ...); the 1/5 repairs "
                                                               "allowance is applied automatically"},
        "tax_deducted_rent": {"type": "number", "description": "s.155 tax deducted by the withholding agent"},
        "hypothetical": {"type": "boolean", "description": "true for a 'what if ...' question: works on a copy, "
                                                           "the user's confirmed facts stay unchanged"},
        "scenario": {"type": "string", "description": "what-if branch name to create / continue"},
        "switch_to": {"type": "string", "description": "'base' = back to the user's real facts"}},
        "required": []},
}
_CONTROL = ("hypothetical", "scenario", "switch_to")
FACT_KEYS = [k for k in SCHEMA["input_schema"]["properties"] if k not in _CONTROL]