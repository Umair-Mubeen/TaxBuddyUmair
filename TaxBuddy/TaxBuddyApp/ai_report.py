"""
TaxBuddyApp/ai_report.py — Phase 6 weekly report for TaxBuddy Umair AI.

build(days=7) gathers, for the last `days` days:
  usage     answers, errors, stopped, cost, tokens, average seconds, per day
  quality   👍 / 👎 counts and the latest 👎 notes, answers with unconfirmed
            citations (cite_bad) and which sections, answers that used no tool
  routing   how many answers went to the larger model and why
  tools     most used tools
  accuracy  the last Golden Set runs (manage.py ai_test)

Shown at /admin/TaxBuddyApp/aiusage/report/ and by `manage.py ai_report`.
"""
import json
import re
from collections import Counter
from datetime import timedelta

from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone


def build(days=7):
    from .models import AIEvalRun, AIMessage, AIUsage

    since = timezone.now() - timedelta(days=days)
    qs = AIUsage.objects.filter(created__gte=since)
    tot = qs.aggregate(n=Count("id"), err=Count("id", filter=Q(status="error")),
                       stopped=Count("id", filter=Q(status="stopped")),
                       usd=Sum("cost_usd"), inp=Sum("input_tokens"), out=Sum("output_tokens"),
                       ms=Avg("latency_ms"))
    per_day = list(qs.annotate(day=TruncDate("created")).values("day")
                     .annotate(n=Count("id"), err=Count("id", filter=Q(status="error")), usd=Sum("cost_usd"))
                     .order_by("day"))

    tools, bad_secs, routed, verify = Counter(), Counter(), Counter(), Counter()
    no_tool = cite_bad = 0
    for s in qs.filter(status="ok").values_list("tools", flat=True):
        parts = [t for t in (s or "").split(",") if t]
        real = [t for t in parts if not t.startswith(("cite_bad:", "routed:", "verify:", "pv:"))]
        tools.update(real)
        if not real:
            no_tool += 1
        for t in parts:
            if t.startswith("cite_bad:"):
                cite_bad += 1
                bad_secs.update(x for x in t[9:].split("/") if x)
            elif t.startswith("routed:"):
                routed[t[7:].replace("_", " ")] += 1
            elif t.startswith("verify:"):
                verify[t[7:]] += 1

    msgs = AIMessage.objects.filter(role="assistant", created__gte=since)
    fb = msgs.aggregate(up=Count("id", filter=Q(feedback=1)), down=Count("id", filter=Q(feedback=-1)))
    down_cats = Counter()
    for note in msgs.filter(feedback=-1).values_list("feedback_note", flat=True):
        m = re.match(r"^\[(\w+)\]", note or "")
        down_cats[m.group(1) if m else "uncategorised"] += 1
    downs = list(msgs.filter(feedback=-1).order_by("-feedback_at")
                 .values("id", "feedback_note", "content", "feedback_at")[:10])
    for d in downs:
        d["content"] = (d["content"] or "")[:160]

    runs = list(AIEvalRun.objects.all()[:12])
    fails = []
    if runs:
        try:
            fails = [d for d in json.loads(runs[0].details or "[]") if d.get("result") == "FAIL"][:15]
        except ValueError:
            fails = []

    n = tot["n"] or 0
    rated = (fb["up"] or 0) + (fb["down"] or 0)
    return {
        "days": days, "since": since,
        "answers": n, "errors": tot["err"] or 0, "stopped": tot["stopped"] or 0,
        "cost": float(tot["usd"] or 0), "cost_per_answer": float(tot["usd"] or 0) / n if n else 0,
        "tokens_in": tot["inp"] or 0, "tokens_out": tot["out"] or 0,
        "avg_seconds": round((tot["ms"] or 0) / 1000, 1),
        "per_day": per_day,
        "thumbs_up": fb["up"] or 0, "thumbs_down": fb["down"] or 0,
        "satisfaction": round((fb["up"] or 0) * 100 / rated) if rated else None,
        "rating_rate": round(rated * 100 / n, 1) if n else None,     # Batch 33: share of answers rated (goal > 5%)
        "latest_down": downs,
        "cite_bad": cite_bad, "cite_bad_sections": bad_secs.most_common(10),
        "no_tool": no_tool,
        "routed": sum(routed.values()), "routed_why": routed.most_common(),
        "verify": verify.most_common(),
        "down_categories": down_cats.most_common(),
        "top_tools": tools.most_common(12),
        "eval_runs": runs, "eval_fails": fails,
        "cleanup": _cleanup_status(),
    }


