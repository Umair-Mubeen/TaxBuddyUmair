"""
python manage.py ai_selfcheck

Checks, without any AI call, that the data the AI calculates from matches the law:
  1. The database slab tables (TaxBracket = salary, Business_AOP_Slab = clause (1))
     for every year in tax_rates_verified.py, row by row: band limits, rate, fixed tax.
  2. The law books load and key provisions are present (154A, Tenth Schedule rule 1,
     s.113 carry-forward, s.169(2), Division IVA rates, Division VIII).
  3. Each verified table is continuous (the fixed tax of a band = tax at the top of
     the band before it), so a typo in the table itself is caught.

Run it after editing slab tables in admin and after every deploy.
"""
from django.core.management.base import BaseCommand

from TaxBuddyApp import law_search, st_engine, tax_engine, tax_rates_verified as V


def _continuous(rows):
    bad = []
    for prev, cur in zip(rows, rows[1:]):
        lo, hi, rate, base_income, base_tax = prev
        top = hi if hi is not None else lo
        expect = round(base_tax + (top - base_income) * rate) if rate else base_tax
        if abs(expect - cur[4]) > 1:
            bad.append(f"band from {cur[0]:,}: fixed tax {cur[4]:,} but {expect:,} by the previous band")
    return bad


def compare(kind, year, db_rows):
    """List of differences between the database rows and the verified table."""
    verified, src = V.table(kind, year)
    if verified is None:
        return None, src
    out = []
    if len(db_rows) != len(verified):
        out.append(f"{len(db_rows)} rows in the database, {len(verified)} in the law")
    for i, (d, v) in enumerate(zip(db_rows, verified), 1):
        dlo, dhi, drate, dbase, dtax = d
        vlo, vhi, vrate, vbase, vtax = v
        if (dhi or 0) != (vhi or 0) or abs(drate - vrate) > 1e-9 or abs(dtax - vtax) > 1 or abs(dbase - vbase) > 1:
            out.append(f"row {i}: database {dlo:,.0f}-{(dhi or 0):,.0f} {drate * 100:g}% fixed {dtax:,.0f} on "
                       f"{dbase:,.0f} | law {vlo:,}-{(vhi or 0):,} {vrate * 100:g}% fixed {vtax:,} on {vbase:,}")
    return out, src


