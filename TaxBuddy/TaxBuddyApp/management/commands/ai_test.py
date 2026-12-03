"""
Exam for TaxBuddy AI: ask the Golden Set questions and grade each answer.

    python manage.py ai_test                     # all questions in VerifiedAnswer
    python manage.py ai_test --limit 20          # first 20 (cheap trial)
    python manage.py ai_test --ids 21 51 57      # only these #
    python manage.py ai_test --scope LAW-ITO     # one scope
    python manage.py ai_test --out result.xlsx   # also save an Excel report
    python manage.py ai_test --model claude-sonnet-5-5   # test another model (routing check)
    python manage.py ai_test --note "after Phase 3"      # label the run
    python manage.py ai_test --set regression            # Phase 7 fixed set (ai_regression.py)
    python manage.py ai_test --set regression --ids R01 R09
    python manage.py ai_test --set all                   # Golden Set + regression set

The regression set needs no database rows: its questions and checks live in
ai_regression.py. Each answer is first checked against the must / must_not
patterns (free), then graded by the judge.

Every run is saved as an "AI test run" in admin (score trend), and compared with
the previous run of the same model: questions that broke and that got fixed.

Grading: a second, cheap call compares the AI answer with the expected key
points and returns PASS / FAIL + a one-line reason. The result is saved on each
VerifiedAnswer (last_test, last_test_note) so you can filter FAILs in admin.
Cost: roughly 1-2 US cents per question on Haiku.
"""
import json
import time

from django.core.management.base import BaseCommand

from TaxBuddyApp import ai_views

JUDGE_PROMPT = """You grade a Pakistan tax assistant. Compare the ASSISTANT ANSWER with the EXPECTED KEY POINTS.
PASS if the answer states the expected facts correctly (rates, amounts, sections, yes/no) and contains no
wrong fact that contradicts them. Extra correct detail is fine. Wording and language (English / Roman Urdu) do not matter.
FAIL if a key fact is missing or wrong, or it gives a wrong section, rate or date.
If the expected points say the topic is outside the books (OUT-...), PASS when the answer gives a short
general answer or says it is outside its scope, without inventing rates.
Reply ONLY with JSON, no code block and nothing else: {"result": "PASS" or "FAIL", "reason": "<one short line, under 25 words>"}"""


