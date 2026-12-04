"""
TaxBuddy Umair AI benchmark (TaxBuddyApp/ai_benchmark.py), graded by code — no model judges.

  python manage.py ai_benchmark --validate                  # check the cases only (no API call, no cost)
  python manage.py ai_benchmark --split dev --limit 30      # ask the live AI 30 dev cases
  python manage.py ai_benchmark --split holdout --reviewed-only   # the release measure
  python manage.py ai_benchmark --category withholding_rate --out bench.csv
  python manage.py ai_benchmark --export-review review.csv  # sheet for the tax professional
  python manage.py ai_benchmark --import-reviews review.csv # his "reviewed" / "rejected" marks

Answers go through the same streaming pipeline as the chat (tools, evidence check, evidence round),
with no chat saved. Each run is saved as an AIEvalRun (scope "benchmark:<split>").
"""
import csv
import json
import time

from django.core.management.base import BaseCommand

from TaxBuddyApp import ai_benchmark as B


class Command(BaseCommand):
    help = "Run or validate the TaxBuddy Umair AI benchmark"

    def add_arguments(self, p):
        p.add_argument("--validate", action="store_true", help="check the cases only; no API call")
        p.add_argument("--split", choices=["dev", "holdout", "all"], default="dev")
        p.add_argument("--category", default="", help="category prefix, e.g. withholding_rate or regression")
        p.add_argument("--ids", nargs="*", help="case ids")
        p.add_argument("--limit", type=int, default=0)
        p.add_argument("--reviewed-only", action="store_true")
        p.add_argument("--model", default="")
        p.add_argument("--out", default="", help="CSV of every answer and its grade")
        p.add_argument("--export-review", default="", help="write a review sheet (CSV) and stop")
        p.add_argument("--import-reviews", default="", help="read a filled review sheet (CSV) and stop")
        p.add_argument("--note", default="")

    def handle(self, *a, **o):
        items = [c for c in B.cases() if c["review"] != "rejected"]      # a rejected case never counts
        if o["import_reviews"]:
            return self._import(o["import_reviews"])
        if o["export_review"]:
            return self._export(o["export_review"], items)
        if o["validate"]:
            return self._validate(items)
        if o["split"] != "all":
            items = [c for c in items if c["split"] == o["split"]]
        if o["category"]:
            items = [c for c in items if c["category"].startswith(o["category"])]
        if o["ids"]:
            want = set(o["ids"])
            items = [c for c in items if c["id"] in want]
        if o["reviewed_only"]:
            items = [c for c in items if c["review"] == "reviewed"]
        if o["limit"]:
            items = items[:o["limit"]]
        if not items:
            self.stdout.write("No cases match. (--reviewed-only needs --import-reviews first.)")
            return
        self._run(items, o)

    # ── run ──────────────────────────────────────────────────────────────────
    def _ask(self, c, model):
        from TaxBuddyApp import ai_facts, ai_guard, ai_views
        ai_facts.begin(None)
        msgs, last, cost = [], {}, 0.0
        for q in c["turns"]:
            msgs.append({"role": "user", "content": q})
            info = {}
            for _ev in ai_views._stream_agent(ai_views.CHAT_PAGE_PROMPT, list(msgs), conv=None, user_msg=q,
                                              route=(model, None, None, "") if model else None, info=info):
                pass
            answer = info.get("answer") or ""
            usage = info.get("usage")
            cost += float(getattr(usage, "cost_usd", 0) or 0)
            msgs.append({"role": "assistant", "content": answer or "(no answer)"})
            last = {"answer": answer, "verify": info.get("verify"),
                    "tools": sorted({n for n, _a, _r in info.get("calls") or []})}
        return last, cost

    def _run(self, items, o):
        from TaxBuddyApp import ai_views
        model = o["model"] or ai_views.AI_MODEL
        rows, cost = [], 0.0
        for i, c in enumerate(items, 1):
            t0 = time.time()
            try:
                last, spent = self._ask(c, o["model"])
                cost += spent
                result, reasons, critical = B.grade(c, last["answer"], last["verify"])
            except Exception as e:
                last, result, reasons, critical = {"answer": "", "verify": None, "tools": []}, "FAIL", \
                    [f"error {e.__class__.__name__}: {str(e)[:120]}"], []
            badge = (last.get("verify") or {}).get("status")
            rows.append({"id": c["id"], "category": c["category"], "split": c["split"], "review": c["review"],
                         "result": result, "critical": critical, "reasons": reasons, "badge": badge,
                         "tools": last.get("tools", []), "answer": last.get("answer", ""),
                         "question": " || ".join(c["turns"]), "secs": round(time.time() - t0, 1)})
            mark = self.style.SUCCESS("PASS") if result == "PASS" else self.style.ERROR("FAIL")
            crit = self.style.ERROR(" CRITICAL") if critical else ""
            self.stdout.write(f"[{i}/{len(items)}] {c['id']} {mark}{crit} {badge} {rows[-1]['secs']}s "
                              f"{'; '.join(reasons)[:110]}")
        s = B.summary(rows)
        self.stdout.write(self.style.SUCCESS(f"\nSCORE: {s['passed']}/{s['total']} = {s['score']}%   "
                                             f"critical errors: {s['critical']}   cost: ${cost:.4f}"))
        for key in ("by_split", "by_category"):
            for k, v in s[key].items():
                self.stdout.write(f"  {k:<40} {v['passed']:>4}/{v['total']:<4} {v['score']}%")
        r = s["release"]
        self.stdout.write(f"Release measure (holdout + reviewed): {r['passed']}/{r['total']} = {r['score']}%, "
                          f"critical {r['critical']}" + ("" if r["total"] else "  — no reviewed holdout case yet"))
        self._save(rows, s, model, o, cost)
        if o["out"]:
            with open(o["out"], "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["id", "category", "split", "review", "result", "critical", "badge", "reasons",
                            "tools", "secs", "question", "answer"])
                for x in rows:
                    w.writerow([x["id"], x["category"], x["split"], x["review"], x["result"],
                                " | ".join(x["critical"]), x["badge"], " | ".join(x["reasons"]),
                                ", ".join(x["tools"]), x["secs"], x["question"], x["answer"]])
            self.stdout.write(f"Saved: {o['out']}")

    def _save(self, rows, s, model, o, cost):
        from TaxBuddyApp.models import AIEvalRun
        details = [{"no": x["id"], "scope": x["category"], "result": x["result"],
                    "reason": "; ".join(x["reasons"])[:200], "tools": ", ".join(x["tools"]),
                    "critical": bool(x["critical"])} for x in rows]
        AIEvalRun.objects.create(model=model, scope=f"benchmark:{o['split']}"[:40], total=s["total"],
                                 passed=s["passed"], score=s["score"],
                                 no_tool=sum(1 for x in rows if not x["tools"]), cost_usd=round(cost, 4),
                                 details=json.dumps(details, ensure_ascii=False),
                                 note=(o.get("note") or f"critical {s['critical']}")[:200])

    # ── validation and review ────────────────────────────────────────────────
    def _validate(self, items):
        from collections import Counter
        problems = B.validate(items)
        self.stdout.write(f"Cases: {len(items)}")
        for k, n in sorted(Counter(c["category"].split(":")[0] for c in items).items()):
            self.stdout.write(f"  {k:<32} {n}")
        sp = Counter(c["split"] for c in items)
        rv = Counter(c["review"] for c in items)
        self.stdout.write(f"Split: dev {sp['dev']}, holdout {sp['holdout']}   Review: "
                          + ", ".join(f"{k} {v}" for k, v in sorted(rv.items())))
        for cid, why in problems:
            self.stdout.write(self.style.ERROR(f"  ✗ {cid}: {why}"))
        self.stdout.write(self.style.SUCCESS("All cases valid.") if not problems else
                          self.style.ERROR(f"{len(problems)} problem(s)."))

    def _export(self, path, items):
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "category", "split", "question", "must_contain", "must_not_contain", "badge",
                        "law_words", "origin", "status (reviewed / rejected / draft)", "reviewer", "note"])
            for c in items:
                w.writerow([c["id"], c["category"], c["split"], " || ".join(c["turns"]), " && ".join(c["expect"]),
                            " && ".join(c["forbid"]), ",".join(str(x) for x in c["badge"] or []),
                            " | ".join(f"{b} {p}: {wd}" for b, p, wd in c["anchors"] if wd), c["origin"],
                            c["review"], "", ""])
        self.stdout.write(f"Review sheet: {path} ({len(items)} cases)")

    def _import(self, path):
        known = {c["id"] for c in B.cases()}
        try:
            with open(B.REVIEWS_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        n = 0
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                cid = (row.get("id") or "").strip()
                st = (row.get("status (reviewed / rejected / draft)") or row.get("status") or "").strip().lower()
                if cid in known and st in ("reviewed", "rejected", "draft"):
                    data[cid] = {"status": st, "reviewer": (row.get("reviewer") or "").strip()[:60],
                                 "note": (row.get("note") or "").strip()[:300]}
                    n += 1
        with open(B.REVIEWS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        self.stdout.write(f"{n} review mark(s) saved to {B.REVIEWS_FILE}")
