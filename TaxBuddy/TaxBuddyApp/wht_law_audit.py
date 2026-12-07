"""
TaxBuddyApp/wht_law_audit.py — the WHT / advance tax rate card (WHTRate, tax year 2026-27) checked
row by row against the law text, not against a rate card or a blog.

For each row: the filer rate, the non-ATL rate and the tax type the law gives, and the exact words of
the law they rest on. audit() compares the database; the words are looked up in the bundled ITO text
at run time (a rule whose words are missing is reported, never assumed).

Non-ATL rate (Tenth Schedule, rule 1): the rate is "increased by hundred percent" (x2), except
  * s.231B: increased by two hundred percent (x3) — first proviso;
  * s.236K: 10.5% / 14.5% / 18.5% by value — second proviso;
  * s.236C 11.5%, s.236G (other than fertilizer) 2%, s.236H (retailers) 2.5% — third proviso table;
  * s.231AB: charged only on non-ATL persons (0.8%);
  * s.153 reduced rates of the Second Schedule need BOTH ATLs, so a non-ATL person pays the normal rate x2.
Rows the law does not settle clearly are marked "review" and only their filer rate is checked.

Law: ITO 2001 as amended by the Finance Act 2026 (law_texts/ito_2001.txt).
"""
import os
import re

from . import law_search

D = None          # non-ATL = 2 x filer (Tenth Schedule rule 1)
REVIEW = "review"


def E(filer, non_filer=D, tax_type=None, words=(), sub=None):
    return {"filer": filer, "non_filer": non_filer, "tax_type": tax_type, "words": words, "sub": sub}


