"""
TaxBuddyApp/ai_review.py — admin review queue and answer audit for TaxBuddy Umair AI.

queue(days, kind) lists assistant answers of the last `days` days:
  badge   the verification badge came out not_verified / partial / insufficient / review
  down    the user gave 👎
  all     badge + down
  audit   every answer that carries an evidence ledger (to spot-check "verified" answers too)
For each: the question before it, an answer excerpt, the badge, the dimensions that failed, the claim
counts (supported / secondary / missing / contradicted), the feedback note, and links.

detail(mid) is the audit view of one answer: question, full answer, the verification decision and
each dimension, every extracted claim with its supporting / contradicting evidence (law excerpt,
provisos next to it, document version, tool), missing evidence, and the calculator results.

Answers saved before evidence logging have no ledger: they are shown as "legacy" and never relabelled.
Read-only; no new tables. Shown at /admin/TaxBuddyApp/aiusage/review/ (CSV with ?format=csv).
"""
import csv
import io
import json
import re
from collections import Counter
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

BAD = ("not_verified", "partial", "insufficient", "review")
KINDS = ("all", "badge", "down", "audit")
LIMIT = 300
GOOD_RESULTS = ("supported",)
SECONDARY_RESULTS = ("supported_secondary",)
MISSING_RESULTS = ("unsupported", "not_applicable_year", "exceptions_not_addressed")
CONTRA_RESULTS = ("contradicted", "conflict", "fabricated")


def _data(sources):
    try:
        data = json.loads(sources or "")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _verify(sources):
    return _data(sources).get("verify")


def _failed(v):
    """Dimensions (new ledger) or checks (older answers) that did not pass."""
    v = v or {}
    out = []
    for name, d in (v.get("dimensions") or {}).items():
        if name != "overall" and isinstance(d, dict) and d.get("status") in ("fail", "partial", "not_established"):
            out.append(f"{name}: {d.get('reason') or d.get('status')}")
    for name, val in (v.get("checks") or {}).items():
        if isinstance(val, (list, tuple)) and val and val[0] == "fail":
            out.append(f"{name}: {val[1]}" if len(val) > 1 and val[1] else name)
    return out


def _category(note):
    m = re.match(r"^\[(\w+)\]\s*(.*)$", note or "", re.S)
    return (m.group(1), m.group(2)) if m else ("", note or "")


def _claim_counts(ledger):
    c = Counter()
    for cl in (ledger or {}).get("claims") or []:
        r = cl.get("result")
        c["supported" if r in GOOD_RESULTS else "secondary" if r in SECONDARY_RESULTS else
          "contradicted" if r in CONTRA_RESULTS else "missing"] += 1
    return dict(c)


def queue(days=7, kind="all"):
    from .models import AIMessage

    kind = kind if kind in KINDS else "all"
    since = timezone.now() - timedelta(days=days)
    msgs = AIMessage.objects.filter(role="assistant", created__gte=since)
    badge_q = Q()
    for s in BAD:
        badge_q |= Q(sources__contains=f'"status": "{s}"') | Q(sources__contains=f'"status":"{s}"')
    cond = {"badge": badge_q, "down": Q(feedback=-1), "audit": Q(sources__contains='"evidence"')}.get(
        kind, badge_q | Q(feedback=-1))
    rows, statuses, cats, checks = [], Counter(), Counter(), Counter()
    for m in msgs.filter(cond).select_related("conversation").order_by("-created")[:LIMIT]:
        data = _data(m.sources)
        v, ledger = data.get("verify"), data.get("evidence")
        status = (v or {}).get("status") or ""
        bad = status in BAD
        if kind == "audit":
            if not ledger:
                continue
        elif not bad and m.feedback != -1:
            continue
        if kind == "badge" and not bad:
            continue
        q = (AIMessage.objects.filter(conversation_id=m.conversation_id, role="user", id__lt=m.id)
             .order_by("-id").values_list("content", flat=True).first()) or ""
        cat, note = _category(m.feedback_note)
        failed = _failed(v) if (bad or kind == "audit") else []
        rows.append(dict(id=m.id, conversation_id=m.conversation_id, created=m.created,
                         question=q[:300], answer=m.content[:400], status=status,
                         label=(v or {}).get("label", ""), failed=failed, legacy=not ledger,
                         claims=_claim_counts(ledger), down=m.feedback == -1, category=cat, note=note,
                         msg_status=m.status))
        if bad:
            statuses[status] += 1
        if m.feedback == -1:
            cats[cat or "uncategorised"] += 1
        checks.update(f.split(":")[0] for f in failed)
    return dict(days=days, kind=kind, since=since, rows=rows, total=len(rows),
                statuses=statuses.most_common(), categories=cats.most_common(),
                checks=checks.most_common(), down=sum(1 for r in rows if r["down"]),
                badge=sum(1 for r in rows if r["status"] in BAD))


def detail(mid):
    """Everything a tax professional needs to audit one answer, or None."""
    from . import ai_evidence
    from .models import AIMessage
    m = AIMessage.objects.filter(pk=mid, role="assistant").select_related("conversation").first()
    if not m:
        return None
    data = _data(m.sources)
    v, ledger = data.get("verify") or {}, data.get("evidence")
    q = (AIMessage.objects.filter(conversation_id=m.conversation_id, role="user", id__lt=m.id)
         .order_by("-id").values_list("content", flat=True).first()) or ""
    claims = ai_evidence.expand(ledger) if ledger else []
    groups = {"contradicted": [c for c in claims if c["result"] in CONTRA_RESULTS],
              "missing": [c for c in claims if c["result"] in MISSING_RESULTS],
              "secondary": [c for c in claims if c["result"] in SECONDARY_RESULTS],
              "supported": [c for c in claims if c["result"] in GOOD_RESULTS]}
    tools = (ledger or {}).get("tools") or []
    calcs = [t for t in tools if t["tool"].startswith("calculate") or t["tool"] == "classify_loan_or_gift"]
    dims = [(k, d) for k, d in (v.get("dimensions") or {}).items()]
    return dict(message=m, question=q, answer=m.content, verify=v, status=v.get("status", ""),
                label=v.get("label", ""), dimensions=dims, legacy=not ledger, claims=claims, groups=groups,
                failed=_failed(v), tools=tools, calcs=calcs,
                tax_year=(ledger or {}).get("tax_year") or {}, truncated=(ledger or {}).get("truncated", False),
                feedback=m.feedback, feedback_note=m.feedback_note)


def as_csv(r):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["message_id", "chat_id", "created", "badge", "failed_checks", "claims_supported",
                "claims_secondary", "claims_missing", "claims_contradicted", "legacy", "thumbs_down",
                "feedback_category", "feedback_note", "question", "answer_excerpt"])
    for x in r["rows"]:
        c = x.get("claims") or {}
        w.writerow([x["id"], x["conversation_id"], x["created"].strftime("%Y-%m-%d %H:%M"), x["status"],
                    " | ".join(x["failed"]), c.get("supported", 0), c.get("secondary", 0), c.get("missing", 0),
                    c.get("contradicted", 0), "yes" if x.get("legacy") else "", "yes" if x["down"] else "",
                    x["category"], x["note"], x["question"], x["answer"]])
    return buf.getvalue()
