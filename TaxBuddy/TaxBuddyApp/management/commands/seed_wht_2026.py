# ══════════════════════════════════════════════════════════════
# SEED COMMAND — TaxBuddyApp/management/commands/seed_wht_2026.py
#
# Populates the EXISTING WithholdingTaxRate model (model #284, the one
# your rate-card page + homepage cards + admin already use) with all
# verified TY2027 (FY 2026-27) rates.
#
# Setup (one-time):
#   mkdir -p TaxBuddyApp/management/commands
#   touch TaxBuddyApp/management/__init__.py
#   touch TaxBuddyApp/management/commands/__init__.py
#   # place this file at: TaxBuddyApp/management/commands/seed_wht_2026.py
#
# Run:
#   python manage.py seed_wht_2026
#   # (idempotent — safe to re-run; updates existing rows by section+description)
#
# ── WHAT CHANGED IN THIS CORRECTED VERSION (verified against the Income
#    Tax Ordinance 2001, First Schedule Part III Division III, as amended
#    by the Finance Act 2026) ──
#   • FIX: transport / freight forwarding / air cargo / courier were at 4%.
#     They are part of the single specified-services list → corrected to 7%.
#     (The old 2% transport rate is from a REPEALED clause — no longer valid.)
#   • ADD: all 26 specified services now seeded as individual, searchable
#     rows (share registrar, NBFC, data/PTA, telecom tower, car rental,
#     building maintenance, PSX/PMEX, collateral management, NCCPL, etc.)
#     so each one is found in the calculator instead of falling into the
#     14% "other services" catch-all.
#   • IT & IT-enabled services kept at the 4% proviso rate.
#   • Oil tanker contractor (2%, Second Schedule), independent
#     professionals (15%), terminal/port operating (12%), other services
#     (14%), media advertising (1.5%) — unchanged, all verified correct.
#   • Non-filer rate = statutory rate increased by 100% (Tenth Schedule).
#   • 2025-2026 rows are NOT touched — history preserved.
# ══════════════════════════════════════════════════════════════

from django.core.management.base import BaseCommand
from TaxBuddyApp.models import WithholdingTaxRate

YEAR = '2026-2027'

# Section 153(1)(b) specified services — all at 7% (filer) / 14% (non-filer),
# First Schedule Part III Division III, para (2)(i), ITO 2001 (FA 2026).
SERVICES_7PC = [
    'Transport services',
    'Freight forwarding services',
    'Air cargo services',
    'Courier services',
    'Manpower outsourcing services',
    'Hotel services',
    'Security guard services',
    'Software development services',
    'Tracking services',
    'Advertising services (other than print / electronic media)',
    'Share registrar services',
    'Engineering services (including architectural services)',
    'Warehousing services',
    'Non-banking finance company (NBFC) services',
    'Data services (under PTA licence)',
    'Telecommunication infrastructure (tower) services',
    'Car rental services',
    'Building maintenance services',
    'Pakistan Stock Exchange & Pakistan Mercantile Exchange services',
    'Inspection, certification, testing & training services',
    'Oilfield services',
    'Telecommunication services',
    'Collateral management services',
    'Travel & tour services',
    'REIT management services',
    'National Clearing Company (NCCPL) services',
]