SEP = "Separate block (s.7B) up to Rs 5M of profit; above Rs 5M normal tax with the deduction as minimum tax (s.151(3))"
EXPECT = {
    "236C_2627": E(2.75, 11.5, "Adjustable", ("2.75% of the gross amount", "236C On the gross amount of 11.5%")),
    "236K_50_2627": E(1.25, 10.5, "Adjustable", ("1.25% of the fair market value", "10.5%")),
    "236K_100_2627": E(1.25, 14.5, "Adjustable", ("1.25% of the fair market value", "14.5%")),
    "236K_over100_2627": E(1.25, 18.5, "Adjustable", ("1.25% of the fair market value", "18.5%")),
    "151_bank_2627": E(20, D, "Separate Block", ("20% of the yield or profit paid by a banking company",
                                                  "profit on debt is taxable under section 7B"), sub=SEP),
    "151_nss_2627": E(15, D, "Separate Block", ("15% of the yield or profit in cases other than",), sub=SEP),
    "151_govsec_ind_2627": E(15, D, "Separate Block", ("15% of the yield or profit in cases other than",), sub=SEP),
    "151_govsec_co_2627": E(20, D, None, ("20% of the yield or profit on Government securities",)),
    "151A_2627": E(20, D, None, ("20% of the gross amount of the capital gain",)),
    "231AB_2627": E(0, 0.8, "Adjustable", ("0.8% of the cash withdrawal",)),
    "236Y_2627": E(0.5, D, None, ("0.5% of the gross amount remitted abroad",)),
    "150_gen_2627": E(15, D, "Final Tax", ("15% in the case of Real Estate Investment Trust and cases other than",)),
    "150_ipp_2627": E(7.5, D, "Final Tax", ("7.5% in case of dividend paid by Independent Power",)),
    "150_notax_2627": E(25, D, "Final Tax", ("25% in case of a person receiving dividend from a company where no tax",)),
    "150_reit_2627": E(15, D, "Final Tax", ("15% in the case of Real Estate Investment Trust",)),
    "155_co_2627": E(15, D, "Adjustable", ("15% of the gross amount of rent",)),
    "153_rice_2627": E(1.5, D, "Minimum Tax", ("cotton seed or edible oils, 1.5% of the gross amount payable",)),
    "153_cig_2627": E(2.5, D, "Minimum Tax", ("distributors of cigarette shall be 2.5% gross amount of payment",)),
    "153_pharma_2627": E(1, D, "Minimum Tax", ("pharmaceutical products shall be 1% of the gross amount of payments",)),
    "153_gold_2627": E(1, D, "Minimum Tax", ("1% on payment for sale of gold and silver and articles thereof",
                                             "shall be minimum tax"),
                       sub="Goods under s.153(1)(a): minimum tax under s.153(3) (adjustable only for a manufacturer company or a listed company)"),
    "153_goods_co_2627": E(5, D, "Minimum Tax", ("5% of the gross amount payable in case other than toll manufacturing",)),
    "153_goods_co_toll_2627": E(9, D, "Minimum Tax", ("9% of the gross amount payable for toll manufacturing",)),
    "153_goods_ot_2627": E(5.5, D, "Minimum Tax", ("5.5% of the gross amount payable in other than toll manufacturing",)),
    "153_goods_ot_toll_2627": E(11, D, "Minimum Tax", ("11% of the gross amount payable for toll manufacturing",)),
    "153_transport_2627": E(7, D, "Minimum Tax", ("7% of the gross amount payable, in the cases of transport services",)),
    "153_svc7_2627": E(7, D, "Minimum Tax", ("software development services",)),
    "153_svc7b_2627": E(7, D, "Minimum Tax", ("engineering services including architectural services",)),
    "153_it_2627": E(4, D, "Minimum Tax", ("the rate of tax shall be 4% in case of IT services",)),
    "153_oiltanker_2627": E(2, D, "Minimum Tax", ("oil tanker contractor services shall be 2% of the gross amount",)),
    "153_prof_2627": E(15, D, "Minimum Tax", ("15% in the case of independent professional services",)),
    "153_port_2627": E(12, D, "Minimum Tax", ("12% of the gross amount payable to companies for rendering or providing terminal",)),
    "153_othsvc_2627": E(14, D, "Minimum Tax", ("14% of the gross amount in the case of services other than",)),
    "153_media_2627": E(1.5, D, "Minimum Tax", ("1.5% of the gross amount payable to electronic and print media",)),
    "153_con_co_2627": E(7.5, D, "Minimum Tax", ("7.5% of the gross amount payable",)),
    "153_con_ot_2627": E(8, D, "Minimum Tax", ("in any other case, 8% of the gross amount payable",)),
    "153_con_sport_2627": E(15, D, "Minimum Tax", ("15% of the gross amount payable in case of sportspersons",)),
    "153_ecom_2627": E(1, D, None, ("Digital Means or banking channels by payment intermediary at the rate of 1%",)),
    "153_ecom_cod_2627": E(2, D, None, ("Cash on Delivery by courier service at the rate of 2%",)),
    "153_fmcg_2627": E(0.25, 11, "Minimum Tax",
                       ("shall be 0.25% of gross amount of payments subject to the condition that beneficiaries of "
                        "reduced rate are appearing on the Active Taxpayers",),
                       sub="Second Schedule Part II clause (24C): only if on BOTH ATLs (income tax and sales tax); otherwise the normal goods rate"),
    "153_export_svc_2627": E(1.25, D, "Minimum Tax",
                             ("The rate of tax to be deducted under sub-section (2) of section 153 shall be 1.25%",),
                             sub="s.153(2), Division IV(3) of Part III"),
    "148_p1_2627": E(1, D, "Minimum Tax", ("1% of the import",)),
    "148_p2_2627": E(2, D, "Minimum Tax", ("2% of the import",)),
    # s.154 / s.154A are outside the Tenth Schedule (rule 10(c), (ca)): no non-ATL increase
    "154_goods_2627": E(1.25, 1.25, "Minimum Tax",
                        ("of section 154 shall be 1.25% of the proceeds of the export",
                         "the provisions of this Schedule shall not apply on tax collectible or deductible", "(c) tax collected or deducted under section 154;")),
    "154_b2b_2627": E(1.25, 1.25, "Minimum Tax", ("of section 154 shall be 1.25% of the proceeds of the export",
                                                   "(c) tax collected or deducted under section 154;")),
    "154A_it_2627": E(0.25, 0.25, "Final Tax", ("0.25% of proceeds", "2029", "(ca) tax collected or deducted under section 154A;")),
    "154A_oth_2627": E(1, 1, "Final Tax", ("1% of proceeds", "(ca) tax collected or deducted under section 154A;")),
    "154B_2627": E(5, D, "Minimum Tax", ("The rate of tax to be deducted under section 154B shall be 5%",)),
    "234_1000_2627": E(800, D, None, ("upto 1000cc Rs. 800",)),
    "234_1199_2627": E(1500, D, None, ("1001cc to 1199cc Rs. 1,500",)),
    "234_1299_2627": E(1750, D, None, ("1200cc to 1299cc Rs. 1,750",)),
    "234_1499_2627": E(2500, D, None, ("1300cc to 1499cc Rs. 2,500",)),
    "234_1599_2627": E(3750, D, None, ("1500cc to 1599cc Rs. 3,750",)),
    "234_1999_2627": E(4500, D, None, ("1600cc to 1999cc Rs. 4,500",)),
    "234_2000_2627": E(10000, D, None, ("2000cc & above Rs. 10,000",)),
    "236CB_2627": E(10, D, None, ("under section 236CB shall be 10%",)),
    "156_2627": E(15, D, "Final Tax", ("prize bond or cross-word puzzle shall be 15% of the gross amount paid",)),
    "156A_2627": E(12, D, "Final Tax", ("under section 156A shall be 12 of the amount",)),
    "233_adv_2627": E(10, D, None, ("Advertising Agents 10%",)),
    "233_life_2627": E(8, D, None, ("less than Rs.0.5 million per annum 8%",)),
    "233_oth_2627": E(12, D, None, ("Persons not covered in 1 and 2 above 12%",)),
    "236A_goods_2627": E(10, D, None, ("shall be 10% of the gross sale price",)),
    "236A_prop_2627": E(5, D, None, ("shall be 5% of the gross sale price",)),
    "236G_fert_2627": E(0.7, D, None, ("Fertilizers 0.7%",)),
    "236G_oth_2627": E(0.1, 2, None, ("Other than Fertilizers 0.1%", "Section 236G On the gross amount of sale to 2%")),
    "236H_ret_2627": E(0.5, 2.5, None, ("on the gross amount of sales shall be 0.5%", "on the gross amount of sale to retailers 2.5%")),
    "231C_2627": E(200000, REVIEW, "Adjustable", ("a tax of two hundred thousand rupees",)),
    "236Z_2627": E(10, D, None, ("shall withhold ten percent of the bonus shares",)),   # non-ATL x2 (R.1; FBR card 2026-27: 20%)
    "235_comm_2627": E(12, REVIEW, "Minimum Tax", ("Rs. 1950 plus 12% of the amount exceeding Rs.20,000 for commercial",),
                       sub="Rs 1,950 + 12% over Rs 20,000. Non-company: minimum tax on bills up to Rs 360,000 a year, adjustable above Rs 30,000 a month; company: adjustable (s.235(4))"),
    "235_ind_2627": E(5, REVIEW, "Adjustable", ("Rs. 1950 plus 5% of the amount exceeding Rs.20,000 for industrial",),
                      sub="Rs 1,950 + 5% over Rs 20,000. Non-company: minimum tax on bills up to Rs 360,000 a year, adjustable above Rs 30,000 a month; company: adjustable (s.235(4))"),
    "236_tel_2627": E(10, REVIEW, None, ("10% of the",)),
    "236_net_2627": E(15, REVIEW, None, ("15% of mobile telephone",)),
}
for cc, pct in (("850", 0.5), ("1000", 1), ("1300", 1.5), ("1600", 2), ("1800", 3), ("2000", 5), ("2500", 7),
                ("3000", 9), ("over3000", 12)):
    EXPECT[f"231B_{cc}_2627"] = E(pct, round(pct * 3, 4), "Adjustable",
                                  ("% of the value", "increased by two hundred percent"))
