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
Batch 50: where the FBR WHT rate card 2026-27 differs from the law text, the row follows the card (owner's
decision, 20 Dec 2026) and says what the law text reads (CARD_OVER).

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
    ("235_dom_2627", "235", "other", "Electricity — domestic (monthly bill Rs 25,000 or more)",
     "Domestic consumers on the ATL are outside s.235(1)", "percentage", 0, 0, 7.5, "Advance Tax", "Adjustable",
     ("7.5% if the amount of monthly bill is Rs. 25,000 or more", "shall not apply to a domestic consumer of electricity if his name appears")),
]
for row in NEW_ROWS:
    EXPECT[row[0]] = E(row[6], row[8], row[10], row[11])

# ── Batch 49 (20 Dec 2026): rows from the FBR WHT card 2026-27 (sources/fbr_wht_rate_card_2026_27.pdf), each
#    checked against the law text. Non-ATL: Tenth Schedule rule 1 doubles; rule 10(b) leaves s.152 other than
#    (2A)(a)-(c) unchanged; rule 10(aa) leaves s.151B payouts to non-residents unchanged; rule 10(i) s.235.
B49_ROWS = [
    # s.235 commercial / industrial bills: First Schedule Part IV Division IV table (replaces 235_comm / 235_ind)
    ("235c_s1_2627", "235 (commercial)", "other", "Electricity — commercial: bill up to Rs 500", "Nil",
     "slab", 0, 0, 0, "Advance Tax", "Minimum Tax", ("upto rs. 500 rs. 0",), 0, 500, 0),
    ("235c_s2_2627", "235 (commercial)", "other", "Electricity — commercial: bill Rs 501–20,000",
     "10% of the whole bill (Rs 50 base + 10% above Rs 500)", "slab", 10, 10, 10, "Advance Tax", "Minimum Tax",
     ("exceeds rs. 500 but 10% of the amount",), 501, 20000, 50),
    ("235c_s3_2627", "235 (commercial)", "other", "Electricity — commercial: bill above Rs 20,000",
     "Rs 1,950 + 12% above Rs 20,000. Non-company: minimum tax on bills up to Rs 360,000 a year, adjustable above "
     "Rs 30,000 a month; company: adjustable (s.235(4))", "slab", 12, 12, 12, "Advance Tax", "Minimum Tax",
     ("rs. 1950 plus 12% of the amount exceeding",), 20001, None, 1950),
    ("235i_s1_2627", "235 (industrial)", "other", "Electricity — industrial: bill up to Rs 500", "Nil",
     "slab", 0, 0, 0, "Advance Tax", "Adjustable", ("upto rs. 500 rs. 0",), 0, 500, 0),
    ("235i_s2_2627", "235 (industrial)", "other", "Electricity — industrial: bill Rs 501–20,000",
     "10% of the whole bill (Rs 50 base + 10% above Rs 500)", "slab", 10, 10, 10, "Advance Tax", "Adjustable",
     ("exceeds rs. 500 but 10% of the amount",), 501, 20000, 50),
    ("235i_s3_2627", "235 (industrial)", "other", "Electricity — industrial: bill above Rs 20,000",
     "Rs 1,950 + 5% above Rs 20,000. Non-company: minimum tax on bills up to Rs 360,000 a year, adjustable above "
     "Rs 30,000 a month; company: adjustable (s.235(4))", "slab", 5, 5, 5, "Advance Tax", "Adjustable",
     ("rs. 1950 plus 5% of the amount exceeding",), 20001, None, 1950),
    # s.152 payments to non-residents — Division II of Part III; s.152(1B) minimum, (1E) final, (2B) minimum
    ("152_1A_2627", "152(1A)", "other", "Non-resident — construction / assembly / installation contract",
     "Minimum tax (s.152(1B)); no non-ATL increase (Tenth Schedule rule 10(b))", "percentage", 7, 7, 7, "WHT",
     "Minimum Tax", ("7% of the gross amount payable", "shall be a minimum tax on the income of the non-resident"), None, None, None),
    ("152_1AA_2627", "152(1AA)", "other", "Non-resident — insurance / re-insurance premium",
     "Minimum tax (s.152(1B)); rule 10(b)", "percentage", 5, 5, 5, "WHT", "Minimum Tax",
     ("shall be 5% of the gross amount paid",), None, None, None),
    ("152_1AAA_2627", "152(1AAA)", "other", "Non-resident media — advertisement services relayed from abroad",
     "Minimum tax (s.152(1B)); rule 10(b)", "percentage", 10, 10, 10, "WHT", "Minimum Tax",
     ("shall be 10% of the gross amount paid",), None, None, None),
    ("152_1BA_2627", "152(1BA)", "other", "Non-resident — foreign-produced commercials for TV / media",
     "Final tax (s.152(1BA)); rule 10(b)", "percentage", 20, 20, 20, "WHT", "Final Tax",
     ("deduct tax at the rate of twenty percent from the gross amount paid",), None, None, None),
    ("152_1D_2627", "152(1D)/(1DA)", "other", "Non-resident — capital gain on securities (incl. FCVA / NRVA)",
     "10% of the capital gain; final tax (s.152(1E)); rule 10(b)", "percentage", 10, 10, 10, "WHT", "Final Tax",
     ("shall be 10% of the amount of capital gain",), None, None, None),
    ("152_2Aa_co_2627", "152(2A)(a)", "goods", "PE of non-resident — sale of goods (company)",
     "Minimum tax (s.152(2B)), except goods sold by a manufacturer company", "percentage", 5, 5, 10, "WHT",
     "Minimum Tax", ("in case of a company, 5% of the gross amount payable",), None, None, None),
    ("152_2Aa_ot_2627", "152(2A)(a)", "goods", "PE of non-resident — sale of goods (other than company)",
     "Minimum tax (s.152(2B))", "percentage", 5.5, 5.5, 11, "WHT", "Minimum Tax",
     ("in any other case, 5.5% of the gross amount payable",), None, None, None),
    ("152_2Ab_it_2627", "152(2A)(b)", "services", "PE of non-resident — IT / IT-enabled services",
     "Minimum tax (s.152(2B))", "percentage", 4, 4, 8, "WHT", "Minimum Tax",
     ("rate of tax shall be 4% in case of it services",), None, None, None),
    ("152_2Ab_listed_2627", "152(2A)(b)", "services", "PE of non-resident — transport, manpower, security, "
     "advertising, engineering and other listed services", "Division II para (5)(i); minimum tax (s.152(2B))",
     "percentage", 8, 8, 16, "WHT", "Minimum Tax", ("8% of the gross amount payable",), None, None, None),
    ("152_2Ab_oth_2627", "152(2A)(b)", "services", "PE of non-resident — other services",
     "Division II para (5)(ii); minimum tax (s.152(2B))", "percentage", 15, 15, 30, "WHT", "Minimum Tax",
     ("shall be 15% of the gross amount payable",), None, None, None),
    ("152_2Ac_sport_2627", "152(2A)(c)", "contracts", "PE of non-resident — contract (sportspersons)",
     "Minimum tax (s.152(2B))", "percentage", 15, 15, 30, "WHT", "Minimum Tax",
     ("15% of the gross amount payable in case of sportspersons",), None, None, None),
    ("152_2Ac_oth_2627", "152(2A)(c)", "contracts", "PE of non-resident — contract (other)",
     "Minimum tax (s.152(2B))", "percentage", 8, 8, 16, "WHT", "Minimum Tax",
     ("8% of the gross amount payable",), None, None, None),
    # s.151 sukuk — Division IB of Part III
    ("151_sukuk_co_2627", "151(1A)", "banking", "Return on sukuk — company holder", "",
     "percentage", 25, 25, 50, "WHT", "Adjustable", ("25% in case the sukuk-holder is a company",), None, None, None),
    ("151_sukuk_hi_2627", "151(1A)", "banking", "Return on sukuk — individual / AOP, return above Rs 1 million", "",
     "percentage", 12.5, 12.5, 25, "WHT", "Adjustable", ("12.5% in case the sukuk-holder is an individual",), None, None, None),
    ("151_sukuk_lo_2627", "151(1A)", "banking", "Return on sukuk — individual / AOP, return up to Rs 1 million", "",
     "percentage", 10, 10, 20, "WHT", "Adjustable", ("10% in case the sukuk-holder is an individual and an",), None, None, None),
    # s.151B life insurance / takaful payouts — Division IC of Part III; final tax (s.151B(4))
    ("151B_1y_2627", "151B", "banking", "Life insurance / takaful payout within one year (resident)",
     "Final tax (s.151B(4)); a non-resident pays 15% with no increase (rule 10(aa))", "percentage", 15, 15, 30,
     "WHT", "Final Tax", ("within one 15%", "shall be treated as final tax on the income arising from such payout"), None, None, None),
    ("151B_4y_2627", "151B", "banking", "Life insurance / takaful payout after 1 and before 4 years (resident)",
     "Final tax (s.151B(4)); a non-resident pays 10% with no increase (rule 10(aa))", "percentage", 10, 10, 20,
     "WHT", "Final Tax", ("after one 10%",), None, None, None),
    # s.150 — Division I of Part III, clauses (ba) and (c)
    ("150_mf_debt_2627", "150", "dividends", "Dividend — mutual fund, part from debt securities",
     "25%; 29% where a company receives it (proviso to clause (ba))", "percentage", 25, 25, 50, "WHT", "Final Tax",
     ("25% and 15%, in case of mutual funds",), None, None, None),
    ("150_mf_eq_2627", "150", "dividends", "Dividend — mutual fund, part from equities", "",
     "percentage", 15, 15, 30, "WHT", "Final Tax", ("25% and 15%, in case of mutual funds",), None, None, None),
    ("150_spv_reit_2627", "150", "dividends", "Dividend — REIT scheme from a Special Purpose Vehicle", "",
     "percentage", 0, 0, 0, "WHT", "Final Tax",
     ("0% in case of dividend received by a reit scheme from special purpose vehicle and 35%",), None, None, None),
    ("150_spv_oth_2627", "150", "dividends", "Dividend — others from a Special Purpose Vehicle", "",
     "percentage", 35, 35, 70, "WHT", "Final Tax",
     ("0% in case of dividend received by a reit scheme from special purpose vehicle and 35%",), None, None, None),
    # s.231B(2A) — Division VII of Part IV, para (3); non-ATL x3 (rule 1, first proviso)
    ("231B2A_1000_2627", "231B(2A)", "vehicles", "Vehicle — advance tax under s.231B(2A), up to 1,000 CC", "",
     "fixed", 100000, 100000, 300000, "Advance Tax", "Adjustable", ("up to 1000cc rs. 100,000",), None, None, None),
    ("231B2A_2000_2627", "231B(2A)", "vehicles", "Vehicle — advance tax under s.231B(2A), 1,001–2,000 CC", "",
     "fixed", 200000, 200000, 600000, "Advance Tax", "Adjustable", ("1001cc to 2000cc rs.200,000",), None, None, None),
    ("231B2A_over2000_2627", "231B(2A)", "vehicles", "Vehicle — advance tax under s.231B(2A), above 2,000 CC", "",
     "fixed", 400000, 400000, 1200000, "Advance Tax", "Adjustable", ("2001cc and above rs.400,000",), None, None, None),
]
for row in B49_ROWS:
    EXPECT[row[0]] = E(row[6], row[8], row[10], row[11])
