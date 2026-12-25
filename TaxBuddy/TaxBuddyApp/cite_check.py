"""
TaxBuddyApp/cite_check.py — Phase 3 citation validator for TaxBuddy Umair AI.

The model may only cite a section or rule that it actually received in this
answer: text read with get_law_section / search_law / get_law_schedule, a
section listed in a calculator result's "law", a verified answer's section,
or a section already cited (and checked) earlier in the same chat.

After the answer is written, check() finds every "Section 147A", "s.37(1A)",
"Sections 114 and 115", "Rule 81B" in it and compares them with that list.
Unchecked references are removed from the "Reference:" line and listed in a
short note at the end, so the reader knows to confirm them.
"""
import re

from . import law_search

_UNIT = r"(?:Sections?|Secs?\.|Sec|S\.|s\.|ss\.|u/s|Rules?|R\.|r\.)"
_NUM = r"\d{1,3}(?!\d)[A-Z]{0,4}(?:\(\w{1,4}\))*"
_REF = re.compile(
    rf"(?<![\w/]){_UNIT}\s*({_NUM}(?:\s*(?:,|and|&|or|/|to|aur)\s*{_NUM})*)", re.I)
_ONE = re.compile(r"(?<!\d)(\d{1,3}(?!\d)[A-Z]{0,4})", re.I)
_SALES = re.compile(r"sales\s*tax|\bSTA\b|1990|federal excise", re.I)
_RULES_ST = re.compile(r"sales\s*tax\s*rules|ST\s*Rules", re.I)


# A book named anywhere on a line (Batch 18): used for references in a list such as
# "Section 8B(1), 8B(2), 10(1) and its first proviso, Sales Tax Act 1990".
# Batch 55: "(STA registered)" and "federal excise duty" describe a person or a levy, not the book (Q30)
_NAMED = re.compile(r"Sales\s*Tax\s*Rules|ST\s*Rules|Sales\s*Tax\s*Act|\bSTA\b(?!\s*-?regist)|Federal\s*Excise(?!\s*dut)|"
                    r"Income\s*Tax\s*Rules|IT\s*Rules|Income\s*Tax\s*Ordinance|\bITO\b", re.I)
# words that may stand between a reference list and the book's name
_GLUE = re.compile(r"\b(?:and|or|its|first|second|third|fourth|proviso|provisos|read|with|of|the|sub-?sections?|"
                   r"clauses?|sections?|rules?|ss?|r|u|explanation|aur)\b", re.I)


def _named_book(name, rule):
    n = name.lower()
    if rule:
        return "st_rules" if ("sales" in n or n.startswith("st")) else "it_rules"
    return "sta" if ("sales" in n or n == "sta" or "excise" in n) else "ito"


def _line_book(unit, line, start, end):
    """Book for a reference with no book words right next to it, from the rest of the line:
    the next book name on the line when only other references / joining words stand between,
    else the last book named earlier on the line. None = the line names no book."""
    rule = unit.lower().startswith("r")
    nxt = _NAMED.search(line, end)
    if nxt:
        gap = line[end:nxt.start()]
        rest = _GLUE.sub(" ", _REF.sub(" ", gap))
        rest = re.sub(r"\(\w{1,4}\)|(?<![A-Za-z])\d{1,3}[A-Z]{0,4}\b|[\d(),&/\-–—:\s.]", "", rest)
        if not rest and ";" not in gap:
            return _named_book(nxt.group(0), rule)
    prev = None
    for m in _NAMED.finditer(line, 0, start):
        prev = m
    return _named_book(prev.group(0), rule) if prev else None


def _book_for(unit, before, after):
    """Which book a reference points to, from the words right around it."""
    rule = unit.lower().startswith("r")
    near_after = re.match(r"^[\s,]*(?:\(\w+\)\s*)*(?:of\s+the\s+|of\s+|,\s*|\(|-\s*)?"
                          r"(Sales\s*Tax\s*Rules|ST\s*Rules|Sales\s*Tax|STA\b|Federal\s*Excise|Income\s*Tax\s*Rules|IT\s*Rules)",
                          after, re.I)
    near_before = re.search(r"(Sales\s*Tax\s*Rules|Sales\s*Tax\s*Act(?:,?\s*1990)?|STA|Income\s*Tax\s*Rules)\W{0,3}$",
                            before, re.I)
    which = (near_after or near_before)
    which = which.group(1).lower() if which else ""
    if rule:
        return "st_rules" if ("sales" in which or which.startswith("st")) else "it_rules"
    return "sta" if ("sales" in which or which == "sta" or "excise" in which) else "ito"