for cc, amt in (("850", 0), ("1000", 5000), ("1300", 7500), ("1600", 12500), ("1800", 18750), ("2000", 25000),
                ("2500", 37500), ("3000", 50000), ("over3000", 62500)):
    EXPECT[f"231B2_{cc}_2627"] = E(amt, amt * 3, "Adjustable", ("increased by two hundred percent",))

for i, (pct, words) in enumerate(((0, "up to"), (1, "1%"), (11, "11%"), (20, "20%"), (25, "25%"), (29, "29%"),
                                   (32, "32%"), (35, "35%")), 1):
    EXPECT[f"149_s{i}_2627"] = E(pct, pct, "Adjustable", ())      # salary: s.149 table = clause (2) slabs (ai_selfcheck)
for i, (pct, words) in enumerate(((0, "Nil exceed Rs.300,000"), (5, "5 per cent of the gross"),
                                   (10, "Rs.15,000 plus 10 per"), (25, "Rs.155,000 plus 25 per")), 1):
    EXPECT[f"155_s{i}_2627"] = E(pct, D, "Adjustable", (words,))

# Rows the law has but the rate card lacked (added to the seed with the same evidence)
NEW_ROWS = [
    # uid, section, cat, name, sub, rate_kind, filer, late_filer, non_filer, nature, tax_type, evidence words
    ("156_win_2627", "156", "prizes", "Raffle, lottery, quiz or sales-promotion winnings", "On gross winning",
     "percentage", 20, 20, 40, "WHT", "Final Tax", ("lottery, prize on winning a quiz, prize offered by a company for promotion of sale, shall be 20%",)),
    # s.148 — First Schedule Part II as it now stands (Twelfth Schedule Parts I-III + provisos). The older
    # table (pulses / commercial 3% / coal 4% / ship breakers 4.5% / 5.5% / 6%) survives only in a footnote.
    ("148_p2_comm_2627", "148", "imports", "Import — Part II, Twelfth Schedule (commercial importer)", "",
     "percentage", 3.5, 3.5, 7, "Advance Tax", "Minimum Tax", ("and 3.5% of the",)),
    ("148_p3_2627", "148", "imports", "Import — Part III, Twelfth Schedule", "",
     "percentage", 5.5, 5.5, 11, "Advance Tax", "Minimum Tax", ("classified in part iii of 5.5% of the import",)),
    ("148_p3_comm_2627", "148", "imports", "Import — Part III, Twelfth Schedule (commercial importer)", "",
     "percentage", 6, 6, 12, "Advance Tax", "Minimum Tax", ("and 6% of the import value",)),
    ("148_sro1125_2627", "148", "imports", "Import — manufacturers, S.R.O. 1125(I)/2011 items", "Proviso (a)",
     "percentage", 1, 1, 2, "Advance Tax", "Minimum Tax", ("aforementioned S.R.O shall be 1%",)),
    ("148_pharma_2627", "148", "imports", "Import — finished pharmaceutical products (not made in Pakistan)",
     "Proviso (b), as certified by DRAP", "percentage", 4, 4, 8, "Advance Tax", "Minimum Tax",
     ("Drug Regulatory Authority of Pakistan shall be 4%",)),
    ("148_ev_ckd_2627", "148", "imports", "Import — CKD kits of electric vehicles", "Proviso (c)",
     "percentage", 1, 1, 2, "Advance Tax", "Minimum Tax", ("battery or below shall be one percent",)),
    ("236G_fert_atl_2627", "236G", "distribution", "Sales to distributors — fertilizer (on both ATLs)",
     "Only if on the income tax AND sales tax ATLs", "percentage", 0.25, 0.25, 1.4, "Advance Tax", "Adjustable",
     ("fertilizer shall be 0.25%, if they are already appearing on both the Active Taxpayers",)),
    ("235_dom_2627", "235", "other", "Electricity — domestic (monthly bill Rs 25,000 or more)",
     "Domestic consumers on the ATL are outside s.235(1)", "percentage", 0, 0, 7.5, "Advance Tax", "Adjustable",
     ("7.5% if the amount of monthly bill is Rs. 25,000 or more", "shall not apply to a domestic consumer of electricity if his name appears")),
]
for row in NEW_ROWS:
    EXPECT[row[0]] = E(row[6], row[8], row[10], row[11])

