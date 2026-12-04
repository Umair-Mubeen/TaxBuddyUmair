"""
Evidence round (ai_views.evidence_gaps / _repair_answer): when the badge shows statements the law text
did not back, the model gets ONE chance to read the provisions and rewrite; the rewrite is kept only if
its badge is better.

    python manage.py test TaxBuddyApp.tests_ai_repair --settings=TaxBuddy.settings.local

Unit tests with a scripted model (no API call).
"""
import json
from types import SimpleNamespace as N
from unittest import mock

from django.test import TestCase, override_settings

from . import ai_views
from .models import AIConversation, AIMessage
from .tests_ai_reliability import _Msg, _Stream

SCHED = {"book": "ito", "schedule": "first", "part": "III", "division": "III"}
GOOD = "A company in toll manufacturing has tax deducted at 9% of the gross amount."
BAD = GOOD + " A retailer pays 17%."


def _tool(i, name, inp):
    return N(type="tool_use", id=f"t{i}", name=name, input=inp)


def _text(t):
    return N(type="text", text=t)


class RepairTests(TestCase):
    def setUp(self):
        self.conv = AIConversation.objects.create(owner="o", cid="rep1", title="t")
        AIMessage.objects.create(conversation=self.conv, role="user", content="q")

    def _run(self, stream_msgs, create_msgs, repair=True):
        streams, creates = iter(stream_msgs), iter(create_msgs)
        client = mock.Mock()
        client.messages.stream.side_effect = lambda **k: _Stream(next(streams))
        client.messages.create.side_effect = lambda **k: next(creates)
        with mock.patch.object(ai_views, "_client", return_value=client), \
                mock.patch.object(ai_views, "EVIDENCE_REPAIR", repair):
            out = "".join(ai_views._stream_agent("sys", [{"role": "user", "content": "q"}], conv=self.conv,
                                                 user_msg="q"))
        events = [json.loads(l[6:]) for l in out.split("\n") if l.startswith("data: ")]
        saved = AIMessage.objects.filter(conversation=self.conv, role="assistant").latest("id")
        return events, saved, client

    def first(self, answer):
        return [_Msg("tool_use", [_tool(1, "get_law_schedule", SCHED)]), _Msg("end_turn", [_text(answer)])]

    def test_gap_repaired_and_better_answer_kept(self):
        ev, saved, client = self._run(self.first(BAD), [
            _Msg("tool_use", [_tool(2, "get_law_schedule", SCHED)]),
            _Msg("end_turn", [_text(GOOD + " The retail rate could not be confirmed from the law text.")])])
        badge = next(e for e in ev if e["t"] == "cards")["verify"]
        self.assertEqual(badge["status"], "verified")
        fix = [e["text"] for e in ev if e["t"] == "fix"]
        self.assertTrue(fix and "17%" not in fix[-1])
        self.assertNotIn("17%", saved.content)
        self.assertEqual(json.loads(saved.sources)["verify"]["status"], "verified")
        self.assertIn("Checking the answer against the law text…", [e.get("text") for e in ev if e["t"] == "status"])
        prompt = client.messages.create.call_args_list[0].kwargs["messages"][-1]["content"][-1]["text"]
        self.assertIn("17%", prompt)                                   # the model is told exactly what lacked evidence

    def test_worse_rewrite_is_not_kept(self):
        ev, saved, _c = self._run(self.first(BAD), [
            _Msg("end_turn", [_text("Under section 999Z everyone pays 17% and 21%, see SRO 1(I)/2099.")])])
        self.assertEqual(saved.content, BAD)
        self.assertEqual(next(e for e in ev if e["t"] == "cards")["verify"]["status"], "partial")

    def test_verified_answer_makes_no_extra_call(self):
        _ev, saved, client = self._run(self.first(GOOD), [])
        self.assertEqual(client.messages.create.call_count, 0)
        self.assertEqual(json.loads(saved.sources)["verify"]["status"], "verified")

    def test_switch_off(self):
        _ev, saved, client = self._run(self.first(BAD), [], repair=False)
        self.assertEqual(client.messages.create.call_count, 0)
        self.assertEqual(saved.content, BAD)

    def test_repair_failure_keeps_the_answer(self):
        streams = iter(self.first(BAD))
        client = mock.Mock()
        client.messages.stream.side_effect = lambda **k: _Stream(next(streams))
        client.messages.create.side_effect = RuntimeError("API down")
        with mock.patch.object(ai_views, "_client", return_value=client):
            out = "".join(ai_views._stream_agent("sys", [{"role": "user", "content": "q"}], conv=self.conv,
                                                 user_msg="q"))
        self.assertIn('"t": "done"', out)
        saved = AIMessage.objects.filter(conversation=self.conv, role="assistant").latest("id")
        self.assertEqual(saved.content, BAD)


class GapSelectionTests(TestCase):
    def test_calculation_failure_is_not_repaired(self):
        v = {"status": "not_verified", "dimensions": {"calculation": {"status": "fail"}},
             "evidence": {"claims": [{"result": "unsupported", "atom": "5%"}]}}
        self.assertEqual(ai_views.evidence_gaps(v), [])

    def test_only_gap_results_selected(self):
        v = {"status": "partial", "dimensions": {}, "checks": {"completion": ("ok", "")},
             "evidence": {"claims": [{"result": "supported"}, {"result": "unsupported"},
                                     {"result": "supported_secondary"}]}}
        self.assertEqual([c["result"] for c in ai_views.evidence_gaps(v)], ["unsupported", "supported_secondary"])

    def test_better(self):
        self.assertTrue(ai_views.better({"status": "verified"}, {"status": "partial"}))
        self.assertFalse(ai_views.better({"status": "not_verified"}, {"status": "partial"}))