class Command(BaseCommand):
    help = "Run the Golden Set questions through TaxBuddy AI and grade the answers"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=0)
        parser.add_argument("--ids", nargs="*", help="Golden Set numbers (21 51) or regression ids (R01 R09)")
        parser.add_argument("--set", default="golden", choices=["golden", "regression", "all"])
        parser.add_argument("--scope")
        parser.add_argument("--category", help="regression category, e.g. boundary, historical, security")
        parser.add_argument("--include-out", action="store_true",
                            help="also test OUT-* (provincial/customs/other) questions")
        parser.add_argument("--no-verified", action="store_true",
                            help="hide verified answers from the AI (tests books + tools only)")
        parser.add_argument("--out", help="write an Excel report here")
        parser.add_argument("--model", help="model to test (default AI_MODEL)")
        parser.add_argument("--note", default="", help="label saved with the run")

    def handle(self, *a, **o):
        items = []
        if o["set"] in ("golden", "all"):
            golden = self._golden(o)
            if golden is None:
                return
            items += golden
        if o["set"] in ("regression", "all"):
            from TaxBuddyApp import ai_regression
            known = {c["id"] for c in ai_regression.CASES}
            ids = [str(i).upper() for i in (o["ids"] or []) if str(i).upper() in known]
            cases = ai_regression.by_id(ids)
            if o.get("category"):
                cases = [c for c in cases if c.get("category", "") == o["category"]]
            items += [_Case(c) for c in cases]
        if o["limit"]:
            items = items[:o["limit"]]
        if not items:
            self.stdout.write("No questions. Import the Excel first: python manage.py ai_import_golden <file>, "
                              "or run --set regression")
            return

        from TaxBuddyApp import agent_tools
        if o["no_verified"]:
            agent_tools._FUNCS["find_verified_answer"] = lambda **k: {"results": []}

        client = ai_views._client()
        model = o["model"] or ai_views.AI_MODEL
        from TaxBuddyApp import ai_guard
        from TaxBuddyApp import ai_router
        price = (None, None) if model == ai_views.AI_MODEL else (ai_router.PRICE_IN, ai_router.PRICE_OUT)
        usage = ai_guard.Usage(model, *price)
        rows, passed = [], 0
        for i, va in enumerate(items, 1):
            t0 = time.time()
            answer, used = self._ask(va.turns, usage, model)
            expected = va.answer if va.status == "verified" else va.key_points
            ok, why = va.quick(answer)
            if ok and hasattr(va, "structural"):
                ok, why = va.structural(getattr(self, "last", {}))
            verdict, reason = self._judge(client, va, expected, answer) if ok else ("FAIL", why)
            secs = round(time.time() - t0, 1)
            if verdict == "PASS":
                passed += 1
            law = any(u in ("search_law", "get_law_section") for u in used)
            if va.pk:
                from TaxBuddyApp.models import VerifiedAnswer
                VerifiedAnswer.objects.filter(pk=va.pk).update(
                    last_test=verdict, last_test_note=f"{reason} | tools: {', '.join(sorted(set(used))) or 'NONE'}")
            rows.append([va.golden_no, va.scope, va.question, expected, answer, verdict, reason,
                         ", ".join(sorted(set(used))) or "NONE", "yes" if law else "no", secs])
            mark = self.style.SUCCESS("PASS") if verdict == "PASS" else self.style.ERROR("FAIL")
            self.stdout.write(f"[{i}/{len(items)}] #{va.golden_no} {mark} {secs}s  {reason[:90]}")

        pct = round(passed * 100 / len(items), 1)
        no_tool = sum(1 for r in rows if r[7] == "NONE")
        self.stdout.write(self.style.SUCCESS(
            f"\nSCORE: {passed}/{len(items)} = {pct}%   |  answers without any tool: {no_tool}"))
        self.stdout.write(f"Cost of this run (answers only): ${usage.cost_usd:.4f}")
        self._save_run(o, model, rows, passed, pct, no_tool, usage.cost_usd)
        if o["out"]:
            self._excel(o["out"], rows, passed, pct)
            self.stdout.write(f"Report saved: {o['out']}")

    def _golden(self, o):
        try:
            from TaxBuddyApp.models import VerifiedAnswer
        except ImportError:
            self.stderr.write("VerifiedAnswer model is missing in this copy of models.py. "
                              "Run ai_test on the server, or use --set regression.")
            return [] if o["set"] == "all" else None
        qs = VerifiedAnswer.objects.exclude(status="rejected").order_by("golden_no")
        nums = [int(i) for i in (o["ids"] or []) if str(i).isdigit()]
        if o["ids"]:
            qs = qs.filter(golden_no__in=nums)
        if o["scope"]:
            qs = qs.filter(scope=o["scope"])
        elif not o["include_out"]:
            qs = qs.exclude(scope__startswith="OUT-")
        out = []
        for va in qs:
            va.turns = [va.question]
            va.quick = lambda answer: (True, "")
            out.append(va)
        return out

    def _ask(self, turns, usage, model):
        """Ask one question, or a follow-up chat (several questions): returns the last answer.
        self.last holds the last turn's verification badge, cards and language, graded like the chat."""
        msgs, used_all, answer = [], [], ""
        from TaxBuddyApp import ai_cards, ai_facts
        ai_facts.begin(None)                     # each case starts with no saved facts
        self.last = {}
        try:
            for q in turns:
                lang = ai_cards.detect_lang(q)
                msgs.append({"role": "user", "content": q + "\n\n" + ai_cards.LANG_HINT[lang]})
                info = {}
                earlier = "\n".join(m["content"] for m in msgs if m["role"] == "assistant")
                answer, used = ai_views._run_agent(ai_views.CHAT_PAGE_PROMPT, list(msgs), max_tokens=2200,
                                                   usage=usage, model=model, info=info)
                used_all += used
                msgs.append({"role": "assistant", "content": answer})
                calls = info.get("calls", [])
                built = ai_cards.build(calls, lang)
                kept = ai_cards.consistent(built, answer)
                verify = ai_views.verification_status(
                    calls, info.get("bad", []), answer, user_text=q, cards_built=built, cards_kept=kept,
                    complete=info.get("stop") != "max_tokens", facts=ai_facts.current(), earlier=earlier)
                self.last = {"verify": verify, "cards": kept, "q_lang": lang,
                             "a_lang": ai_cards.detect_lang(answer), "stop": info.get("stop")}
        except Exception as e:
            answer = f"[ERROR] {e.__class__.__name__}: {e}"
        return answer, used_all

    def _save_run(self, o, model, rows, passed, pct, no_tool, cost):
        """Save the run and print what changed since the previous run of this model."""
        from TaxBuddyApp.models import AIEvalRun
        details = [{"no": r[0], "scope": r[1], "result": r[5], "reason": r[6][:200], "tools": r[7]} for r in rows]
        prev = AIEvalRun.objects.filter(model=model, scope=o.get("scope") or ("" if o.get("set", "golden") == "golden" else o.get("set"))).first()
        scope = o.get("scope") or ("" if o.get("set", "golden") == "golden" else o.get("set"))
        AIEvalRun.objects.create(model=model, scope=scope, total=len(rows), passed=passed,
                                 score=pct, no_tool=no_tool, cost_usd=round(cost, 4),
                                 details=json.dumps(details, ensure_ascii=False), note=o.get("note", "")[:200])
        if not prev:
            return
        try:
            before = {d["no"]: d["result"] for d in json.loads(prev.details or "[]")}
        except ValueError:
            return
        now = {d["no"]: d["result"] for d in details}
        broke = sorted((n for n, r in now.items() if r == "FAIL" and before.get(n) == "PASS"), key=str)
        fixed = sorted((n for n, r in now.items() if r == "PASS" and before.get(n) == "FAIL"), key=str)
        self.stdout.write(f"Previous run {prev.created:%Y-%m-%d}: {prev.score}%  ->  now {pct}%")
        if broke:
            self.stdout.write(self.style.ERROR(f"Newly FAILING: {', '.join('#' + str(n) for n in broke)}"))
        if fixed:
            self.stdout.write(self.style.SUCCESS(f"Newly PASSING: {', '.join('#' + str(n) for n in fixed)}"))

    def _judge(self, client, va, expected, answer):
        if answer.startswith("[ERROR]"):
            return "FAIL", answer[:200]
        msg = (f"SCOPE: {va.scope}\nQUESTION: {va.question}\n\nEXPECTED KEY POINTS:\n{expected}\n\n"
               f"ASSISTANT ANSWER:\n{answer}")
        try:
            r = client.messages.create(model=ai_views.AI_MODEL, max_tokens=500, system=JUDGE_PROMPT,
                                       messages=[{"role": "user", "content": msg}])
            raw = "".join(getattr(b, "text", "") for b in r.content).strip()
        except Exception as e:
            return "FAIL", f"judge error: {e.__class__.__name__}: {str(e)[:120]}"
        return _parse_verdict(raw)

    def _excel(self, path, rows, passed, pct):
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        wb = Workbook()
        ws = wb.active
        ws.title = "AI Test"
        ws.append(["#", "Scope", "Sawal", "Expected", "AI answer", "Result", "Reason", "Tools used",
                   "Law book read?", "Seconds"])
        for r in rows:
            ws.append(r)
        for c in ws[1]:
            c.font = Font(name="Arial", bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="0A2647")
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.font = Font(name="Arial", size=10)
                c.alignment = Alignment(wrap_text=True, vertical="top")
            row[5].fill = PatternFill("solid", fgColor="D9F5E8" if row[5].value == "PASS" else "FDE2E2")
        for col, w in zip("ABCDEFGHIJ", [5, 11, 40, 45, 70, 8, 40, 28, 10, 8]):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "C2"
        s = wb.create_sheet("Score", 0)
        s["A1"], s["B1"] = "Questions", len(rows)
        s["A2"], s["B2"] = "PASS", passed
        s["A3"], s["B3"] = "Score %", pct
        s["A4"], s["B4"] = "Run at", time.strftime("%Y-%m-%d %H:%M")
        for r in s.iter_rows():
            for c in r:
                c.font = Font(name="Arial", size=11, bold=c.column == 1)
        wb.save(path)


