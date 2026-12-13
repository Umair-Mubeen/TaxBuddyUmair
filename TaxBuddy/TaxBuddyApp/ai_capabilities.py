"""
TaxBuddyApp/ai_capabilities.py — what TaxBuddy Umair AI can and cannot actually do.

One registry, used in two places:
  * prompt_block(): the CAPABILITIES section of the system prompt, so the assistant never
    promises live FBR checks, online filing, document verification or provincial-law answers
    it has no tool or text for;
  * tool names are checked against agent_tools.TOOLS by the tests, so the registry stays true.

Coverage (law text actually in law_texts/) is listed separately: anything not ingested is
"not covered" and must be said so instead of guessed.
"""

# tool -> (what it really does, its limit)
TOOLS = {
    "calculate_tax_profile": ("Whole-year income tax for an individual / AOP: salary, business, s.154A exports, "
                              "profit on debt (s.7B / s.151), s.4AB surcharge, s.4C super tax, credits, balance",
                              "Individuals and AOPs only; companies use the company calculators"),
    "update_case_facts": ("Saves and changes the facts of this chat", "This chat only"),
    "classify_loan_or_gift": ("Decides s.39(3) / s.39(1)(Ia) for loans, advances, share deposits and gifts",
                              "Needs the mode of receipt and the sender's NTN status"),
    "calculate_input_tax_adjustment": ("Sales tax s.8B / s.10 input adjustment, payable, carry forward, refund",
                                       "Starts from input already admissible under s.7 / s.8 / s.73"),
    "calculate_sales_tax": ("Sales tax s.3 on one supply: standard rate (or the Schedule rate given) and s.3(1A) further tax",
                            "Schedule / SRO rates only when the user or the law text gives them"),
    "calculate_sales_tax_penalty": ("Sales tax s.33 Table penalty for one offence (serials 1-10, 12, 14-17, 19; "
                                    "repeat doubles)", "Prosecution, tax fraud and integration serials: read s.33"),
    "calculate_st_default_surcharge": ("Sales tax s.34 default surcharge: s.34(1)(a) rate, s.34(1)(c) tax fraud",
                                       "KIBOR only if the user gives it; s.34(2)(b) start read as the 16th"),
    "calculate_income_tax": ("Slab tax for one income type and year", "Tax years with verified tables only"),
    "get_tax_slabs": ("Verified slab tables", "Tax years 2023 to 2027"),
    "calculate_super_tax": ("s.4C super tax on a given income", "Year tables in the engine"),
    "calculate_company_tax": ("Company tax: Division II rate, s.113 minimum tax on turnover, s.4C",
                              "Rates of TY2025-TY2027; Division IX rows by category"),
    "calculate_default_surcharge": ("s.205 default surcharge on late payment", "KIBOR only if the user gives it"),
    "calculate_late_filing_penalty": ("s.182 Table entry 1 penalty for a late return",
                                      "Order of minimum / maximum / reduction is the recorded reading"),
    "calculate_income_tax_penalty": ("s.182 Table penalty for the other common entries (1A-1B, 2-17, 21, 35, 36)",
                                     "Integration / e-commerce / CRS entries: read s.182"),
    "calculate_advance_tax_147": ("Quarterly advance tax s.147", "Formula in the engine"),
    "calculate_cgt_property": ("CGT on immovable property s.37(1A), Division VIII", "Property in Pakistan"),
    "calculate_cgt_securities": ("CGT on securities s.37A", "Listed / unlisted per the engine"),
    "calculate_property_advance_tax": ("Advance tax s.236C (sale) / s.236K (purchase)", "Rate card copy"),
    "calculate_vehicle_tax": ("Vehicle advance tax s.231B / s.234", "Rate card copy"),
    "calculate_karachi_fmv": ("Karachi FBR property valuation (FMV)", "Karachi areas in the database only"),
    "find_wht_rates": ("Searches the site's copy of the FBR withholding rate card", "A copy, not a live FBR feed"),
    "calculate_wht": ("Withholding on one rate-card row", "Uses the rate card copy"),
    "check_atl": ("Looks up an NTN / CNIC in TaxBuddy's COPY of the Active Taxpayers List",
                  "Not live FBR verification: the copy may be out of date. Use only when the user asks to check "
                  "their own (or a supplier's) status and gives the number"),
    "find_sro": ("Searches the site's SRO / circular tracker", "Only SROs entered in the tracker"),
    "get_definition": ("Reads a defined term's clause from s.2 / r.2 (full text, not cut)", "The four books"),
    "tax_regime": ("Final / minimum / adjustable / separate / exempt rule of one provision, with its own "
                   "carry-forward and refund rule and the statutory words", "Listed provisions; others: read the section"),
    "search_law": ("Searches the bundled law texts", "ITO 2001, IT Rules 2002, STA 1990, ST Rules 2006 only"),
    "get_law_section": ("Reads one section / rule", "Same four books"),
    "get_law_schedule": ("Reads a schedule entry", "Same four books"),
    "notice_guide": ("Explains an FBR notice and its deadline", "Listed sections only"),
    "find_blog": ("Finds TaxBuddy articles", "Site articles only"),
    "find_verified_answer": ("TaxBuddy reviewed answers", "Reviewed questions only"),
}

