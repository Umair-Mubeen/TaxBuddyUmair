"""Topic hub pages (/tax-guides/<slug>/): one page per cluster that links the
calculator, the reference pages, the AI assistant and every published article
on that topic. Articles are matched by title keywords, so new posts appear on
their hub automatically. Intros describe the topic and point to the pages that
hold the numbers; they carry no rates of their own (rates live on one page each).

The sales tax cluster uses the existing /sales-tax-guides/ page (no duplicate URL).
"""

HUBS = {
    "salary": {
        "title": "Salary Tax in Pakistan — Guides, Calculator and Rates",
        "h1": "Salary tax in Pakistan",
        "description": "Everything on salary income tax in Pakistan: slabs, monthly deduction by the employer, "
                       "allowances, bonus, pension and filing — with the salary tax calculator.",
        "intro": [
            "Salary is taxed under the head 'Salary' of the Income Tax Ordinance 2001. Your employer deducts tax "
            "every month under section 149, based on the annual salary slabs, and the year is settled in your "
            "return.",
            "If salary is more than 75% of your taxable income the salaried slab table applies; otherwise the "
            "non-salaried table does. The calculator and the rates page below always show the current table.",
        ],
        "tools": [("Salary tax calculator", "SalaryCalculator"),
                  ("Salary slabs by year", "salary_rate_history"),
                  ("Income tax rates", "income_tax_rates")],
        "keywords": ["salary", "salaried", "section 149", "pension", "employee", "bonus", "allowance"],
        "ai_q": "Meri salary par is saal kitna tax banega aur employer kitna deduct karega?",
    },
    "business": {
        "title": "Business Income Tax in Pakistan — Individuals, AOPs and Companies",
        "h1": "Business income tax in Pakistan",
        "description": "Guides on business income tax for individuals, AOPs and companies in Pakistan: slabs, "
                       "minimum tax, super tax and advance tax — with calculators.",
        "intro": [
            "Business income of individuals and associations of persons is taxed on the non-salaried slab table; "
            "companies pay a flat corporate rate. High earners may also pay super tax under section 4C.",
            "Minimum tax, advance tax under section 147 and tax withheld on your sales all affect what you finally "
            "pay. The calculators below work out each part.",
        ],
        "tools": [("Business tax calculator", "BusinessCalculator"),
                  ("AOP tax calculator", "AOPCalculator"),
                  ("Super tax (4C) calculator", "TaxCalculator4C"),
                  ("Advance tax calculator", "advance_tax_calculator"),
                  ("Income tax rates", "income_tax_rates")],
        "keywords": ["business", "aop", "partnership", "company", "companies", "minimum tax", "turnover",
                     "super tax", "section 4c", "advance tax"],
        "ai_q": "Business individual aur AOP ke liye is saal tax kaise calculate hota hai?",
    },
    "property": {
        "title": "Property Tax in Pakistan — Buying, Selling, Rent and Capital Gains",
        "h1": "Property tax in Pakistan",
        "description": "Guides on property taxes in Pakistan: advance tax on purchase and sale (236K, 236C), "
                       "rental income, capital gains and FBR property values — with calculators.",
        "intro": [
            "Buying and selling immovable property brings advance tax under sections 236K and 236C, rent is "
            "taxed as income from property, and a sale can also create capital gains tax.",
            "The amount depends on the FBR value of the property, how long you held it and whether you are on "
            "the Active Taxpayers List. Use the calculators below for your case.",
        ],
        "tools": [("Property and rental tax calculator", "PropertyCalculator"),
                  ("Capital gains tax calculator", "capital_gains_tax_calculator"),
                  ("Karachi FMV calculator", "karachi_fmv_calculator"),
                  ("WHT calculator (236C / 236K)", "Withholding_Tax_Card")],
        "keywords": ["property", "236c", "236k", "7e", "rent", "rental", "plot", "capital gain",
                     "immovable", "fmv", "valuation"],
        "ai_q": "Plot khareedne aur bechne par kaun kaun se tax lagte hain?",
    },
    "withholding": {
        "title": "Withholding Tax in Pakistan — Sections, Rates and Filer Status",
        "h1": "Withholding tax in Pakistan",
        "description": "Guides on withholding and advance tax in Pakistan: section-wise rates, filer vs "
                       "non-filer, ATL, adjustable vs final tax — with the WHT calculator and rate card.",
        "intro": [
            "Withholding tax is deducted at source on payments such as goods, services, contracts, rent, profit "
            "on debt and cash withdrawals. Some deductions are adjustable against your final liability; others "
            "are a final or minimum tax.",
            "Persons not on the Active Taxpayers List usually pay higher rates. Check your status with the ATL "
            "check and the exact rate for each section on the rate card.",
        ],
        "tools": [("WHT calculator", "Withholding_Tax_Card"),
                  ("Withholding tax rates", "withholding_tax_rates"),
                  ("ATL check", "atl_check")],
        "keywords": ["withholding", "wht", "section 153", "153", "231ab", "236", "151", "155", "advance tax",
                     "active taxpayer", "atl", "non-filer", "filer"],
        "ai_q": "Supplier ko payment par section 153 ka WHT kitna deduct karna hai?",
    },
    "freelancers-it-exporters": {
        "title": "Tax for Freelancers and IT Exporters in Pakistan",
        "h1": "Tax for freelancers and IT exporters",
        "description": "Guides on how freelancers and IT and IT-enabled service exporters are taxed in "
                       "Pakistan, including foreign remittances and filing — with the freelancer calculator.",
        "intro": [
            "Income from exporting IT and IT-enabled services and from freelancing for foreign clients can fall "
            "under special regimes in the Income Tax Ordinance, depending on how the money is received and "
            "whether the exporter is registered as required.",
            "The freelancer calculator applies the rules for the current tax year. Keep bank records of foreign "
            "remittances; they support the regime you claim in your return.",
        ],
        "tools": [("Freelancer and IT export calculator", "freelancer_calculator"),
                  ("Income tax rates", "income_tax_rates")],
        "keywords": ["freelanc", "it export", "export of services", "154a", "software", "pseb", "fiverr",
                     "upwork", "remittance", "it services"],
        "ai_q": "Freelancer ki foreign income par Pakistan mein tax kaise lagta hai?",
    },
    "overseas-pakistanis": {
        "title": "Tax for Overseas Pakistanis — Residency, Foreign Income and Filing",
        "h1": "Tax for overseas Pakistanis",
        "description": "Guides for overseas Pakistanis: tax residency, foreign income, property and bank "
                       "accounts in Pakistan, remittances and filing a return from abroad.",
        "intro": [
            "Whether your foreign income is taxed in Pakistan depends on your residential status for the tax "
            "year (section 82). Pakistan-source income such as rent or property gains is taxable either way.",
            "Overseas Pakistanis who own property or bank accounts in Pakistan often need a return to stay on "
            "the Active Taxpayers List. The guides below cover residency, remittances and filing from abroad.",
        ],
        "tools": [("ATL check", "atl_check"),
                  ("Property and rental tax calculator", "PropertyCalculator"),
                  ("FBR IRIS guide", "fbr_iris_guide")],
        "keywords": ["overseas", "non-resident", "nonresident", "non resident", "abroad", "foreign income",
                     "residency", "resident", "roshan"],
        "ai_q": "Main abroad rehta hoon — kya meri foreign income par Pakistan mein tax lagega?",
    },
}

ORDER = ["salary", "business", "property", "withholding", "freelancers-it-exporters", "overseas-pakistanis"]