class Command(BaseCommand):
    help = "Check slab tables and law books used by TaxBuddy Umair AI"

    def handle(self, *a, **o):
        problems = 0
        self.stdout.write("1. Slab tables in the database vs the Ordinance")
        for kind, model_kind in (("salary", "salary"), ("business", "business")):
            for year in V.years(kind):
                try:
                    from TaxBuddyApp.models import Business_AOP_Slab, TaxBracket
                    model = TaxBracket if kind == "salary" else Business_AOP_Slab
                    rows = [(float(s.income_min), float(s.income_max) if s.income_max is not None else None,
                             float(s.rate), float(s.base_income), float(s.base_tax))
                            for s in model.objects.filter(year=year).order_by("income_min")]
                except Exception as e:
                    self.stdout.write(f"   {kind} {year}: database not readable ({e.__class__.__name__})")
                    problems += 1
                    continue
                if not rows:
                    self.stdout.write(f"   {kind} {year}: no rows in the database (the AI uses the verified table)")
                    continue
                diff, src = compare(kind, year, rows)
                if diff:
                    problems += 1
                    self.stdout.write(self.style.ERROR(f"   ✗ {kind} {year} differs from the law ({src}):"))
                    for d in diff:
                        self.stdout.write(f"       {d}")
                else:
                    self.stdout.write(self.style.SUCCESS(f"   ✓ {kind} {year}"))
        for y in V.NOT_IN_TEXT:
            self.stdout.write(f"   · {y}: not verifiable from the bundled Ordinance text")

        self.stdout.write("2. Verified tables are continuous")
        for kind in ("salary", "business"):
            for year in V.years(kind):
                bad = _continuous(V.table(kind, year)[0])
                problems += bool(bad)
                self.stdout.write(("   ✗ " if bad else "   ✓ ") + f"{kind} {year}" + (": " + "; ".join(bad) if bad else ""))

        self.stdout.write("3. Key provisions in the law books")
        checks = [
            ("ito", "154A", "no credit for foreign taxes paid"),
            ("ito", "154A", "opts not to be subject to final taxation"),
            ("ito", "113", "two] tax years"),
            ("ito", "169", "shall not be chargeable to tax under any head"),
            ("ito", "100BA", "Tenth Schedule"),
            ("ito", "4AB", "at the rate of ten percent"),
            ("ito", "169", "the excess tax collected under the Tenth Schedule"),
            ("sta", "8B", "shall not apply in case of fixed assets or Capital goods"),
            ("sta", "10", "along with the input tax as is not adjustable in terms of sub-section (1) of section 8B"),
            ("ito", "4AB", "no surcharge shall be payable"),
            ("ito", "7B", "exceeds [five] million"),
            ("ito", "151", "profit on debt is taxable under section 7B"),
            ("ito", "39", "from a person holding a National Tax Number"),
            ("ito", "182A", "[twenty-five] thousand in case of an individual"),
            ("ito", "154A", "where the exporter is registered with and duly certified"),
        ]
        for book, sec, words in checks:
            t = " ".join(((law_search.get_section(book, sec) or {}).get("text") or "").split())
            ok = words.lower() in t.lower()
            problems += not ok
            self.stdout.write(("   ✓ " if ok else "   ✗ ") + f"{book} s.{sec}: “{words}”")
        sched = [("Tenth", None, None, "increased by hundred percent"),
                 ("First", "III", "IVA", "0.25% of proceeds"),
                 ("First", "I", "VIII", "acquired on or"),
                 ("First", "I", "IIIA", "20% of the yield or profit paid by a banking company"),
                 ("First", "III", "IA", "20% of the yield or profit paid by a banking company"),
                 ("First", "III", "III", "software engineers or developers, working independently"),
                 ("First", "III", "III", "rate of tax shall be 4% in case of IT services"),
                 ("First", "IV", "X", "2.75% of the gross amount"),
                 ("First", "IV", "XVIII", "1.25% of the fair market value"),
                 ("First", "I", "IIB", "exceeding Rs. 500 million")]
        for sch, part, div, words in sched:
            t = " ".join(((law_search.get_schedule("ito", sch, part, division=div) or {}).get("text") or "").split())
            ok = words.lower() in t.lower()
            problems += not ok
            self.stdout.write(("   ✓ " if ok else "   ✗ ") + f"{sch} Schedule {part or ''} {div or ''}: “{words}”")

        self.stdout.write("4. Calculator rules match the law (tax year 2026-27)")
        from TaxBuddyApp import tax_profile as P
        rules = [
            ("s.4AB salaried (salary > 75%) = 0%", P.surcharge_for(2027, "individual", 1, "salary")[0] == 0.0),
            ("s.4AB non-salaried / AOP = 10%", P.surcharge_for(2027, "aop", 0, "aop")[0] == 0.10),
            ("s.4AB tax year 2026 salaried = 9%", P.surcharge_for(2026, "individual", 1, "salary")[0] == 0.09),
            ("s.7B bank profit = 20%", P.pod_rate(2027, "bank", "individual")[0] == 0.20),
            ("s.7B other profit on debt = 15%", P.pod_rate(2027, "other", "individual")[0] == 0.15),
            ("s.7B limit Rs 5 million", P.POD_7B_LIMIT == 5_000_000),
            ("s.4C 8% above Rs 500 million", tax_engine.super_tax_4c(600e6, "2026-2027")["result"]["rate_percent"] == 8),
            ("s.4C nil at Rs 500 million", tax_engine.super_tax_4c(500e6, "2026-2027")["result"]["super_tax"] == 0),
            ("s.154A PSEB 0.25% / other 1%", (P.PSEB_RATE, P.OTHER_RATE) == (0.0025, 0.01)),
            ("s.4AB mixed income with any salary, tax year 2027 = 0%",
             tax_engine.surcharge_eligibility("2026-2027", "individual", 1, 20_000_000)["rate"] == 0.0),
            ("s.4AB not at exactly Rs 10 million",
             not tax_engine.surcharge_eligibility("2026-2027", "individual", 0, 10_000_000)["applies"]),
            ("s.8B: 1.8m output, 2m input incl. 0.3m fixed assets -> 1.92m admissible, nil payable, 0.2m c/f",
             (lambda r: (r["admissible_input"], r["payable_sales_tax"], r["total_unadjusted_input"])
              == (1_920_000, 0, 200_000))(st_engine.input_tax_adjustment(1_800_000, 2_000_000, 300_000)["result"])),
        ]
        from TaxBuddyApp import ai_regimes
        for k, e in ai_regimes.REGIMES.items():
            ok = ai_regimes.evidence(e)["found"]
            problems += not ok
            self.stdout.write(("   ✓ " if ok else "   ✗ ") + f"regime {e['provision']}: {e['regime']}")
        from TaxBuddyApp import wht_law_audit as W
        try:
            from TaxBuddyApp.models import WHTRate
            wres = W.audit(WHTRate.objects.filter(tax_year="2026-2027"))
            wbad = [r["uid"] for r in wres if r["problems"]]
            problems += bool(wbad)
            self.stdout.write(("   ✗ " if wbad else "   ✓ ") + f"WHT rate card vs law: {len(wres)} rows checked"
                              + (f", differ: {', '.join(wbad)} (python manage.py audit_wht_rates)" if wbad else ""))
        except Exception as e:
            self.stdout.write(f"   · WHT rate card not readable ({e.__class__.__name__})")
        ev = P.law_evidence()
        for e in ev:
            problems += not e["found"]
            self.stdout.write(("   ✓ " if e["found"] else "   ✗ ") + f"s.154A rule — {e['rule']} ({e['source']})")
        for label, ok in rules:
            problems += not ok
            self.stdout.write(("   ✓ " if ok else "   ✗ ") + label)
        self.stdout.write("   · Earlier tax years: only the slab tables above and the year rules written in "
                          "tax_profile / tax_engine (4AB, 7B, 4C) — their source Finance Acts are not in the library")

        self.stdout.write(self.style.SUCCESS("\nAll checks passed.") if not problems
                          else self.style.ERROR(f"\n{problems} problem(s) found."))