for _uid in ("151_sukuk_co_2627", "151_sukuk_hi_2627", "151_sukuk_lo_2627"):
    EXPECT[_uid]["tax_type"] = None      # s.7B covers s.151(1)(a)-(d) only, not (1A) sukuk: regime not settled, rate only

# ── Batch 52 (20 Dec 2026): the FBR card's remaining s.152 rows. s.152(1) / (1C): tax under s.6 on the
#    gross amount, First Schedule Part I Division IV; s.152(1DB): non-resident sukuk holders, Division IB of
#    Part III, final tax (s.152(1E)). Rule 10(b): no non-ATL increase for s.152 other than (2A)(a)-(c).
B52_ROWS = [
    ("152_1_2627", "152(1)", "services", "Non-resident — royalty / fees for technical services",
     "Tax under s.6 on the gross amount; no non-ATL increase (rule 10(b))", "percentage", 15, 15, 15, "WHT",
     "Separate Block", ("15% of the gross amount of royalty or fee for technical services",
                        "chargeable to tax under section 6 shall deduct tax"), None, None, None),
    ("152_1C_2627", "152(1C)", "services", "Non-resident — fee for offshore digital services (bank remittance)",
     "Deducted by the bank remitting abroad; not where Digital Presence Proceeds tax was collected", "percentage",
     15, 15, 15, "WHT", "Separate Block", ("or fee of offshore digital services and 10% in any other case",
                                            "fee for offshore digital services, chargeable to tax under section 6"),
     None, None, None),
    ("152_1DB_co_2627", "152(1DB)", "banking", "Non-resident sukuk holder — company", "Final tax (s.152(1E))",
     "percentage", 25, 25, 25, "WHT", "Final Tax", ("25% in case the sukuk-holder is a company",
                                                    "return on investment in sukuks to a non-resident sukuk holder"),
     None, None, None),
    ("152_1DB_hi_2627", "152(1DB)", "banking", "Non-resident sukuk holder — individual / AOP, return above Rs 1 million",
     "Final tax (s.152(1E))", "percentage", 12.5, 12.5, 12.5, "WHT", "Final Tax",
     ("12.5% in case the sukuk-holder is an individual",), None, None, None),
    ("152_1DB_lo_2627", "152(1DB)", "banking", "Non-resident sukuk holder — individual / AOP, return up to Rs 1 million",
     "Final tax (s.152(1E))", "percentage", 10, 10, 10, "WHT", "Final Tax",
     ("10% in case the sukuk-holder is an individual and an",), None, None, None),
]
for row in B52_ROWS:
    EXPECT[row[0]] = E(row[6], row[8], row[10], row[11])
