"""
TaxBuddyApp/tax_rates_verified.py — slab tables checked line by line against the
Income Tax Ordinance 2001 text bundled in law_texts/ (amended up to 30 June 2026).

The current tables are in the First Schedule; earlier years are the tables the
Finance Acts replaced, which the Ordinance quotes in its footnotes ("Table
substituted by the Finance Act, 2025. The substituted Table read as follows").

Used by:
  * the tests (independent expected results, not answers produced by the AI),
  * `manage.py ai_selfcheck`, which compares the database slab tables the
    calculators use (TaxBracket, Business_AOP_Slab) with these rows,
  * tax_engine as a fallback when the database has no rows for a year.

Row format = tax_engine.slab_tax: (income_min, income_max | None, rate, base_income, base_tax)
"""


def _rows(spec):
    """[(upper, rate, base_tax), ...] -> engine rows. The first row is the 0% band."""
    out, lo = [], 0
    for upper, rate, base_tax in spec:
        out.append((lo if lo == 0 else lo + 1, upper, rate, lo, base_tax))
        lo = upper
    return out


# Clause (2) of Division I, Part I, First Schedule — salary more than 75% of taxable income
SALARY = {
    # current table (Finance Act 2026)
    "2026-2027": (_rows([(600_000, 0, 0), (1_200_000, .01, 0), (2_200_000, .11, 6_000),
                         (3_200_000, .20, 116_000), (4_100_000, .25, 316_000), (5_600_000, .29, 541_000),
                         (7_000_000, .32, 976_000), (None, .35, 1_424_000)]),
                  "First Schedule, Part I, Division I, clause (2) — table as substituted by the Finance Act 2026"),
    # table substituted by the Finance Act 2026 (inserted by the Finance Act 2025)
    "2025-2026": (_rows([(600_000, 0, 0), (1_200_000, .01, 0), (2_200_000, .11, 6_000),
                         (3_200_000, .23, 116_000), (4_100_000, .30, 346_000), (None, .35, 616_000)]),
                  "footnote: 'Table substituted by the Finance Act, 2026. The substituted Table read as follows'"),
    # table substituted by the Finance Act 2025 (inserted by the Finance Act 2024)
    "2024-2025": (_rows([(600_000, 0, 0), (1_200_000, .05, 0), (2_200_000, .15, 30_000),
                         (3_200_000, .25, 180_000), (4_100_000, .30, 430_000), (None, .35, 700_000)]),
                  "footnote: 'Table substituted by the Finance Act, 2025'"),
    # table substituted by the Finance Act 2024 (inserted by the Finance Act 2023)
    "2023-2024": (_rows([(600_000, 0, 0), (1_200_000, .025, 0), (2_400_000, .125, 15_000),
                         (3_600_000, .225, 165_000), (6_000_000, .275, 435_000), (None, .35, 1_095_000)]),
                  "footnote: 'Table substituted by the Finance Act, 2024'"),
    # table substituted by the Finance Act 2023 (inserted by the Finance Act 2022)
    "2022-2023": (_rows([(600_000, 0, 0), (1_200_000, .025, 0), (2_400_000, .125, 15_000),
                         (3_600_000, .20, 165_000), (6_000_000, .25, 405_000), (12_000_000, .325, 1_005_000),
                         (None, .35, 2_955_000)]),
                  "footnote: 'Table substituted by the Finance Act, 2023'"),
}

# Clause (1) of Division I — individuals other than salaried (business, property, other sources) and AOPs
BUSINESS = {
    # current table, unchanged since the Finance Act 2024
    "2026-2027": (_rows([(600_000, 0, 0), (1_200_000, .15, 0), (1_600_000, .20, 90_000),
                         (3_200_000, .30, 170_000), (5_600_000, .40, 650_000), (None, .45, 1_610_000)]),
                  "First Schedule, Part I, Division I, clause (1) — table as substituted by the Finance Act 2024"),
    # table substituted by the Finance Act 2024 (inserted by the Finance Act 2023)
    "2023-2024": (_rows([(600_000, 0, 0), (800_000, .075, 0), (1_200_000, .15, 15_000),
                         (2_400_000, .20, 75_000), (3_000_000, .25, 315_000), (4_000_000, .30, 465_000),
                         (None, .35, 765_000)]),
                  "footnote: 'Table substituted by the Finance Act, 2024'"),
    # table substituted by the Finance Act 2023 (inserted by the Finance Act 2022)
    "2022-2023": (_rows([(600_000, 0, 0), (800_000, .05, 0), (1_200_000, .125, 10_000),
                         (2_400_000, .175, 60_000), (3_000_000, .225, 270_000), (4_000_000, .275, 405_000),
                         (6_000_000, .325, 680_000), (None, .35, 1_330_000)]),
                  "footnote: 'Table substituted by the Finance Act, 2023'"),
}
BUSINESS["2024-2025"] = (BUSINESS["2026-2027"][0], "same table as 2026-2027 (Finance Act 2024)")
BUSINESS["2025-2026"] = (BUSINESS["2026-2027"][0], "same table as 2026-2027 (Finance Act 2024)")

# Tax years 2020-21 and 2021-22: the tables of the Finance Act 2019 are not quoted in
# the bundled Ordinance text, so they are not stored here (the self-check reports them
# as "not verifiable from the bundled text").
NOT_IN_TEXT = ["2020-2021", "2021-2022"]


def table(kind, tax_year):
    """(rows, source) or (None, reason)."""
    src = {"salary": SALARY, "business": BUSINESS, "aop": BUSINESS, "rental": BUSINESS}.get(kind)
    if src is None:
        return None, f"unknown kind {kind}"
    if tax_year in src:
        return src[tax_year]
    if tax_year in NOT_IN_TEXT:
        return None, f"{tax_year}: table not quoted in the bundled Ordinance text"
    return None, f"{tax_year}: no verified table"


def years(kind):
    return sorted({"salary": SALARY, "business": BUSINESS}.get(kind, {}))
