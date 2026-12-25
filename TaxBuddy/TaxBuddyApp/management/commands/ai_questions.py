"""
python manage.py ai_questions --out /root/ai_questions.html
python manage.py ai_questions --days 30 --mine 3fa9c2d1 --out /root/ai_questions.html

Read-only list of every question asked to TaxBuddy Umair AI, as one printable HTML page
(open it in Chrome -> Ctrl+P -> Save as PDF). Changes nothing in the database.

Who asked:
  * Claude (ai_test)  - regression / Golden Set runs. These call the engine directly, so they
                        leave no chat; only their count is known (AIEvalRun.total).
  * Owner / tests     - the browser whose id starts with --mine (Umair's own Chrome; Claude's
                        live tests in Chrome run in that same browser). Run once without
                        --mine, find your browser in the table, then run again with it.
  * Test burst        - any other browser that asked 8+ questions within 30 minutes.
  * Users             - everyone else.
ChatGPT, Claude and other AI crawlers only read pages (robots.txt keeps them off /api/ai-chat/),
so they cannot ask questions; none appear here.

The page holds visitors' questions (CNIC / NTN already masked when saved): keep it private.
"""
import html
from collections import Counter, defaultdict
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from TaxBuddyApp.models import AIEvalRun, AIMessage

BURST_N, BURST_MIN = 8, 30


def _bursts(msgs):
    """ids of messages that sit in a run of BURST_N+ questions within BURST_MIN minutes."""
    out, win = set(), timedelta(minutes=BURST_MIN)
    for i in range(len(msgs)):
        j = i
        while j + 1 < len(msgs) and msgs[j + 1].created - msgs[i].created <= win:
            j += 1
        if j - i + 1 >= BURST_N:
            out.update(m.id for m in msgs[i:j + 1])
    return out


class Command(BaseCommand):
    help = "Printable list of all questions asked to TaxBuddy Umair AI (read-only)"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=0, help="last N days (0 = all)")
        parser.add_argument("--mine", default="", help="first characters of your own browser id")
        parser.add_argument("--out", default="ai_questions.html")

    def handle(self, *args, **o):
        qs = AIMessage.objects.filter(role="user", imported=False).select_related("conversation")
        since = None
        if o["days"]:
            since = timezone.now() - timedelta(days=o["days"])
            qs = qs.filter(created__gte=since)
        msgs = list(qs.order_by("conversation__owner", "created"))

        by_owner = defaultdict(list)
        for m in msgs:
            by_owner[m.conversation.owner].append(m)
        mine = o["mine"].strip().lower()
        label, burst = {}, set()
        names = {}
        for n, (owner, lst) in enumerate(sorted(by_owner.items(), key=lambda kv: -len(kv[1])), 1):
            names[owner] = f"Browser {n} ({owner[:8]})"
            if mine and owner.lower().startswith(mine):
                for m in lst:
                    label[m.id] = "Owner / tests"
                continue
            b = _bursts(lst)
            burst |= b
            for m in lst:
                label[m.id] = "Test burst" if m.id in b else "Users"

        runs = AIEvalRun.objects.all()
        if since:
            runs = runs.filter(created__gte=since)
        runs = list(runs.order_by("created"))
        claude_q = sum(r.total for r in runs)

        count = Counter(label.values())
        rows_owner = "".join(
            f"<tr><td>{html.escape(names[o_])}</td><td>{len(l)}</td>"
            f"<td>{len({m.conversation_id for m in l})}</td>"
            f"<td>{timezone.localtime(l[0].created):%d %b %Y}</td><td>{timezone.localtime(l[-1].created):%d %b %Y}</td>"
            f"<td>{html.escape(label[l[0].id])}</td></tr>"
            for o_, l in sorted(by_owner.items(), key=lambda kv: -len(kv[1])))
        rows_runs = "".join(
            f"<tr><td>{timezone.localtime(r.created):%d %b %Y %H:%M}</td><td>{html.escape(r.scope or '-')}</td>"
            f"<td>{r.total}</td><td>{r.score}%</td><td>{html.escape(r.note or '')}</td></tr>" for r in runs)
        allm = sorted(msgs, key=lambda m: m.created)
        rows_q = "".join(
            f"<tr><td>{i}</td><td>{timezone.localtime(m.created):%d %b %Y %H:%M}</td>"
            f"<td>{html.escape(label[m.id])}</td><td>{html.escape(names[m.conversation.owner])}</td>"
            f"<td>{html.escape(m.content[:600])}{'…' if len(m.content) > 600 else ''}</td></tr>"
            for i, m in enumerate(allm, 1))

        period = f"last {o['days']} days" if o["days"] else "all time"
        page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>TaxBuddy AI questions</title>
<style>body{{font-family:Arial,sans-serif;font-size:11px;margin:24px;color:#111}}h1{{font-size:18px}}
h2{{font-size:14px;margin-top:22px}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #bbb;padding:4px 6px;vertical-align:top;text-align:left}}th{{background:#eef2f7}}
tr{{page-break-inside:avoid}}.k{{display:inline-block;margin:0 18px 8px 0}}.k b{{font-size:16px}}
@page{{size:A4;margin:12mm}}</style></head><body>
<h1>TaxBuddy Umair AI — questions asked ({period})</h1>
<p>Made {timezone.localtime():%d %b %Y %H:%M}. Private: visitors' questions, CNIC / NTN masked.</p>
<div><span class="k">Users<br><b>{count['Users']}</b></span>
<span class="k">Owner / tests<br><b>{count['Owner / tests']}</b></span>
<span class="k">Test bursts<br><b>{count['Test burst']}</b></span>
<span class="k">Claude regression (ai_test)<br><b>{claude_q}</b> in {len(runs)} runs</span>
<span class="k">ChatGPT / AI crawlers<br><b>0</b> (cannot ask)</span>
<span class="k">Browsers<br><b>{len(by_owner)}</b></span></div>
<h2>By browser</h2><table><tr><th>Browser</th><th>Questions</th><th>Chats</th><th>First</th><th>Last</th><th>Group</th></tr>{rows_owner}</table>
<h2>Claude regression runs (questions not stored)</h2><table><tr><th>Date</th><th>Set</th><th>Questions</th><th>Score</th><th>Note</th></tr>{rows_runs or '<tr><td colspan=5>None</td></tr>'}</table>
<h2>All questions</h2><table><tr><th>#</th><th>Date (PKT)</th><th>Group</th><th>Browser</th><th>Question</th></tr>{rows_q}</table>
</body></html>"""
        with open(o["out"], "w", encoding="utf-8") as f:
            f.write(page)
        self.stdout.write(f"{len(msgs)} chat questions ({dict(count)}), {claude_q} ai_test questions in "
                          f"{len(runs)} runs -> {o['out']}")