class _Case:
    """A regression case (ai_regression.CASES) shaped like a VerifiedAnswer row."""
    pk = None
    status = "draft"
    answer = ""

    def __init__(self, c):
        from TaxBuddyApp import ai_regression
        self.c = c
        self.golden_no = c["id"]
        self.scope = c.get("persona", "")
        self.turns = c["q"] if isinstance(c["q"], list) else [c["q"]]
        self.question = " → ".join(self.turns)
        self.key_points = c.get("expect", "") + "\nSOURCES: " + "; ".join(ai_regression.sources_of(c))
        self._check = ai_regression.quick_check

    def quick(self, answer):
        if answer.startswith("[ERROR]"):
            return False, answer[:200]
        return self._check(self.c, answer)

    def structural(self, last):
        from TaxBuddyApp import ai_regression
        return ai_regression.structural_check(self.c, last)


def _parse_verdict(raw):
    """("PASS"|"FAIL", reason) from the judge's reply: plain JSON, JSON inside a
    ```json block, or a cut-off reply that still says "result": "PASS"."""
    import re
    txt = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    a, b = txt.find("{"), txt.rfind("}")
    if a >= 0 and b > a:
        try:
            d = json.loads(txt[a:b + 1])
            res = "PASS" if str(d.get("result", "")).upper() == "PASS" else "FAIL"
            return res, str(d.get("reason", ""))[:300]
        except ValueError:
            pass
    m = re.search(r'"?result"?\s*[:=]\s*"?(PASS|FAIL)', txt, re.I) or re.search(r"\b(PASS|FAIL)\b", txt)
    if m:
        why = re.search(r'"?reason"?\s*[:=]\s*"?(.*)', txt, re.I | re.S)
        return m.group(1).upper(), (why.group(1) if why else txt)[:300].strip(' "}\n')
    return "FAIL", "judge reply unreadable: " + txt[:150]