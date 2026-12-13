"""
TaxBuddyApp/ai_facts.py — the case facts of one chat (structured conversation state).

Root cause it fixes: the chat history is text. When the user changed one figure
("increase exports to 2 million") and later another ("I am not PSEB"), the model
re-read the old answers and took the first export figure again (1 million).

Stored in AIConversation.facts (JSON):

  {"v": 2, "turn": 7, "active": "base",
   "scenarios": {
     "base":      {"export_proceeds": {"value": 2000000, "source": "user", "status": "confirmed",
                                       "turn": 5, "updated": "2026-12-01T15:02:11"}, ...},
     "what_if_1": {... a copy of base with the hypothetical change, status "hypothetical" ...}}}

  * A change touches only that key; everything else stays.
  * "base" holds the user's confirmed facts. A hypothetical ("what if I were not PSEB?")
    is a branch copied from the active scenario; base is not changed.
  * "go back to the original" → switch_to "base". A confirmed change made while a
    branch is active is written to base and to the branch.
  * The facts of the active scenario are given to the model every turn and used by
    calculate_tax_profile, so a calculation always starts from the latest values.
  * Facts never leave their chat: they are read from and written to that chat's row only.
"""
import contextvars
import json
import logging
from datetime import datetime

from . import tax_engine, tax_profile

logger = logging.getLogger(__name__)

EXTRA_KEYS = ["resident", "salary_frequency", "property_type", "property_acquisition_date",
              "property_disposal_date", "property_value", "other_income"]
# saved facts that are income but have no rule in calculate_tax_profile: passed on so the result warns
UNHANDLED_INCOME = ()          # Batch 31: other_income is now a head of the tax profile
KEYS = tax_profile.FACT_KEYS + EXTRA_KEYS
STATUSES = ("confirmed", "assumed", "hypothetical")
_CTX = contextvars.ContextVar("tbai_case", default=None)


def _empty():
    return {"v": 2, "turn": 0, "active": "base", "scenarios": {"base": {}}}


def _load(conv):
    try:
        data = json.loads(getattr(conv, "facts", "") or "{}") or {}
    except (TypeError, ValueError):
        data = {}
    if data.get("v") != 2:                      # first version stored plain {key: value}
        old = {k: v for k, v in data.items() if k in KEYS}
        data = _empty()
        data["scenarios"]["base"] = {k: {"value": v, "source": "user", "status": "confirmed", "turn": 0,
                                         "updated": ""} for k, v in old.items()}
    data.setdefault("scenarios", {}).setdefault("base", {})
    if data.get("active") not in data["scenarios"]:
        data["active"] = "base"
    return data


def begin(conv=None):
    """Start a turn: this chat's state (or an empty in-memory state without a chat)."""
    data = _load(conv) if conv is not None else _empty()
    data["turn"] = int(data.get("turn", 0)) + 1
    _CTX.set({"conv": conv, "data": data, "said": ({}, False), "example": False})
    return current()


def note_turn(question):
    """Batch 27: facts the user's latest message changes ("no longer PSEB", "non-filer hoon"). The next
    calculate_tax_profile applies them even if the model leaves them out, so an old total is never reused."""
    from . import ai_context
    st = _state()
    st["said"] = ai_context.fact_changes(question)
    st["example"] = ai_context.is_example(question)      # Batch 35
    return st["said"]


def _state():
    st = _CTX.get()
    if st is None:
        st = {"conv": None, "data": _empty()}
        _CTX.set(st)
    return st


def current(scenario=None):
    """Plain {key: value} of the active (or named) scenario."""
    data = _state()["data"]
    sc = data["scenarios"].get(scenario or data["active"], {})
    return {k: f["value"] for k, f in sc.items()}


def _save():
    st = _state()
    conv = st.get("conv")
    if conv is not None and hasattr(conv, "facts"):
        try:
            conv.facts = json.dumps(st["data"], ensure_ascii=False, default=str)
            type(conv).objects.filter(pk=conv.pk).update(facts=conv.facts)
        except Exception:                     # e.g. migration not applied yet: keep it in memory
            logger.warning("case facts not saved", exc_info=True)


def _clean(updates):
    out = {}
    for k, v in (updates or {}).items():
        if k in KEYS and v is not None and v != "":
            out[k] = v
    return out