def extract(text):
    """[(book, number, unit, line_no)] for every section / rule reference in text."""
    out = []
    for no, line in enumerate(str(text or "").splitlines()):
        for m in _REF.finditer(line):
            unit = m.group(0)[: m.start(1) - m.start(0)].strip()
            ctx = line[max(0, m.start() - 40): m.end() + 60]
            book = _resolve(unit, line, m)
            if unit.lower().startswith("r") and re.search(r"schedule", ctx, re.I) and not re.search(r"rules,?\s*20\d\d", ctx, re.I):
                continue                      # "Tenth Schedule, rule 1" is not an Income Tax Rule
            for num in _ONE.findall(re.sub(r"\(\w{1,4}\)", "", m.group(1))):
                num = num.upper()
                if num.isdigit() and int(num) > 400:
                    continue
                out.append((book, num, unit, no))
    return out


def _resolve(unit, line, m):
    before, after = line[max(0, m.start() - 30): m.start()], line[m.end(): m.end() + 45]
    near = _book_for(unit, before, after)
    if near != "ito" or _NAMED.search(before[-12:] + " " + after[:20] or ""):
        return near                       # named right next to the reference
    return _line_book(unit, line, m.start(), m.end()) or near


_SUB_LABEL = r"(\w{1,4})"
# Batch 36: a sub-unit label is a number ("1", "1A", "10AB"), lower-case letters ("a", "ab", "ii") or "Ia" —
# never an upper-case acronym like ATL, NTN, FBR, AOP
_SUB_OK = re.compile(r"\d{1,3}[A-Z]{0,4}|[a-z]{1,4}|I[a-z]{1,2}")


def extract_subs(text):
    """[(book, section, first sub-unit)] for 's.153(1)(b)', 'section 37(1A)', 'Rule 81B(6)',
    with the same book resolution as extract()."""
    out = []
    for line in str(text or "").splitlines():
        for m in re.finditer(r"(?<![\w/])((?:Sections?|Secs?\.|Sec|S\.|s\.|u/s|Rules?|R\.|r\.)\s*)(\d{1,3}[A-Z]{0,4})"
                             r"\s?\(" + _SUB_LABEL + r"\)", line, re.I):
            if not _SUB_OK.fullmatch(m.group(3)):
                continue                  # Batch 36: "s.182A (ATL)" — an acronym, not a sub-unit
            if (m.group(0)[m.end(2) - m.start(0)] in " \t" and re.fullmatch(r"[a-z]{3,4}", m.group(3))
                    and not re.fullmatch(r"[ivxl]+", m.group(3))):
                continue                  # Batch 54: "s.155 (rent)" — a label in brackets, not a sub-unit (Q42)
            if m.group(1).strip().lower().startswith("r") and re.search(r"schedule[\s,]*(?:part\s+\w+[\s,]*)?$",
                                                                         line[max(0, m.start() - 30): m.start()], re.I):
                continue                  # Batch 38: "Tenth Schedule rule 10(a)" is not s.10 / Rule 10
            out.append((_resolve(m.group(1).strip(), line, m), m.group(2).upper(), m.group(3)))
        # further items of a list: "Section 8B(1), 8B(2), 10(1)"
        for m in _REF.finditer(line):
            unit = m.group(0)[: m.start(1) - m.start(0)].strip()
            book = _resolve(unit, line, m)
            for j, sm in enumerate(re.finditer(r"(?<![\w(])(\d{1,3}[A-Z]{0,4})\((\w{1,4})\)", m.group(1))):
                if j and _SUB_OK.fullmatch(sm.group(2)):
                    out.append((book, sm.group(1).upper(), sm.group(2)))
    return out


def _flat(text):
    """Law text breaks lines mid-sentence ('section\n171'): join before reading references."""
    return re.sub(r"\s*\n\s*", " ", str(text or ""))


# Sections stated in the system prompt's "settled points" (checked against the
# amended text), so mentioning them is not an unconfirmed citation.
SETTLED = {("ito", n) for n in ("15", "15A", "114", "137", "138", "155", "182", "183",
                                 # settled points written into the system prompt every turn:
                                 "4AB", "4C", "7B", "149", "151", "168", "169", "182A", "62", "62A")} | {("it_rules", "5")}


