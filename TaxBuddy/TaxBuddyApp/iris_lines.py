"""
TaxBuddyApp/iris_lines.py — IRIS withholding / adjustable-tax lines explained (Batch 14).

People copy these lines from the IRIS return into Google (Search Console, Sept-Nov 2026).
For each line: what it covers, and which row of the WHT calculator (WHTRate, checked against
the Ordinance by wht_law_audit) holds the 2026-27 rate. Rates are read from the database at
render time, never typed here. IRIS form codes are not listed: only the wording people search.
"""
from django.urls import reverse

TAX_YEAR = "2026-2027"

# label: the wording of the IRIS line (as searched); uid: WHTRate row with the 2026-27 rate;
# treatment: shown instead of the row's tax type when the law treats this line differently.
IRIS_LINES = [
    {"label": "Payment for services u/s 153(1)(b) @15%",
     "uid": "153_prof_2627",
     "what": "Fees of independent professionals (doctors, lawyers, architects, accountants, software "
             "engineers or developers working on their own) paid by a prescribed person."},
    {"label": "Payment for specified services u/s 153(1)(b)",
     "uid": "153_svc7_2627",
     "what": "Services on the specified list in Division III of Part III of the First Schedule: transport, "
             "freight, courier, manpower, hotel, security, software, warehousing, engineering and the rest."},
    {"label": "Payment for services u/s 153(1)(b) (ATL / non-ATL) other than companies",
     "uid": "153_othsvc_2627",
     "what": "Services that are not on the specified list and not professional, IT or media services."},
    {"label": "Payment for IT / IT-enabled service u/s 153(1)(b) @4%",
     "uid": "153_it_2627",
     "what": "IT and IT-enabled services as defined in section 2 of the Ordinance."},
    {"label": "Payment for services u/s 153(1)(b) @8% u/c (42) of Part IV of Second Schedule",
     "uid": "153_port_2627",
     "what": "Operating a container, chemical or oil terminal at a sea-port, or an infrastructure project "
             "under the Investment Policy 1997. Clause (42) of Part IV of the Second Schedule says section "
             "153(3) does not apply to these payments, so the tax deducted is not minimum tax.",
     "treatment": "Adjustable (clause 42, Part IV, Second Schedule)"},
    {"label": "Payment for goods u/s 153(1)(a) (ATL / non-ATL) other than companies",
     "uid": "153_goods_ot_2627",
     "what": "Sale of goods by an individual or AOP to a prescribed person (not toll manufacturing)."},
    {"label": "Payment for goods u/s 153(1)(a) — companies",
     "uid": "153_goods_co_2627",
     "what": "Sale of goods by a company to a prescribed person (not toll manufacturing)."},
    {"label": "Payment for goods u/s 153(2A) through courier service @2%",
     "uid": "153_ecom_cod_2627",
     "what": "Goods or services ordered online and paid cash on delivery, with the tax collected by the courier."},
    {"label": "Tax on remitting amounts abroad through credit / debit / prepaid cards u/s 236Y",
     "uid": "236Y_2627",
     "what": "Payments abroad with a Pakistani credit, debit or prepaid card, collected by the bank."},
    {"label": "Sale / transfer of immovable property u/s 236C",
     "uid": "236C_2627",
     "what": "Advance tax collected from the seller when a property is registered or transferred.",
     "link": ("/articles/when-advance-tax-on-sale-or-transfer-of-immovable-property-becomes-minimum-tax/",
              "When 236C tax becomes minimum tax")},
    {"label": "Profit on debt u/s 151 from bank accounts / deposits",
     "uid": "151_bank_2627",
     "what": "Profit on bank savings accounts and term deposits, deducted by the bank."},
    {"label": "Profit on debt u/s 151 from NSC / PO deposits",
     "uid": "151_nss_2627",
     "what": "Profit on National Savings certificates and Post Office deposits."},
    {"label": "Purchase by retailers u/s 236H",
     "uid": "236H_ret_2627",
     "what": "Advance tax collected by a manufacturer, distributor, dealer, wholesaler or commercial importer "
             "when selling to a retailer."},
    {"label": "Electricity bill of domestic consumer u/s 235",
     "uid": "235_dom_2627",
     "what": "Collected with the electricity bill of a domestic consumer who is not on the ATL, when the "
             "monthly bill is Rs 25,000 or more."},
    {"label": "Electricity bill of commercial consumer u/s 235",
     "uid": "235c_s3_2627",
     "what": "Collected with the electricity bill of a commercial consumer: 10% of a bill from Rs 501 to "
             "Rs 20,000; above Rs 20,000, Rs 1,950 plus 12% of the amount over Rs 20,000."},
    {"label": "Functions / gatherings charges u/s 236CB",
     "uid": "236CB_2627",
     "what": "Collected on the bill for a marriage hall, marquee, hotel or club function."},
    {"label": "Export of services u/s 154A",
     "uid": "154A_oth_2627",
     "what": "Foreign proceeds of exported services, deducted by the bank. Computer software, IT and IT-enabled "
             "services by PSEB-registered persons have a lower rate (0.25%).",
     "link": ("/freelancer-tax-calculator/", "Freelancer tax calculator")},
]


def _fmt(v, kind):
    v = float(v)
    s = f"{v:,.2f}".rstrip("0").rstrip(".")
    return f"Rs {s}" if kind == "fixed" else f"{s}%"


def iris_lines(tax_year=TAX_YEAR):
    """Rows for the page: label, what, ATL and non-ATL rate and treatment from WHTRate.
    A line whose row is missing or inactive is left out rather than shown without a rate."""
    from .models import WHTRate
    rows = {r.uid: r for r in WHTRate.objects.filter(
        tax_year=tax_year, is_active=True, uid__in=[x["uid"] for x in IRIS_LINES])}
    calc = reverse("Withholding_Tax_Card")
    out = []
    for x in IRIS_LINES:
        r = rows.get(x["uid"])
        if r is None:
            continue
        out.append({
            "label": x["label"], "what": x["what"], "section": r.section,
            "filer": _fmt(r.filer, r.rate_kind), "non_filer": _fmt(r.non_filer, r.rate_kind),
            "slab": r.rate_kind == "slab",
            "treatment": x.get("treatment") or r.tax_type,
            "link": x.get("link") or (calc, "Withholding tax calculator"),
        })
    return out