for _uid in ("152_1_2627", "152_1C_2627"):
    EXPECT[_uid]["tax_type"] = None      # s.6 charges the gross amount; the text names no final / minimum regime

# ── Batch 50 (20 Dec 2026): owner's decision — WHT rates follow the FBR WHT rate card 2026-27
#    (sources/fbr_wht_rate_card_2026_27.pdf). Where the card differs from the law text, the row carries the
#    card rate and its "sub" says what the law text reads, so the user is told both. The law words stay as
#    evidence of what the text says; audit() checks the card figure.
CARD_OVER = {
    "153_export_svc_2627": dict(
        filer=1, non_filer=2,
        sub="s.153(2), Division IV(3) of Part III. FBR rate card 2026-27: 1% / 2%; the law text reads 1.25%",
        law="First Schedule Part III Division IV para (3): 1.25%"),
    "236G_fert_2627": dict(
        filer=0.25, non_filer=0.7,
        sub="FBR rate card 2026-27: ATL 0.25%, non-ATL 0.70%. The law text reads 0.7%, and 0.25% only if on "
            "BOTH Active Taxpayers' Lists (income tax and sales tax)",
        law="First Schedule Part IV Division XIV: 0.7%; proviso 0.25% if on both ATLs"),
    "152_1C_2627": dict(          # Batch 52
        filer=10, non_filer=10,
        sub="Deducted by the bank remitting abroad; not where Digital Presence Proceeds tax was collected. "
            "FBR rate card 2026-27: 10%; the law text (Part I Division IV) reads 15% for offshore digital services",
        law="First Schedule Part I Division IV: 15% (royalty, technical services or offshore digital services)"),
}
for _uid, _c in CARD_OVER.items():
    EXPECT[_uid].update(filer=_c["filer"], non_filer=_c["non_filer"], sub=_c["sub"])
    EXPECT[_uid]["card"] = _c["law"]