class Tracker:
    """Collects what the model was allowed to cite during one answer."""

    def __init__(self, earlier_answers=(), question=""):
        # allowed = may be mentioned; read = its text was actually retrieved (or it is a
        # settled point / calculator basis / an earlier checked answer) — only `read`
        # sections may stand in the Reference line.
        self.allowed = set(SETTLED)   # (book, number)
        self.read = set(SETTLED)
        self.fetched = set()          # Batch 38: law text actually retrieved by a tool in this answer
        for t in earlier_answers or ():
            for book, num, _u, _l in extract(t):
                self.allowed.add((book, num))
                self.read.add((book, num))
        # a section the user named in the question may be repeated back, if it exists
        for book, num, _u, _l in extract(question or ""):
            if num in set(law_search.sections_in(book) or ()):
                self.allowed.add((book, num))

    def _add(self, book, num, read=False):
        num = law_search._norm(num)
        if num:
            self.allowed.add((book or "ito", num))
            if read:
                self.read.add((book or "ito", num))

    def add_tool(self, name, args, result):
        args = args or {}
        if not isinstance(result, dict) or result.get("error"):
            return
        if name == "get_law_section":
            self._add(args.get("book"), result.get("section") or args.get("number"), read=True)
            self.fetched.add((args.get("book") or "ito", law_search._norm(result.get("section") or args.get("number"))))
            for book, num, _u, _l in extract(_flat(result.get("text", ""))):     # sections it refers to
                self._add(args.get("book") if book == "ito" else book, num)
        elif name == "search_law":
            for r in result.get("results") or []:
                if r.get("section"):
                    self._add(r.get("book_key"), r["section"], read=True)
                    self.fetched.add((r.get("book_key") or "ito", law_search._norm(r["section"])))
                for book, num, _u, _l in extract(_flat(r.get("text", ""))):     # sections the passage itself names
                    self._add(r.get("book_key") if book == "ito" else book, num)
        elif name == "get_law_schedule":
            for book, num, _u, _l in extract(_flat(result.get("text", ""))):
                self._add(args.get("book") if book == "ito" else book, num)
        elif name == "find_verified_answer":
            for r in result.get("results") or []:
                if r.get("match_score", 0) >= 0.35:
                    for book, num, _u, _l in extract(" ".join(str(r.get(k, "")) for k in ("section", "answer"))):
                        self._add(book, num, read=True)
        else:
            # calculators (rules checked against the law when they were written): every
            # section named in the result; rate-card rows ("section": "236C").
            # notice_guide / update_case_facts are guidance, not statute text: mention only.
            import json
            read = name not in ("notice_guide", "update_case_facts")
            for book, num, _u, _l in extract(json.dumps(result, default=str, ensure_ascii=False).replace("\\n", "\n")):
                self._add(book, num, read)
            for row in result.get("results") or result.get("rows") or []:
                if isinstance(row, dict) and row.get("section"):
                    for book, num, _u, _l in extract("s." + str(row["section"])):
                        self._add(book, num, read)
            if result.get("section"):
                for book, num, _u, _l in extract("s." + str(result["section"])):
                    self._add(book, num, read)

    def is_read(self, book, num):
        return (book, num) in self.read or any(n == num for _b, n in self.read)

    def is_allowed(self, book, num):
        if (book, num) in self.allowed:
            return True
        # same number read from another book of the same kind (model named the book loosely)
        return any(n == num for _b, n in self.allowed)


# Batch 38: the checker reads the law itself. A provision the answer cites whose text the model did not
# retrieve is read here from the bundled law text, so each statement is judged against the statute it names
# (proposition by proposition) instead of being marked "not read". Only the four books; never the
# definitions sections (too long to judge a passage by) and never a provision that does not exist.
CHECKER_LIMIT = 12
CHECKER_MAX_CHARS = 60_000
CHECKER_LABEL = "read by the TaxBuddy checker"