def _apply(sc, changes, status, source="user"):
    data = _state()["data"]
    now = datetime.now().isoformat(timespec="seconds")
    for k, v in changes.items():
        sc[k] = {"value": v, "source": source, "status": status, "turn": data["turn"], "updated": now}


def _branch(name=None):
    """Copy the active scenario into a new (or existing) hypothetical branch and make it active."""
    data = _state()["data"]
    if not name:
        n = 1 + sum(1 for k in data["scenarios"] if k.startswith("what_if_"))
        name = f"what_if_{n}"
    if name not in data["scenarios"]:
        data["scenarios"][name] = json.loads(json.dumps(data["scenarios"][data["active"]]))
    data["active"] = name
    return name


def change(set=None, clear=None, hypothetical=False, scenario=None, switch_to=None, status=None):
    data = _state()["data"]
    if switch_to:
        if switch_to in ("original", "base", "actual"):
            switch_to = "base"
        if switch_to not in data["scenarios"]:
            return {"error": f"No scenario {switch_to}. Scenarios: {', '.join(data['scenarios'])}"}
        data["active"] = switch_to
    changes = _clean(set)
    replaced = []
    if hypothetical or (scenario and scenario != "base"):
        _branch(scenario if scenario and scenario != "base" else None)
        _apply(data["scenarios"][data["active"]], changes, "hypothetical")
    else:
        st = status if status in STATUSES else "confirmed"
        base = data["scenarios"]["base"]
        replaced = [{"fact": k, "was": base[k]["value"], "now": v} for k, v in changes.items()
                    if k in base and base[k].get("status") == "confirmed" and base[k].get("value") != v]
        _apply(data["scenarios"]["base"], changes, st)
        if data["active"] != "base":            # keep the branch in line with a real change
            _apply(data["scenarios"][data["active"]], changes, st)
    removed = []
    for k in clear or []:
        for sc in ([data["scenarios"]["base"]] if data["active"] == "base"
                   else [data["scenarios"]["base"], data["scenarios"][data["active"]]]):
            if sc.pop(k, None) is not None and k not in removed:
                removed.append(k)
    _save()
    return {"changed": changes, "cleared": removed, "replaced": replaced}


def update_case_facts(set=None, clear=None, hypothetical=False, scenario=None, switch_to=None, status=None, **flat):
    """Tool: change some facts, keep the rest. Returns the facts of the active scenario."""
    if _state().get("example") and not scenario and not switch_to and not clear:
        return {"saved": False, "facts": _described(_state()["data"]["active"]),
                "note": "Not saved: this message is a standalone example about someone else (Batch 35). "
                        "Pass its figures straight to calculate_tax_profile."}
    out = change({**(set or {}), **flat}, clear, hypothetical, scenario, switch_to, status)
    if out.get("error"):
        return out
    data = _state()["data"]
    return {"active_scenario": data["active"], "scenarios": list(data["scenarios"]),
            "facts": _described(data["active"]), **out,
            "note": "Use these facts for every calculation in this chat."}


def _described(name):
    sc = _state()["data"]["scenarios"].get(name, {})
    return {k: {"value": f["value"], "status": f["status"]} for k, f in sorted(sc.items())}


