"""
TaxBuddyApp/ai_router.py — Phase 6 model routing for TaxBuddy Umair AI.

Every question goes to AI_MODEL (Haiku) unless routing is switched on in .env:

    AI_ROUTE_MODEL=claude-sonnet-5-5        # blank = routing off (default)
    AI_ROUTE_DAILY_LIMIT=50                 # most questions per day on the larger model
    AI_ROUTE_PRICE_INPUT_PER_MTOK=2         # USD per million tokens for AI_ROUTE_MODEL
    AI_ROUTE_PRICE_OUTPUT_PER_MTOK=10

A question is sent to the larger model when it is a hard legal case: an attached
document (notice / order / return), a long fact pattern, several sections at
once, or litigation words (appeal, show cause, amended assessment ...). Simple
calculations and rate questions stay on Haiku, where the tax engine does the maths.
"""
import re
import time

from django.conf import settings

from . import ai_guard


def _s(name, default):
    return getattr(settings, name, default)


ROUTE_MODEL = str(_s("AI_ROUTE_MODEL", "") or "").strip()
DAILY_LIMIT = int(_s("AI_ROUTE_DAILY_LIMIT", 50) or 0)
PRICE_IN = float(_s("AI_ROUTE_PRICE_INPUT_PER_MTOK", 0) or 0)
PRICE_OUT = float(_s("AI_ROUTE_PRICE_OUTPUT_PER_MTOK", 0) or 0)

_HARD = re.compile(
    r"\b(appeal|appellate|tribunal|atir|commissioner\s*\(?appeals|high court|supreme court|show[- ]?cause|"
    r"amend(?:ed|ment)? (?:of )?assessment|best judgment|reassess|audit|default surcharge|recovery|attachment of|"
    r"rectification|condonation|time[- ]?barr?ed|limitation|stay|revision|interpretation|conflict|"
    r"notice under|order under|section\s*122|section\s*177|section\s*161|section\s*11[14]|s\.?\s*122|s\.?\s*177|"
    r"jawab(?:-|\s)?dawa|appeal file|tribunal|notice aya|notice aaya|notice mila)\b", re.I)
_SECTIONS = re.compile(r"\b(?:section|sec\.?|s\.)\s*\d{1,3}[A-Z]{0,3}", re.I)


def is_hard(question, has_files=False):
    """(True/False, reason)."""
    q = str(question or "")
    if has_files:
        return True, "document attached"
    if len(_SECTIONS.findall(q)) >= 2:
        return True, "several sections"
    if _HARD.search(q):
        return True, "litigation / assessment question"
    if len(q) > 600:
        return True, "long fact pattern"
    return False, ""


def pick(question, has_files=False, default_model=""):
    """Return (model, price_in, price_out, reason). price_* None = use AI_MODEL prices."""
    if not ROUTE_MODEL or DAILY_LIMIT <= 0:
        return default_model, None, None, ""
    hard, why = is_hard(question, has_files)
    if not hard:
        return default_model, None, None, ""
    day = time.strftime("%Y%m%d")
    if ai_guard._bump(f"ai:route:{day}", 60 * 60 * 26) > DAILY_LIMIT:
        return default_model, None, None, "route limit reached"
    return ROUTE_MODEL, PRICE_IN, PRICE_OUT, why