def checker_reads(answer, tracker, limit=CHECKER_LIMIT):
    """[(tool, args, result)] for provisions cited in the answer but not read; adds them to the tracker."""
    out, seen = [], set()
    # Batch 39: read the book the answer is about. In a sales tax answer a bare "s.3(5)" is the STA's (the
    # badge reads it the same way); Rules are read only when the answer names them — "rule 10" of the Tenth
    # Schedule is not Income Tax Rule 10.
    sta = bool(re.search(r"sales\s*tax\s*act|\bSTA\b", answer or "", re.I))
    named_rules = {"it_rules": bool(re.search(r"income\s*tax\s*rules|\bIT\s*Rules|rules,?\s*2002", answer or "", re.I)),
                   "st_rules": bool(re.search(r"sales\s*tax\s*rules|\bST\s*Rules|rules,?\s*2006", answer or "", re.I))}
    for book, num, _u, _l in extract(answer):
        if len(out) >= limit:
            break
        if book in named_rules and not named_rules[book]:
            continue
        if book == "ito" and sta and _exists("sta", num):
            book = "sta"
        if (book, num) in seen or (book, num) in tracker.fetched or num == "2" or book not in law_search.BOOKS:
            continue
        seen.add((book, num))
        if not _exists(book, num):
            continue
        n, text = law_search._full_text(book, num)
        if not text or len(text) > CHECKER_MAX_CHARS:
            continue
        unit = law_search.BOOKS[book][3]
        res = {"book": law_search.BOOKS[book][1], "edition": law_search.BOOKS[book][2], "section": n,
               "title": f"{unit} {n} ({CHECKER_LABEL})", "text": text, "checker": True}
        args = {"book": book, "number": n}
        tracker.add_tool("get_law_section", args, res)
        out.append(("get_law_section", args, res))
    return out


# Batch 62: "I cannot find a section 236ZZ", "section 99A mojood nahi hai" — the answer denies a provision the
# user invented; that is not a fabricated citation (live H8 / H9)
_NOT_EXIST = re.compile(r"cannot find|can'?t find|could not find|couldn'?t find|does not exist|doesn'?t exist|"
                        r"no such (?:section|rule|provision)|not exist|is no section|there is no|"
                        r"mojood nahi|maujood nahi|nahi mil(?:a|ta)|exist nahi", re.I)


def denied(answer, num):
    """True when a sentence of the answer that names this number says the provision does not exist."""
    for sent in re.split(r"(?<=[.!?])\s+|\n+", answer or ""):
        if re.search(r"(?<![\w.])" + re.escape(num) + r"(?![\w])", sent) and _NOT_EXIST.search(sent):
            return True
    return False


def _exists(book, num):
    try:
        return num in set(law_search.sections_in(book))
    except Exception:
        return True


def check(answer, tracker):
    """Return (clean_answer, bad) where bad = [(book, number, exists)]."""
    refs = extract(answer)
    ref_refs = set()
    for ln in answer.splitlines():
        if re.match(r"^\s*\**\s*Reference", ln, re.I):
            ref_refs |= {(b, n) for b, n, _u, _l in extract(ln)}
    bad, seen = [], set()
    for book, num, _unit, _line in refs:
        if (book, num) in seen:
            continue
        in_ref = (book, num) in ref_refs
        if tracker.is_read(book, num) or (not in_ref and tracker.is_allowed(book, num)):
            continue
        if law_search.omitted_note(book, num) and law_search.says_omitted(answer, num):
            continue                     # Batch 23a: correctly cited as omitted (e.g. "s.7E was omitted by FA2026")
        if not _exists(book, num) and denied(answer, num):
            continue                     # Batch 62: the answer says this provision does not exist
        seen.add((book, num))
        bad.append((book, num, _exists(book, num)))
    if not bad:
        return answer, []
    # Flagged to the user: a section that does not exist, or one in the Reference line
    # whose text was not retrieved in this answer (a Reference means "checked").
    # A real section merely mentioned in the text (s.236C, s.75A) stays as it is; it is
    # still returned in `bad` for the report.
    ref_nums = {n for _b, n in ref_refs}
    loud = [b for b in bad if not b[2] or b[1] in ref_nums]
    if not loud:
        return answer, bad
    bad_nums = {n for _b, n, _e in loud}

    lines = answer.splitlines()
    for i, ln in enumerate(lines):
        if not re.match(r"^\s*\**\s*Reference", ln, re.I):
            continue
        mh = re.match(r"^(\s*\**\s*Reference[^:]*:\**\s*)(.*)$", ln, re.I)
        if not mh:
            continue
        head, body = mh.group(1), mh.group(2)
        parts = re.split(r";\s*", body)
        keep = []
        for p in parts:
            nums = {n for _b, n, _u, _l in extract(p)}
            if nums and nums <= bad_nums:
                continue
            keep.append(p.strip())
        lines[i] = (head + "; ".join(k for k in keep if k)) if any(keep) else ""
    text = "\n".join(lines).rstrip()

    names = ", ".join(("Rule " if b.endswith("rules") else "Section ") + n for b, n, _e in loud)
    text += (f"\n\n_⚠️ Reference check: {names} could not be confirmed against the law text "
             f"for this answer — please verify before relying on it._")
    return text, bad