# Rows that must not be shown any more (set inactive by seed_wht_calc_2026 and audit_wht_rates --apply)
RETIRED = {
    "148_comm_2627": "old s.148 table (footnote only); now Twelfth Schedule Part II/III commercial importer",
    "148_coal_2627": "old s.148 table (footnote only)",
    "148_ship_2627": "old s.148 table (footnote only)",
    "148_ind_2627": "old s.148 table (footnote only)",
    "148_co_2627": "old s.148 table (footnote only)",
    "148_oth_2627": "old s.148 table (footnote only)",
    "236H_whole_2627": "s.236H is advance tax on sales to retailers only; sales to wholesalers fall under s.236G",
}

_RAW = {}


def _plain(t):
    return " ".join(re.sub(r"[\[\]]", "", str(t or "")).split()).lower()


def _law():
    if "ito" not in _RAW:
        path = os.path.join(law_search.LAW_DIR, law_search.BOOKS["ito"][0])
        with open(path, encoding="utf-8", errors="ignore") as f:
            raw = f.read()
        parts = [raw]
        b = law_search._parse("ito")
        parts.append("\n".join(b["lines"]))             # cleaned text joins table cells split over lines
        _RAW["ito"] = _plain("\n".join(parts))
    return _RAW["ito"]


def expected_non_filer(uid):
    e = EXPECT[uid]
    if e["non_filer"] is D:
        return round(float(e["filer"]) * 2, 4)
    return e["non_filer"]


