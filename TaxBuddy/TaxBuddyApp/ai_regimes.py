"""
TaxBuddyApp/ai_regimes.py — the tax regime of each withholding / charging provision, with its own
carry-forward, refund and adjustment rule, and the statutory words it rests on.

Why: answers generalised one provision's rule to another (e.g. the s.113 two-year carry forward applied
to s.153 minimum tax, or a s.236C deduction called final). Each entry here is ONE provision; nothing is
inherited from another. regime() reads the quoted words from the law text at run time and reports any
that are missing, so a rule never stands on a quote that is not in the current text.

Regimes: final, minimum, adjustable, separate block, exempt, normal.
Law: ITO 2001 as amended by the Finance Act 2026 (law_texts/ito_2001.txt).
"""
import re

from . import law_search

REGIMES = {
    "169": dict(regime="final", provision="s.169 (final tax)",
                rule="Income is not chargeable under any head and is kept out of taxable income; no expenses, "
                     "allowances or tax credits against it; the tax deducted is the final liability on it.",
                carry_forward="None.", refund="Only of tax deducted in excess of the final liability.",
                quote=("ito", "169", "the income shall not be chargeable to tax under any head of income")),
    "113": dict(regime="minimum", provision="s.113 (minimum tax on turnover)",
                rule="Company, PE, and individual / AOP with turnover of Rs 100 million or more: tax is at least "
                     "the turnover percentage.",
                carry_forward="Excess of minimum tax over normal tax is carried forward and adjusted against the "
                              "normal tax liability of the next TWO tax years (s.113(2)(c), second proviso).",
                refund="No refund of the minimum tax.",
                quote=("ito", "113", "two tax years immediately succeeding")),
    "153": dict(regime="minimum", provision="s.153(3) (payments for goods, services and contracts to a resident)",
                rule="Tax deductible is minimum tax on that income; adjustable instead for goods sold by a "
                     "manufacturer company or a listed company, and for contracts of a listed company.",
                carry_forward="None — s.153 has no carry-forward rule (do not borrow s.113's).",
                refund="No refund of the minimum tax; tax deducted above it where it is adjustable is refundable "
                       "under s.168 / s.170.",
                quote=("ito", "153", "shall be minimum tax")),
    "151": dict(regime="minimum / separate", provision="s.151 (profit on debt)",
                rule="Individual / AOP with profit on debt not over Rs 5 million: taxed separately under s.7B and "
                     "the deduction settles that tax (not minimum, s.151(3)(b)); above Rs 5 million: normal head, "
                     "deduction is minimum tax; company: adjustable.",
                carry_forward="None.", refund="Excess over the s.7B tax is adjustable / refundable.",
                quote=("ito", "151", "profit on debt is taxable under section 7B")),
    "7B": dict(regime="separate block", provision="s.7B (profit on debt, individual / AOP)",
               rule="Taxed at Division IIIA of Part I, not added to taxable income (s.39(5)).",
               carry_forward="None.", refund="Tax deducted above the s.7B tax is refundable.",
               quote=("ito", "7B", "at the rate specified in Division IIIA of Part I of the First Schedule")),
    "148": dict(regime="minimum / adjustable", provision="s.148 (imports)",
                rule="Minimum tax on the importer's income from the imports (s.148(7)); NOT minimum — adjustable — "
                     "for an industrial undertaking importing for its own use, except edible oil, packaging "
                     "material, paper and paper board and plastics, which are minimum for everyone (s.148(7A)).",
                carry_forward="None.", refund="Adjustable part refundable under s.168 / s.170; no refund of the minimum part.",
                quote=("ito", "148", "shall be minimum tax on the income of the importer arising from the imports")),
    # Batch 47: export of goods — deducted by the bank (authorised dealer) when the proceeds are realised
    "154": dict(regime="minimum", provision="s.154 (export of goods)",
                rule="1.25% of the export proceeds (Division IV of Part III), deducted by the authorised dealer (bank) "
                     "on realisation of the foreign exchange (s.154(1)); also on back-to-back sales to an exporter "
                     "(s.154(3)), EPZ exports (3A), payments to indirect exporters (3B) and at customs clearance (3C). "
                     "The tax deductible is minimum tax on the income from these transactions (s.154(4)). No non-ATL "
                     "increase (Tenth Schedule rule 10(c)).",
                carry_forward="None — s.154 has no carry-forward rule (do not borrow s.113's).",
                refund="No refund of the minimum tax.",
                quote=("ito", "154", "tax on the income arising from the")),
    "154A": dict(regime="final (conditional)", provision="s.154A (export of services)",
                 rule="Final only if the s.154A(2) conditions are met and the person does not opt out (s.154A(3)); "
                      "otherwise normal business income and the deduction is adjustable.",
                 carry_forward="None.", refund="Non-ATL excess over the First Schedule rate is adjustable (s.169(4)).",
                 quote=("ito", "154A", "who opts not to be subject to final taxation")),
    "154B": dict(regime="minimum (resident) / final (non-resident without PE)",
                 provision="s.154B (social media platform revenue)",
                 rule="5% (Division IIIAB of Part III); minimum tax for a resident person; final for a "
                      "non-resident without a permanent establishment in Pakistan.",
                 carry_forward="None.", refund="No refund of the minimum tax.",
                 quote=("ito", "154B", "minimum in the case of a resident person")),
    "235": dict(regime="minimum / adjustable", provision="s.235 (electricity bills)",
                rule="Non-company: tax collected on bills up to Rs 360,000 a year is minimum tax with no refund; "
                     "tax on monthly bills above Rs 30,000 is adjustable. Company: adjustable. Domestic consumers "
                     "on the ATL are outside s.235(1).",
                carry_forward="None.", refund="No refund of the minimum part (s.235(4)(a)).",
                quote=("ito", "235", "three hundred and sixty thousand Rupees per annum")),
    "236C": dict(regime="adjustable (minimum if bought and sold in the same tax year)",
                 provision="s.236C (sale of immovable property)",
                 rule="Adjustable against the year's tax, including CGT; minimum tax where the property is "
                      "acquired and disposed of in the same tax year (proviso to s.236C(2)).",
                 carry_forward="None.", refund="Adjustable part refundable under s.168 / s.170.",
                 quote=("ito", "236C", "acquired and disposed of within the same tax year")),
    "236K": dict(regime="adjustable", provision="s.236K (purchase of immovable property)",
                 rule="Adjustable against the buyer's tax for the year.", carry_forward="None.",
                 refund="Refundable under s.168 / s.170 when credits exceed the liability.",
                 quote=("ito", "236K", "shall be adjustable")),
    "168": dict(regime="adjustable", provision="s.168 (credit for tax collected or deducted)",
                rule="Tax collected or deducted (other than final or minimum tax) is credited against the tax "
                     "for the year (s.168(1)-(2)).", carry_forward="None.",
                refund="Excess refundable: s.168(5) and s.170.",
                quote=("ito", "168", "shall be refunded to the taxpayer in accordance with section 170")),
    "149": dict(regime="adjustable", provision="s.149 (salary)",
                rule="Credited against the employee's tax for the year (s.168).", carry_forward="None.",
                refund="Excess refundable: s.168(5) and s.170 (application within three years, s.170(2)(c)).",
                quote=("ito", "168", "shall be refunded to the taxpayer in accordance with section 170")),
    "37": dict(regime="separate block", provision="s.37(1A) / s.37A (capital gains on property / securities)",
               rule="Taxed at Division VIII / Division VII of Part I, separately from other income; s.236C tax on "
                    "the sale is adjustable against it.", carry_forward="Capital losses only as s.37 / s.37A allow.",
               refund="Through s.168 / s.170 when credits exceed the liability.",
               quote=("ito", "37A", "Division VII")),
    "exempt": dict(regime="exempt", provision="s.53 and the Second Schedule",
                   rule="Part of total income (s.10(b)) but not of taxable income (s.9); may still count for rate "
                        "purposes where the Ordinance says so (e.g. s.88 for an AOP member's share).",
                   carry_forward="—", refund="—",
                   quote=("ito", "10", "income exempt from tax under any of the provisions of this Ordinance")),
}