def _cleanup_status():
    """Last ai_cleanup run (from its status file) and whether it is overdue or failed."""
    from datetime import datetime
    from .management.commands.ai_cleanup import read_status
    s = read_status()
    if not s:
        return {"line": "AI cleanup: NO RUN RECORDED — schedule the weekly cron", "alert": True}
    try:
        age = (timezone.now() - datetime.fromisoformat(s["at"])).days
    except (KeyError, ValueError, TypeError):
        age = None
    if not s.get("ok"):
        return {"line": f"AI cleanup: FAILED on {s.get('at', '?')[:10]} — {s.get('error', '')}", "alert": True}
    kind = "dry run" if s.get("dry_run") else "run"
    line = (f"AI cleanup: last {kind} {s['at'][:10]} ({age} days ago) — deleted chats {s.get('deleted_chats', 0)}, "
            f"idle chats {s.get('idle_chats', 0)}, uploads {s.get('uploads', 0)}")
    overdue = age is None or age > 8 or s.get("dry_run")
    return {"line": line + (" — OVERDUE: the weekly cron did not run" if age is not None and age > 8 else ""),
            "alert": bool(overdue)}


def as_text(r):
    """Plain-text version for the management command / cron mail."""
    lines = [f"TaxBuddy Umair AI — last {r['days']} days",
             f"Answers {r['answers']} · errors {r['errors']} · stopped {r['stopped']} · "
             f"cost ${r['cost']:.4f} (${r['cost_per_answer']:.5f}/answer) · avg {r['avg_seconds']}s",
             f"Feedback: 👍 {r['thumbs_up']}  👎 {r['thumbs_down']}"
             + (f"  ({r['satisfaction']}% positive)" if r["satisfaction"] is not None else "")
             + (f"  · rated {r['rating_rate']}% of answers" if r.get("rating_rate") is not None else ""),
             f"Unconfirmed citations: {r['cite_bad']} answers"
             + (" — " + ", ".join(f"s.{s} ({c})" for s, c in r["cite_bad_sections"]) if r["cite_bad_sections"] else ""),
             f"Answers without any tool: {r['no_tool']}",
             f"Routed to larger model: {r['routed']}"
             + (" — " + ", ".join(f"{w} ({c})" for w, c in r["routed_why"]) if r["routed_why"] else ""),
             "Top tools: " + ", ".join(f"{t} ({c})" for t, c in r["top_tools"][:8]),
             "Answer status: " + (", ".join(f"{k} ({c})" for k, c in r.get("verify", [])) or "—"),
             "👎 by problem: " + (", ".join(f"{k} ({c})" for k, c in r.get("down_categories", [])) or "—")]
    if r["eval_runs"]:
        for name in sorted({x.scope or "golden" for x in r["eval_runs"]}):
            runs = [x for x in r["eval_runs"] if (x.scope or "golden") == name]
            lines.append(f"Tests ({name}): " + "  ".join(f"{x.created:%d %b} {x.score}%" for x in reversed(runs)))
    if r.get("cleanup"):
        lines.append(("⚠️ " if r["cleanup"]["alert"] else "") + r["cleanup"]["line"])
    for d in r["latest_down"][:5]:
        lines.append(f"  👎 #{d['id']}: {d['feedback_note'] or '(no note)'}")
    return "\n".join(lines)