# Batch 54: a surcharge the FBR card adds on a row's tax where the law text has none: (percent, law note)
CARD_SURCHARGE = {
    "149P_s2_2627": (10, "the s.4AB proviso charges no surcharge on salary income and pension is salary (s.12(2)(f)); "
                         "the card's disclaimer says the statute prevails, so the tax is the law figure"),
}

# Batch 50: rows the FBR card has and the seed lacked (same tuple shape as B49_ROWS)
B50_ROWS = [
    # s.149(1A) pension from a former employer — First Schedule Part I Division I proviso; rule 10(a): no non-ATL increase
    # Batch 54: final tax (s.12(2A)(i)); age 70 or more not taxed; still working for the former employer ->
    #    slab rates (s.12(2A)(ii)); deducted only from a pensioner below 70 (s.149(1A)).
    ("149P_s1_2627", "149(1A)", "salary", "Pension from former employer — up to Rs 10 million",
     "0%. Age 70 or more: pension not taxed (s.12(2A)(i)). Still working for the former employer or its "
     "associate: salary slab rates instead (s.12(2A)(ii))",
     "slab", 0, 0, 0, "WHT", "Final Tax", ("pension received by an individual from a former employer",
                                            "shall be charged to tax as a final tax at the rates specified in the proviso"),
     0, 10000000, 0),
    ("149P_s2_2627", "149(1A)", "salary", "Pension from former employer — above Rs 10 million",
     "5% of the amount above Rs 10 million; final tax (s.12(2A)(i)); deducted only if the pensioner is below 70 "
     "(s.149(1A)). No surcharge: the s.4AB proviso exempts income under the head Salary, and pension is salary "
     "(s.12(2)(f)). The FBR rate card 2026-27 shows a 10% surcharge; its own disclaimer says the statute prevails",
     "slab", 5, 5, 5, "WHT", "Final Tax", ("pension received by an individual from a former employer",
                                           "5% of the amount exceeding",
                                           "who is below the age of seventy years"), 10000001, None, 0),
]
for row in B50_ROWS:
    EXPECT[row[0]] = E(row[6], row[8], row[10], row[11])

# Rows that must not be shown any more (set inactive by seed_wht_calc_2026 and audit_wht_rates --apply)
RETIRED = {
    "236G_fert_atl_2627": "Batch 50: FBR rate card shows one fertilizer row (ATL 0.25% / non-ATL 0.70%), see 236G_fert_2627",
    "235_comm_2627": "Batch 49: replaced by the Part IV Division IV slab rows 235c_s1-s3 (Rs 1,950 base and 10% band)",
    "235_ind_2627": "Batch 49: replaced by the Part IV Division IV slab rows 235i_s1-s3",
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