def _plain(t):
    return " ".join(re.sub(r"[\[\]]", "", str(t or "")).split()).lower()


def evidence(entry):
    book, sec, words = entry["quote"]
    _n, text = law_search._full_text(book, sec)
    return {"source": f"{'s.' if book == 'ito' else ''}{sec}", "quote": words,
            "found": _plain(words) in _plain(text)}


def regime(provision):
    """Tool: the regime of one provision ('153', 's.113', '236C', 'exempt'), with its own carry-forward /
    refund rule and the statutory words it rests on."""
    key = re.sub(r"^(?:s\.|section)\s*", "", str(provision).strip(), flags=re.I).upper()
    key = re.match(r"(\d+[A-Z]{0,4}|EXEMPT)", key).group(1) if re.match(r"(\d+[A-Z]{0,4}|EXEMPT)", key) else key
    key = "exempt" if key == "EXEMPT" else ("37" if key in ("37", "37A") else key)
    e = REGIMES.get(key)
    if not e:
        return {"error": f"No regime entry for {provision}. Read the section (get_law_section) and use its own "
                         f"words; do not borrow another provision's carry-forward or refund rule.",
                "known": sorted(REGIMES)}
    ev = evidence(e)
    out = {k: v for k, v in e.items() if k != "quote"}
    out["evidence"] = ev
    out["law_evidence"] = [{"rule": e["provision"], "source": ev["source"], "quote": ev["quote"],
                            "found": ev["found"]}]
    out["note"] = ("Apply ONLY this provision's carry-forward / refund rule." +
                   ("" if ev["found"] else " WARNING: the quoted words were not found in the law text — "
                                           "read the section before relying on this."))
    return out


SCHEMA = {
    "name": "tax_regime",
    "description": "Regime of one provision — final, minimum, adjustable, separate block or exempt — with ITS OWN "
                   "carry-forward, refund and adjustment rule and the statutory words. Call it whenever an answer "
                   "says a tax is final / minimum / adjustable or can be refunded or carried forward. Known: "
                   + ", ".join(sorted(REGIMES)) + ".",
    "input_schema": {"type": "object", "properties": {"provision": {"type": "string"}}, "required": ["provision"]},
}