# (category, section, description, filer, non_filer, who_deducts, threshold)
ROWS = [
    # ---------- PROPERTY ----------
    ('property', 'Section 236C', 'Sale / transfer of immovable property', '2.75%', '11.5%', 'Registrar / transferring authority', 'On gross consideration'),
    ('property', 'Section 236K', 'Purchase of immovable property (FMV up to Rs 50M)', '1.25%', '10.5%', 'Registrar / transferring authority', 'FMV up to Rs 50 million'),
    ('property', 'Section 236K', 'Purchase of immovable property (FMV Rs 50M–100M)', '1.25%', '14.5%', 'Registrar / transferring authority', 'FMV Rs 50M–100M'),
    ('property', 'Section 236K', 'Purchase of immovable property (FMV above Rs 100M)', '1.25%', '18.5%', 'Registrar / transferring authority', 'FMV above Rs 100 million'),

    # ---------- BANKING ----------
    ('banking', 'Section 151', 'Profit on bank deposits & savings accounts', '20%', '40%', 'Bank', 'Final tax; Normal Tax Regime if profit exceeds Rs 5M'),
    ('banking', 'Section 151', 'National Savings & Post Office schemes', '15%', '30%', 'National Savings / Post Office', 'Final tax; Normal Tax Regime if profit exceeds Rs 5M'),
    ('banking', 'Section 151', 'Government securities (individual)', '15%', '30%', 'Paying agent', 'Final tax; Normal Tax Regime if profit exceeds Rs 5M'),
    ('banking', 'Section 151', 'Government securities (company / AOP)', '20%', '40%', 'Paying agent', 'Adjustable for company'),
    ('banking', 'Section 151(1A)', 'Sukuk return — company', '25%', '50%', 'SPV / company', 'Final tax'),
    ('banking', 'Section 151(1A)', 'Sukuk return — individual/AOP (return over Rs 1M)', '12.5%', '25%', 'SPV / company', 'Final tax'),
    ('banking', 'Section 151(1A)', 'Sukuk return — individual/AOP (return under Rs 1M)', '10%', '20%', 'SPV / company', 'Final tax'),
    ('banking', 'Section 151A', 'Capital gain on debt securities', '20%', '40%', 'Custodian', 'On the gain'),
    ('banking', 'Section 151B', 'Life insurance / takaful payout (within 1 year)', '15%', '30%', 'Insurance company', '1–4 yrs: 10% / 20%'),
    ('banking', 'Section 151B', 'Life insurance / takaful payout (after 1 and before 4 years)', '10%', '20%', 'Insurance company', 'Final tax; non-resident: no non-ATL increase'),
    ('banking', 'Section 231AB', 'Cash withdrawal from bank', '0%', '0.8%', 'Bank', 'Exceeding Rs 50,000 per day'),
    ('banking', 'Section 236Y', 'Foreign card payments (debit/credit/prepaid)', '0.5%', '1%', 'Bank', 'International card transactions'),

    # ---------- DIVIDENDS ----------
    ('other', 'Section 150', 'Dividend — general (most companies)', '15%', '30%', 'Payer of dividend', 'Final tax'),
    ('other', 'Section 150', 'Dividend — Independent Power Producers (pass-through)', '7.5%', '15%', 'Payer of dividend', 'Final tax'),
    ('other', 'Section 150', 'Dividend — company with no tax payable (exemption/losses/credit)', '25%', '50%', 'Payer of dividend', 'Final tax'),
    ('other', 'Section 150', 'Dividend — Real Estate Investment Trust (REIT)', '15%', '30%', 'Payer of dividend', 'Final tax'),
    ('other', 'Section 150', 'Dividend — mutual fund, part from debt securities', '25%', '50%', 'Payer of dividend', 'Final tax; 29% where a company receives it'),
    ('other', 'Section 150', 'Dividend — mutual fund, part from equities', '15%', '30%', 'Payer of dividend', 'Final tax'),
    ('other', 'Section 150', 'Dividend — REIT scheme from a Special Purpose Vehicle', '0%', '0%', 'SPV', 'Final tax'),
    ('other', 'Section 150', 'Dividend — others from a Special Purpose Vehicle', '35%', '70%', 'SPV', 'Final tax'),

    # ---------- SALARY ----------
    ('salary', 'Section 149', 'Salary — tax deducted by employer', 'Per salary slab (0%–35%)', 'Same slab (no non-filer surcharge)', 'Employer', 'Annual tax spread over 12 months'),
    ('salary', 'Section 149(1A)', 'Pension from former employer — up to Rs 10 million', '0%', '0%', 'Pension payer', 'Final tax (s.12(2A)); age 70 or more not taxed; no non-ATL increase (rule 10(a))'),
    ('salary', 'Section 149(1A)', 'Pension from former employer — above Rs 10 million', '5%', '5%', 'Pension payer', 'Of amount over Rs 10 million; final tax; only if below 70. No surcharge (s.4AB proviso: salary head); FBR card shows 10%, statute prevails'),

    # ---------- PROPERTY RENT (155) ----------
    # non-ATL: Tenth Schedule rule 1 (rate increased by 100%) — same as the WHT calculator
    ('other', 'Section 155', 'Property rent — up to Rs 300,000', '0%', '0%', 'Prescribed person (withholding agent)', 'Annual rent'),
    ('other', 'Section 155', 'Property rent — Rs 300,000–600,000', '5%', '10%', 'Prescribed person (withholding agent)', 'Of amount over 300,000'),
    ('other', 'Section 155', 'Property rent — Rs 600,000–2,000,000', 'Rs 15,000 + 10%', 'Rs 30,000 + 20%', 'Prescribed person (withholding agent)', 'Of amount over 600,000'),
    ('other', 'Section 155', 'Property rent — above Rs 2,000,000', 'Rs 155,000 + 25%', 'Rs 310,000 + 50%', 'Prescribed person (withholding agent)', 'Of amount over 2,000,000'),
    ('other', 'Section 155', 'Property rent — company', '15%', '30%', 'Prescribed person (withholding agent)', 'On annual rent, flat'),

    # ========== SECTION 153 — GOODS, SERVICES & CONTRACTS ==========
    # ---- 153(1)(a) Sale / supply of goods ----
    ('business', 'Section 153(1)(a)', 'Sale of rice / cotton seed / edible oil', '1.5%', '3%', 'Prescribed person', 'Minimum; adjustable for manufacturer / listed co.'),
    ('business', 'Section 153', 'Distributors of cigarettes', '2.5%', '5%', 'Prescribed person', 'Minimum tax'),
    ('business', 'Section 153', 'Distributors — pharmaceutical products', '1%', '2%', 'Prescribed person', 'Minimum tax'),
    ('business', 'Section 153', 'FMCG distributors/dealers/wholesalers (on ATL)', '0.25%', '—', 'Prescribed person', 'Minimum tax (if on ATL)'),
    ('business', 'Section 153', 'Sale of gold, silver & articles thereof', '1%', '2%', 'Prescribed person', 'Minimum; adjustable for manufacturer / listed co.'),
    ('business', 'Section 153(1)(a)', 'Other goods — company (excl. toll mfg)', '5%', '10%', 'Prescribed person', 'Minimum; adjustable for manufacturer / listed co.'),
    ('business', 'Section 153(1)(a)', 'Other goods — company (toll manufacturing)', '9%', '18%', 'Prescribed person', 'Minimum; adjustable for manufacturer / listed co.'),
    ('business', 'Section 153(1)(a)', 'Other goods — other taxpayers (excl. toll mfg)', '5.5%', '11%', 'Prescribed person', 'Minimum tax'),
    ('business', 'Section 153(1)(a)', 'Other goods — other taxpayers (toll mfg)', '11%', '22%', 'Prescribed person', 'Minimum tax'),

    # ---- 153(1)(b) Rendering of services — IT (4% proviso) ----
    ('business', 'Section 153(1)(b)', 'IT & IT-enabled services (as defined in s.2)', '4%', '8%', 'Prescribed person', 'Minimum tax (reduced-rate proviso)'),
    # ---- 153(1)(b) Reduced-rate services (Second Schedule) ----
    ('business', 'Section 153(1)(b)', 'Oil tanker contractor services', '2%', '4%', 'Prescribed person', 'Reduced rate (Second Schedule)'),
    # ---- 153(1)(b) specified services @ 7% are inserted here programmatically ----
    # ---- 153(1)(b) higher-rate buckets ----
    ('business', 'Section 153(1)(b)', 'Independent professionals (doctors / lawyers / architects / accountants / software engineers)', '15%', '30%', 'Prescribed person', 'Minimum for individual'),
    ('business', 'Section 153(1)(b)', 'Companies operating terminal / port operating services', '12%', '24%', 'Prescribed person', 'Minimum tax'),
    ('business', 'Section 153(1)(b)', 'Other services — not covered above (company)', '14%', '28%', 'Prescribed person', 'Minimum tax'),
    ('business', 'Section 153(1)(b)', 'Electronic / print media advertisement services', '1.5%', '3%', 'Prescribed person', 'Minimum tax'),

    # ---- 153(1)(c) Execution of contract ----
    ('business', 'Section 153(1)(c)', 'Execution of contract — company', '7.5%', '15%', 'Prescribed person', 'Minimum (adjustable for listed)'),
    ('business', 'Section 153(1)(c)', 'Execution of contract — other taxpayers', '8%', '16%', 'Prescribed person', 'Minimum tax'),
    ('business', 'Section 153(1)(c)', 'Execution of contract — sportsperson', '15%', '30%', 'Prescribed person', 'Minimum tax'),

    # ---- 153(2A) E-commerce ----
    ('business', 'Section 153(2A)', 'E-commerce — digitally ordered goods/services (digital/banking payment)', '1%', '2%', 'Payment intermediary', 'Adjustable'),
    ('business', 'Section 153(2A)', 'E-commerce — Cash on Delivery (collected by courier)', '2%', '4%', 'Courier business', 'Adjustable'),
    ('business', 'Section 153', 'Export house — services of stitching/dyeing/printing/embroidery/washing/sizing/weaving', '1%', '2%', 'Exporter / export house', 'Minimum tax. FBR rate card 2026-27; the law text (Part III Division IV para (3)) reads 1.25%'),

    # ---------- IMPORTS / EXPORTS ----------
    ('advance', 'Section 148', 'Import — goods in Part I, Twelfth Schedule', '1%', '2%', 'Customs', 'Minimum (varies for industrial own-use)'),
    ('advance', 'Section 148', 'Import — goods in Part II, Twelfth Schedule', '2%', '4%', 'Customs', 'Minimum (varies for industrial own-use)'),
    ('advance', 'Section 148', 'Import — goods in Part II, Twelfth Schedule (commercial importer)', '3.5%', '7%', 'Customs', 'Minimum tax'),
    ('advance', 'Section 148', 'Import — goods in Part III, Twelfth Schedule', '5.5%', '11%', 'Customs', 'Minimum (varies for industrial own-use)'),
    ('advance', 'Section 148', 'Import — goods in Part III, Twelfth Schedule (commercial importer)', '6%', '12%', 'Customs', 'Minimum tax'),
    ('advance', 'Section 148', 'Import — manufacturers, S.R.O. 1125(I)/2011 items', '1%', '2%', 'Customs', 'Proviso (a)'),
    ('advance', 'Section 148', 'Import — finished pharmaceutical products (not made in Pakistan)', '4%', '8%', 'Customs', 'Proviso (b), as certified by DRAP'),
    ('advance', 'Section 148', 'Import — CKD kits of electric vehicles', '1%', '2%', 'Customs', 'Proviso (c)'),
    ('advance', 'Section 154', 'Export of goods (on realization of proceeds)', '1.25%', '1.25%', 'Authorized dealer (bank)', 'Minimum tax'),
    ('advance', 'Section 154', 'Sale of goods to an exporter (inland back-to-back)', '1.25%', '1.25%', 'Banking company', 'Minimum tax'),
    ('advance', 'Section 154A', 'Export of IT / IT-enabled services (foreign remittance)', '0.25%', '0.25%', 'Authorized dealer (bank)', 'Final (reduced rate, conditions)'),
    ('advance', 'Section 152(2A)', 'Payments to PE of non-resident — sale of goods (company)', '5%', '10%', 'Payer', 'Minimum, subject to conditions'),
    ('advance', 'Section 152(2A)', 'Payments to PE of non-resident — sale of goods (other than company)', '5.5%', '11%', 'Payer', 'Minimum tax'),
    ('advance', 'Section 152(2A)', 'Payments to PE of non-resident — IT / IT-enabled services', '4%', '8%', 'Payer', 'Minimum tax'),
    ('advance', 'Section 152(2A)', 'Payments to PE of non-resident — transport, manpower, security, advertising and other listed services', '8%', '16%', 'Payer', 'Minimum tax'),
    ('advance', 'Section 152(2A)', 'Payments to PE of non-resident — other services', '15%', '30%', 'Payer', 'Minimum tax'),
    ('advance', 'Section 152(2A)', 'Payments to PE of non-resident — contract (sportspersons)', '15%', '30%', 'Payer', 'Minimum tax'),
    ('advance', 'Section 152(2A)', 'Payments to PE of non-resident — contract (other)', '8%', '16%', 'Payer', 'Minimum tax'),
    ('advance', 'Section 152(1)', 'Non-resident — royalty / fees for technical services', '15%', '15%', 'Payer', 'Tax under s.6 on the gross amount; no non-ATL increase'),
    ('advance', 'Section 152(1C)', 'Non-resident — fee for offshore digital services', '10%', '10%', 'Bank remitting abroad', 'FBR rate card 2026-27; the law text (Part I Division IV) reads 15%'),
    ('advance', 'Section 152(1A)', 'Non-resident — construction / assembly / installation contract', '7%', '7%', 'Payer', 'Minimum tax; no non-ATL increase'),
    ('banking', 'Section 152(1DB)', 'Non-resident sukuk holder — company', '25%', '25%', 'SPV / company', 'Final tax'),
    ('banking', 'Section 152(1DB)', 'Non-resident sukuk holder — individual/AOP (return over Rs 1M)', '12.5%', '12.5%', 'SPV / company', 'Final tax'),
    ('banking', 'Section 152(1DB)', 'Non-resident sukuk holder — individual/AOP (return up to Rs 1M)', '10%', '10%', 'SPV / company', 'Final tax'),
    ('advance', 'Section 152(1AA)', 'Non-resident — insurance / re-insurance premium', '5%', '5%', 'Payer', 'Minimum tax; no non-ATL increase'),
    ('advance', 'Section 152(1AAA)', 'Non-resident media — advertisement services relayed from abroad', '10%', '10%', 'Payer', 'Minimum tax; no non-ATL increase'),
    ('advance', 'Section 152(1BA)', 'Non-resident — foreign-produced commercials for TV / media', '20%', '20%', 'Payer', 'Final tax; no non-ATL increase'),
    ('advance', 'Section 152(1D)', 'Non-resident — capital gain on securities (incl. FCVA / NRVA)', '10%', '10%', 'Payer', 'Of the capital gain; final tax'),

    # ---------- VEHICLES: 234 token ----------
    ('advance', 'Section 234', 'Motor vehicle token — up to 1,000 CC', 'Rs 800', 'Rs 1,600', 'Excise & taxation', 'Annual, by engine capacity'),
    ('advance', 'Section 234', 'Motor vehicle token — 1,001–1,199 CC', 'Rs 1,500', 'Rs 3,000', 'Excise & taxation', 'Annual, by engine capacity'),
    ('advance', 'Section 234', 'Motor vehicle token — 1,200–1,299 CC', 'Rs 1,750', 'Rs 3,500', 'Excise & taxation', 'Annual, by engine capacity'),
    ('advance', 'Section 234', 'Motor vehicle token — 1,300–1,499 CC', 'Rs 2,500', 'Rs 5,000', 'Excise & taxation', 'Annual, by engine capacity'),
    ('advance', 'Section 234', 'Motor vehicle token — 1,500–1,599 CC', 'Rs 3,750', 'Rs 7,500', 'Excise & taxation', 'Annual, by engine capacity'),
    ('advance', 'Section 234', 'Motor vehicle token — 1,600–1,999 CC', 'Rs 4,500', 'Rs 9,000', 'Excise & taxation', 'Annual, by engine capacity'),
    ('advance', 'Section 234', 'Motor vehicle token — above 2,000 CC', 'Rs 10,000', 'Rs 20,000', 'Excise & taxation', 'Annual, by engine capacity'),

    # ---------- VEHICLES: 231B registration (% of value) ----------
    ('advance', 'Section 231B', 'Vehicle registration — up to 850 CC', '0.5%', '1.5%', 'Registration authority', '% of vehicle value'),
    ('advance', 'Section 231B', 'Vehicle registration — 851–1,000 CC', '1%', '3%', 'Registration authority', '% of vehicle value'),
    ('advance', 'Section 231B', 'Vehicle registration — 1,001–1,300 CC', '1.5%', '4.5%', 'Registration authority', '% of vehicle value'),
    ('advance', 'Section 231B', 'Vehicle registration — 1,301–1,600 CC', '2%', '6%', 'Registration authority', '% of vehicle value'),
    ('advance', 'Section 231B', 'Vehicle registration — 1,601–1,800 CC', '3%', '9%', 'Registration authority', '% of vehicle value'),
    ('advance', 'Section 231B', 'Vehicle registration — 1,801–2,000 CC', '5%', '15%', 'Registration authority', '% of vehicle value'),
    ('advance', 'Section 231B', 'Vehicle registration — 2,001–2,500 CC', '7%', '21%', 'Registration authority', '% of vehicle value'),
    ('advance', 'Section 231B', 'Vehicle registration — 2,501–3,000 CC', '9%', '27%', 'Registration authority', '% of vehicle value'),
    ('advance', 'Section 231B', 'Vehicle registration — above 3,000 CC', '12%', '36%', 'Registration authority', '% of vehicle value'),
    ('advance', 'Section 231B', 'Vehicle leasing to a non-ATL person', '4%', '4%', 'Leasing co / bank / NBFC', 'On lease amount'),
    ('advance', 'Section 231B(2A)', 'Vehicle — advance tax under s.231B(2A), up to 1,000 CC', 'Rs 100,000', 'Rs 300,000', 'Registration authority', 'Fixed amount'),
    ('advance', 'Section 231B(2A)', 'Vehicle — advance tax under s.231B(2A), 1,001–2,000 CC', 'Rs 200,000', 'Rs 600,000', 'Registration authority', 'Fixed amount'),
    ('advance', 'Section 231B(2A)', 'Vehicle — advance tax under s.231B(2A), above 2,000 CC', 'Rs 400,000', 'Rs 1,200,000', 'Registration authority', 'Fixed amount'),

    # ---------- UTILITIES: 235 electricity, 236 phone ----------
    ('advance', 'Section 235', 'Electricity bill — up to Rs 500', 'Nil', 'Nil', 'Electricity supplier', 'Commercial / industrial'),
    ('advance', 'Section 235', 'Electricity bill — Rs 500–20,000', '10%', '10%', 'Electricity supplier', 'Of the bill amount'),
    ('advance', 'Section 235', 'Electricity bill — above Rs 20,000 (commercial)', 'Rs 1,950 + 12%', 'Rs 1,950 + 12%', 'Electricity supplier', 'Of amount over Rs 20,000'),
    ('advance', 'Section 235', 'Electricity bill — above Rs 20,000 (industrial)', 'Rs 1,950 + 5%', 'Rs 1,950 + 5%', 'Electricity supplier', 'Of amount over Rs 20,000'),
    ('advance', 'Section 235', 'Electricity — domestic (non-ATL), bill over Rs 25,000', '—', '7.5%', 'Electricity supplier', 'Only if not on ATL'),
    ('advance', 'Section 236', 'Telephone bill over Rs 1,000', '10%', '10%', 'Telephone company', 'On amount over Rs 1,000'),
    ('advance', 'Section 236', 'Internet / prepaid card / units', '15%', '15%', 'ISP / card issuer', 'On the amount'),
    ('advance', 'Section 236', 'Internet/prepaid — non-filer (u/s 114B)', '—', '75%', 'ISP / card issuer', 'For persons in FBR general order'),
    ('advance', 'Section 236', 'Mobile phone / prepaid card / units', '15%', '15%', 'Mobile operator', 'On the amount'),

    # ---------- OTHER ----------
    ('other', 'Section 236CB', 'Functions & gatherings', '10%', '20%', 'Function/event arranger', 'On total bill'),
    ('other', 'Section 156', 'Prize bond winnings', '15%', '30%', 'Payer', 'On gross winning'),
    ('other', 'Section 156A', 'Petroleum products — commission to petrol pump operators', '12%', '24%', 'Oil marketing company', 'Final tax'),
    ('other', 'Section 233', 'Brokerage & commission — advertising agents', '10%', '20%', 'The principal', 'Minimum tax'),
    ('other', 'Section 233', 'Brokerage & commission — life insurance agent (comm. < Rs 0.5M/yr)', '8%', '16%', 'The principal', 'Minimum tax'),
    ('other', 'Section 233', 'Brokerage & commission — others', '12%', '24%', 'The principal', 'Minimum tax'),
    ('other', 'Section 236A', 'Sale by auction (goods/property)', '10%', '20%', 'Auction authority', 'On auction value'),
    ('other', 'Section 236A', 'Auction of immovable property', '5%', '10%', 'Auction authority', 'On auction value'),
    ('other', 'Section 236G', 'Sales to distributors — fertilizer', '0.25%', '0.7%', 'Manufacturer / commercial importer', 'FBR rate card 2026-27. The law text reads 0.7%, and 0.25% only if the buyer is on both ATLs (income tax and sales tax)'),
    ('other', 'Section 236G', 'Sales to distributors — other than fertilizer', '0.1%', '2%', 'Manufacturer / commercial importer', 'On sales amount'),
    ('other', 'Section 236H', 'Sales to retailers', '0.5%', '2.5%', 'Manufacturer / distributor', 'On sales amount'),
    ('other', 'Section 231C', 'Foreign domestic workers — visa issuance/renewal', 'Rs 200,000', 'Rs 400,000', 'Visa-issuing authority', 'Per visa (agency/sponsor)'),
    ('other', 'Section 236Z', 'Bonus shares issued (value)', '10%', '20%', 'Company issuing bonus shares', 'Final tax'),
]