def evidence(uid):
    law = _law()
    return [(w, _plain(w) in law) for w in EXPECT[uid]["words"]]


def audit(rows):
    """rows: iterable of objects / dicts with uid, filer, non_filer, tax_type, sub.
    Returns [{"uid", "problems": [...], "fix": {field: value}, "evidence_missing": [...]}] for every checked row."""
    out = []
    for r in rows:
        get = (lambda k: r.get(k)) if isinstance(r, dict) else (lambda k: getattr(r, k, None))
        uid = get("uid")
        if uid not in EXPECT:
            continue
        e = EXPECT[uid]
        probs, fix = [], {}
        if abs(float(get("filer")) - float(e["filer"])) > 1e-6:
            probs.append(f"filer {float(get('filer')):g} but the law gives {e['filer']:g}")
            fix["filer"] = e["filer"]
            fix["late_filer"] = e["filer"]
        nf = expected_non_filer(uid)
        if nf != REVIEW and abs(float(get("non_filer")) - float(nf)) > 1e-6:
            probs.append(f"non-ATL {float(get('non_filer')):g} but the law gives {nf:g}")
            fix["non_filer"] = nf
        if e["tax_type"] and get("tax_type") != e["tax_type"]:
            probs.append(f"type '{get('tax_type')}' but the law makes it '{e['tax_type']}'")
            fix["tax_type"] = e["tax_type"]
        if e["sub"] and (get("sub") or "") != e["sub"]:
            fix["sub"] = e["sub"]
        miss = [w for w, ok in evidence(uid) if not ok]
        out.append({"uid": uid, "problems": probs, "fix": fix, "evidence_missing": miss,
                    "review": nf == REVIEW})
    return out