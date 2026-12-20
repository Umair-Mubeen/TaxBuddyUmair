"""
python manage.py audit_wht_rates            # report only (changes nothing)
python manage.py audit_wht_rates --apply    # correct the rows that differ from the law and add missing rows

Checks every WHTRate row (tax year 2026-27) against the law text — TaxBuddyApp/wht_law_audit.py holds
the rate, non-ATL rate and tax type for each row and the statutory words they rest on (the words are
looked up in the bundled Ordinance every run). The law text wins over any rate card.
"""
from django.core.management.base import BaseCommand

from TaxBuddyApp import wht_law_audit as W
from TaxBuddyApp.models import WHTRate


class Command(BaseCommand):
    help = "Audit the WHT rate card (WHTRate) against the Income Tax Ordinance text"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="write the law's values to the database")

    def handle(self, *a, **o):
        rows = list(WHTRate.objects.filter(tax_year="2026-2027"))
        res = W.audit(rows)
        bad = [r for r in res if r["problems"]]
        gaps = [r for r in res if r["evidence_missing"]]
        review = [r["uid"] for r in res if r["review"]]
        have = {r.uid for r in rows}
        missing_rows = [n for n in list(W.NEW_ROWS) + list(W.B49_ROWS) + list(W.B50_ROWS) + list(W.B52_ROWS) if n[0] not in have]
        retired = sorted(r.uid for r in rows if r.uid in W.RETIRED and r.is_active)
        unchecked = sorted(have - set(W.EXPECT) - set(W.RETIRED))

        self.stdout.write(f"Rows checked against the law: {len(res)} of {len(rows)}")
        for r in res:
            if r["problems"]:
                self.stdout.write(self.style.ERROR(f"  ✗ {r['uid']}: " + "; ".join(r["problems"])))
        for r in gaps:
            self.stdout.write(self.style.WARNING(f"  ? {r['uid']}: law words not found — {r['evidence_missing']}"))
        if missing_rows:
            self.stdout.write(f"Rows the law has but the card lacks: {', '.join(n[0] for n in missing_rows)}")
        if review:
            self.stdout.write(f"Non-ATL rate not settled by the text (filer rate checked only): {', '.join(review)}")
        for uid in retired:
            self.stdout.write(self.style.ERROR(f"  ✗ {uid}: still shown, but {W.RETIRED[uid]}"))
        for uid, c in W.CARD_OVER.items():
            self.stdout.write(f"  card {uid}: FBR card {c['filer']:g} / {c['non_filer']:g} used; law text: {c['law']}")
        if unchecked:
            self.stdout.write(f"Not covered by the audit: {', '.join(unchecked)}")

        if not o["apply"]:
            self.stdout.write(self.style.SUCCESS(f"\n{len(bad)} row(s) differ from the law, {len(missing_rows)} missing, {len(retired)} to retire. "
                                                 "Nothing changed (use --apply)."))
            return
        fixed = 0
        for r in bad:
            WHTRate.objects.filter(uid=r["uid"]).update(**r["fix"])
            fixed += 1
        for r in res:
            if not r["problems"] and r["fix"].get("sub"):
                WHTRate.objects.filter(uid=r["uid"]).update(sub=r["fix"]["sub"])
        n = WHTRate.objects.count()
        for i, row in enumerate(missing_rows):
            uid, section, cat, name, sub, kind, filer, late, nonf, nature, ttype, _words = row[:12]
            smin, smax, base = (tuple(row[12:15]) + (None, None, None))[:3]      # B49 rows carry slab fields
            WHTRate.objects.update_or_create(uid=uid, defaults=dict(
                section=section, cat=cat, name=name, sub=sub, rate_kind=kind, filer=filer, late_filer=late,
                non_filer=nonf, nature=nature, tax_type=ttype, tax_year="2026-2027", is_active=True,
                sort_order=n + i, slab_min=smin, slab_max=smax, base_tax=base))
        WHTRate.objects.filter(uid__in=retired).update(is_active=False)
        self.stdout.write(self.style.SUCCESS(f"\nCorrected {fixed} row(s), added {len(missing_rows)} row(s), retired {len(retired)} row(s)."))