def calculate_tax_profile(hypothetical=False, scenario=None, switch_to=None, **args):
    """Tool: saved facts + the values given now (the new values win) → whole-year tax.
    hypothetical=True works on a what-if branch and leaves the confirmed facts alone."""
    if _state().get("example") and not scenario and not switch_to:
        return _standalone(args)
    said, said_whatif = _state().get("said") or ({}, False)
    auto = {k: v for k, v in said.items() if k not in args}
    if auto:                                      # Batch 27: the user's own words win over a missing argument
        args = {**args, **auto}
    if said and said_whatif and not hypothetical and not scenario and not switch_to \
            and _state()["data"]["active"] == "base":
        hypothetical = True
    out = change(args, None, hypothetical, scenario, switch_to)
    if out.get("error"):
        return out
    data = _state()["data"]
    facts = current()
    params = {k: v for k, v in facts.items() if k in tax_profile.FACT_KEYS}
    # never drop an input silently: unknown arguments and saved income the calculator has no rule for
    # go to the calculator, which lists them as NOT INCLUDED and makes the result conditional
    unhandled = {k: v for k, v in args.items() if k not in KEYS and v not in (None, "")}
    unhandled.update({k: facts[k] for k in UNHANDLED_INCOME if facts.get(k) not in (None, "", 0)})
    try:
        res = tax_profile.compute_tax_profile(**params, **unhandled)
    except tax_engine.EngineError as e:
        return {"error": str(e), "facts": _described(data["active"])}
    sc = data["scenarios"][data["active"]]
    res["facts_used"] = params
    res["scenario"] = {"name": data["active"],
                       "hypothetical": data["active"] != "base",
                       "hypothetical_facts": sorted(k for k, f in sc.items() if f["status"] == "hypothetical")}
    if data["active"] != "base":
        res["notes"] = (res.get("notes") or []) + [
            "HYPOTHETICAL scenario: say so; the user's confirmed facts are unchanged (switch_to 'base' to return)."]
    if auto:
        res["applied_from_message"] = auto
        res["notes"] = (res.get("notes") or []) + [
            "Applied from the user's latest message: " + ", ".join(f"{k} = {v}" for k, v in auto.items())]
    if out.get("replaced"):
        res["facts_replaced"] = out["replaced"]
        res["notes"] = (res.get("notes") or []) + [
            "A confirmed fact changed (" + "; ".join(f"{r['fact']}: {r['was']} -> {r['now']}" for r in out["replaced"])
            + "). Tell the user the earlier value was replaced and ask if it was a correction."]
    return res


def _standalone(args):
    """Batch 35: a worked example about someone else is calculated from that message's figures alone —
    the chat's saved facts are neither used nor changed (a bank profit from an earlier example must not
    reach this one)."""
    params = {k: v for k, v in _clean(args).items() if k in tax_profile.FACT_KEYS}
    unhandled = {k: v for k, v in args.items() if k not in KEYS and v not in (None, "")}
    try:
        res = tax_profile.compute_tax_profile(**params, **unhandled)
    except tax_engine.EngineError as e:
        return {"error": str(e)}
    res["facts_used"] = params
    res["scenario"] = {"name": "example", "hypothetical": True, "hypothetical_facts": sorted(params)}
    res["notes"] = (res.get("notes") or []) + [
        "STANDALONE EXAMPLE: only the figures in this question were used; the chat's saved facts were not "
        "used or changed. Do not mix figures from earlier examples into this answer."]
    return res


def summary():
    """Block for the system prompt: active scenario facts with their status, and other scenarios."""
    data = _state()["data"]
    if not any(data["scenarios"].values()):
        return ""
    lines = [f"Active scenario: {data['active']}"
             + (" (HYPOTHETICAL — the confirmed facts are in 'base')" if data["active"] != "base" else "")]
    for k, f in sorted(data["scenarios"][data["active"]].items()):
        lines.append(f"- {k}: {f['value']} [{f['status']}, turn {f['turn']}]")
    others = [n for n in data["scenarios"] if n != data["active"]]
    if others:
        lines.append("Other scenarios: " + ", ".join(others))
    return ("CASE FACTS SAVED FOR THIS CHAT (latest values — they override any figure in earlier answers; "
            "change them with update_case_facts or calculate_tax_profile):\n" + "\n".join(lines))


SCHEMA = {
    "name": "update_case_facts",
    "description": "Save or change facts of this chat's tax case (incomes, PSEB, ATL, tax year, tax deducted, "
                   "property dates ...). Only the keys given change; every other saved fact stays. Call it "
                   "whenever the user gives or corrects a fact. A 'what if ...' question is hypothetical=true: it "
                   "works on a copy and keeps the confirmed facts. 'Go back to the original' = switch_to 'base'.",
    "input_schema": {"type": "object", "properties": {
        "set": {"type": "object", "description": "facts to save, e.g. {\"export_proceeds\": 2000000}. Keys: "
                + ", ".join(KEYS)},
        "clear": {"type": "array", "items": {"type": "string"}},
        "hypothetical": {"type": "boolean", "description": "true for a what-if question"},
        "scenario": {"type": "string", "description": "name of a what-if branch to create / continue"},
        "switch_to": {"type": "string", "description": "'base' (the user's real facts) or a what-if name"},
        "status": {"type": "string", "enum": ["confirmed", "assumed"]}},
        "required": []},
}