def _build_rows():
    """Insert each 7% specified service as its own searchable row, right
    after the oil-tanker row, keeping everything else in order."""
    rows = list(ROWS)
    anchor_desc = 'Oil tanker contractor services'
    idx = next(i for i, r in enumerate(rows) if r[2] == anchor_desc)
    block = [
        ('business', 'Section 153(1)(b)', svc, '7%', '14%', 'Prescribed person', 'Minimum tax')
        for svc in SERVICES_7PC
    ]
    rows[idx + 1:idx + 1] = block
    return rows


# Rows no longer supported by the law (Ordinance as amended up to 30 June 2026): hidden, not deleted
RETIRED = [
    ('Section 236H', 'Sales to wholesalers'),   # s.236H is sales to retailers; sales to wholesalers fall under s.236G
]


class Command(BaseCommand):
    help = 'Seed verified TY2027 (FY 2026-27) withholding tax rates into WithholdingTaxRate'

    def handle(self, *args, **opts):
        created, updated = 0, 0
        rows = _build_rows()
        for i, (cat, sec, desc, filer, nonf, deducts, thr) in enumerate(rows):
            obj, was_created = WithholdingTaxRate.objects.update_or_create(
                tax_year=YEAR,
                section=sec,
                description=desc,
                defaults=dict(
                    category=cat,
                    filer_rate=filer,
                    late_filer_rate='',       # abolished for 2026-2027
                    non_filer_rate=nonf,
                    who_deducts=deducts,
                    threshold=thr,
                    order=i,
                    is_active=True,
                ),
            )
            if was_created:
                created += 1
            else:
                updated += 1
        retired = 0
        for sec, desc in RETIRED:
            retired += WithholdingTaxRate.objects.filter(
                tax_year=YEAR, section=sec, description=desc, is_active=True).update(is_active=False)
        self.stdout.write(self.style.SUCCESS(
            f'WHT {YEAR}: {created} created, {updated} updated, {retired} retired, {len(rows)} total.'
        ))