CANNOT = [
    "verify anything live on FBR systems (IRIS, live ATL, e-FBR, PRAL) or log in anywhere",
    "file a return, statement or application, pay a challan (PSID), or submit anything on the user's behalf",
    "certify that a document is genuine or check a document against FBR records (it can only read an "
    "attached document's text)",
    "contact FBR, an employer, a bank or anyone else, or send messages",
    "answer from provincial law it does not hold (see COVERAGE)",
]

COVERAGE = {
    "covered": ["Income Tax Ordinance 2001 (amended up to 30 June 2026, Finance Act 2026)",
                "Income Tax Rules 2002", "Sales Tax Act 1990 (Finance Act 2026)", "Sales Tax Rules 2006",
                "FBR withholding rate card (site copy)", "SROs entered in the TaxBuddy tracker"],
    "not_covered": ["Sindh Sales Tax on Services Act 2011, its Rules, schedules and SRB notifications",
                    "Punjab, KP, Balochistan and ICT sales tax on services laws",
                    "Federal Excise Act 2005", "Customs Act 1969", "Avoidance of double taxation treaties",
                    "Finance Acts / Ordinances before the consolidated text (earlier years only where a "
                    "verified table exists)"],
}

PRIVACY = [
    "Do not ask for a CNIC, NTN, bank account, address or other identifier unless a tool needs it for what "
    "the user asked (only check_atl does). Explain the rule instead: e.g. 'if the lender holds an NTN ...'.",
    "Never repeat a CNIC / NTN back in full; never ask about another person's identifiers without the user "
    "saying they are entitled to check them (e.g. their own supplier on the ATL).",
]


def prompt_block():
    lines = ["CAPABILITIES (only these — never promise more):"]
    lines += [f"- {name}: {what}. Limit: {limit}." for name, (what, limit) in TOOLS.items()]
    lines.append("- You CANNOT: " + "; ".join(CANNOT) + ". Do not offer or imply these; point to the official "
                 "route instead (IRIS, SMS ATL to 9966, the FBR helpline, the relevant provincial authority).")
    lines.append("COVERAGE: law text you hold — " + "; ".join(COVERAGE["covered"]) + ". NOT held — "
                 + "; ".join(COVERAGE["not_covered"]) + ". For a question under a law you do not hold, say "
                 "plainly that it is not in your library yet, give only what the federal law you hold says, and "
                 "do not state rates, thresholds or exemptions of that law.")
    lines.append("PRIVACY: " + " ".join(PRIVACY))
    return "\n".join(lines)