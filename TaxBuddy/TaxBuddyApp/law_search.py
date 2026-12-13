"""
Law search for TaxBuddy Umair AI — Phase 3 (section-level retrieval).

Reads the statute books kept as plain text in TaxBuddyApp/law_texts/ (FBR PDFs
converted with pdftotext, one page per form-feed) and offers:

  search_law(query, book=None, k=3)   -> best passages, each tagged with its section
  get_section(book, number)           -> current text of one section / rule
  sections_in(book)                   -> every section number found in a book

How the text is cleaned, page by page:
  * the running header / page number of each page is dropped;
  * the footnote block at the foot of each page (amendment history, often quoting
    the OLD repealed text) is dropped, including old text that carries over to
    the next page;
  * inline footnote markers such as "2[" become "[";
  * the arrangement (table of contents) is dropped, but its section numbers are
    kept as the list of real sections, so table rows numbered "1.", "2." inside a
    section are never mistaken for section headings.

Questions in Roman Urdu or Urdu are expanded with English legal terms before
searching (see _GLOSSARY), so "late return jurmana" also finds s.182.

The index is built in memory on first use (a second or two per worker).
"""
import math
import os
import re
from collections import Counter, defaultdict

LAW_DIR = os.path.join(os.path.dirname(__file__), "law_texts")

# key -> (file name, display name, edition note shown to the agent, unit name)
BOOKS = {
    "ito": ("ito_2001.txt", "Income Tax Ordinance, 2001",
            "amended up to 30 June 2026 (Finance Act 2026)", "Section"),
    "sta": ("sta_1990.txt", "Sales Tax Act, 1990",
            "amended up to Finance Act 2026", "Section"),
    "st_rules": ("st_rules_2006.txt", "Sales Tax Rules, 2006",
                 "updated up to 31 July 2026", "Rule"),
    "it_rules": ("it_rules_2002.txt", "Income Tax Rules, 2002",
                 "amended up to 15 September 2026, plus Rule 38B (SRO 2098(I)/2026)", "Rule"),
}

CHUNK_LINES = 40          # non-empty lines per passage
OVERLAP = 8
MAX_PASSAGE_CHARS = 1800
MAX_SECTION_CHARS = 9000
# Batch 22: a unit up to SOFT_MAX characters is returned whole (the Tenth Schedule is 9,778: rule 10 sat past
# the old 9,000 cut). Longer units come in pages cut at the start of a numbered rule / sub-section, never mid-list,
# with an outline of what the other pages hold.
SOFT_MAX_CHARS = 12000
_UNIT_START = re.compile(r"(?m)^\W{0,6}(?:\d{1,3}[A-Z]{0,3}\.\s|\(\d{1,3}[A-Z]{0,4}\)\s)")
_UNIT_HEAD = re.compile(r"(?m)^\W{0,6}(\d{1,3}[A-Z]{0,3}\.|\(\d{1,3}[A-Z]{0,4}\))\s+(.{0,90})")


def _paginate(text, limit=MAX_SECTION_CHARS):
    """Pages of at most ~limit characters, each cut where a numbered unit starts (else at a line end)."""
    if len(text) <= SOFT_MAX_CHARS:
        return [text]
    pages, pos = [], 0
    while pos < len(text):
        end = pos + limit
        if end >= len(text) or len(text) - pos <= SOFT_MAX_CHARS - limit // 2:
            pages.append(text[pos:])
            break
        cuts = [m.start() for m in _UNIT_START.finditer(text, pos + limit // 2, end)]
        cut = cuts[-1] if cuts else (text.rfind("\n", pos + limit // 2, end) + 1 or end)
        if cut <= pos:
            cut = end
        pages.append(text[pos:cut])
        pos = cut
    return pages


def _outline(pages, skip):
    """'p.2: 10. The provisions of this Schedule shall not apply…' for the numbered units on the other pages."""
    out = []
    for i, pg in enumerate(pages, 1):
        if i == skip:
            continue
        for m in _UNIT_HEAD.finditer(pg):
            out.append(f"page {i}: {m.group(1)} {' '.join(m.group(2).split())}")
    return out[:80]


def _page_out(out, text, page):
    """Fill text / page fields of a result dict from the paged text."""
    pages = _paginate(text)
    p = min(max(int(page or 1), 1), len(pages))
    out["text"] = pages[p - 1]
    out["truncated"] = len(pages) > 1
    if len(pages) > 1:
        out.update(page=p, pages=len(pages), other_pages=_outline(pages, p),
                   note=(f"Page {p} of {len(pages)}. The other pages hold the units listed in other_pages: read the "
                         f"page that holds the rule / sub-section you need (page=<n>) before saying the law is "
                         f"silent or has no exception."))
    return out

OPEN, CLOSE = "“", "”"
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = set("""a an the of to in on for by and or is are be with as at from that this
which any such shall may under it its into than other per cent not no""".split())

# ── footnotes ────────────────────────────────────────────────────────────────
# A footnote starts with its number (alone on a line, or before the text) and its
# text starts with amendment wording and names the amending instrument.
_FN_WORDS = re.compile(
    r"^[\[\.\s]*(?:Substituted|Inserted|Added|Omitted|Deleted|Renumbered|Re-numbered|Amended|Modified|Replaced|"
    r"Restored|Came into force|For the words?|For Statements|In (?:section|rule|sub-section|clause|the)|"
    r"(?:The\s+)?(?:words?|expressions?|figures?|brackets?|full[- ]?stops?|commas?|colons?|semi[- ]?colons?|provisos?|"
    r"clauses?|claude|sub-clauses?|sub-sections?|sections?|explanations?|tables?|entry|entries|paragraphs?|"
    r"rules?|sub-rules?|schedules?|serial|chapters?|parts?|divisions?|items?|S\.\s?Nos?|columns?|"
    r"heading|definition|letter|numerals?|paras?|sub-paras?|paragraphs?|sub-paragraphs?|Sr\.?\s?Nos?\.?|follows)\b|Earlier|Vide|Through|Corrigendum|Notification|"
    r"(?:First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth|New)\b)", re.I)
_FN_SOURCE = re.compile(
    r"Finance|Ordinance|Act,?\s*\d{4}|Act\s+\d{4}|S\.\s?R\.\s?O|\bSRO\b|Notification|Presidential|"
    r"Gazette|w\.e\.f|Order No|Tax Laws|Amendment|dated", re.I)
_FN_NUM = re.compile(r"^(\d{1,3})(?:\s*([A-Z].*))?$")
_TERMINAL = re.compile(r"(?:[”\]\.;:]\s*){1,4}$")


def _block_start(lines):
    """Batch 34: the first line of the page's footnote block. Footnote numbers rise down the block, so a
    "footnote" whose number is larger than one that starts below it is body text that only looks like one
    (STA s.2: a "17" marker line followed by "clause (8) of section 2 of the Income Tax Ordinance, 2001")."""
    cands = [i for i in range(len(lines)) if _footnote_start(lines, i)]
    nums = [int(_FN_NUM.match(lines[i].strip()).group(1)) for i in cands]
    for k, i in enumerate(cands):
        if any(n < nums[k] for n in nums[k + 1:]) and _starts_lower(lines, i):
            continue                  # body text: a later footnote has a smaller number, and no footnote opens
        return i                      # in lower case ("Clause (5) inserted ..." vs "clause (8) of section 2")
    return None


def _starts_lower(lines, i):
    m = _FN_NUM.match(lines[i].strip())
    rest = m.group(2) or next((ln.strip() for ln in lines[i + 1:i + 6] if ln.strip() and ln.strip() != ".."), "")
    return bool(re.match(r"[\[“\"]*[a-z]", rest))


def _footnote_start(page, i):
    """Is page[i] the first line of a footnote?"""
    m = _FN_NUM.match(page[i].strip())
    if not m:
        return False
    rest = m.group(2)
    if rest is None:                              # number alone: text on the next non-empty line
        nxt = [ln.strip() for ln in page[i + 1:i + 6] if ln.strip() and ln.strip() != ".."]
        if not nxt:
            return False
        rest = nxt[0]
        ctx = " ".join(nxt[:3])
    else:
        ctx = " ".join([rest] + [ln.strip() for ln in page[i + 1:i + 4] if ln.strip() != ".."])
    return bool(_FN_WORDS.match(rest)) and bool(_FN_SOURCE.search(ctx))


def _old_text_continues(block):
    """True if the last footnote of a page quotes old text that runs onto the next page."""
    lines = [ln.strip() for ln in block if ln.strip()]
    if not lines:
        return False
    tail = " ".join(lines[-12:])
    last = lines[-1]
    if re.fullmatch(r"\d{1,3}", last):
        return False
    if re.search(r"(?:read\s+as\s+(?:follows|under)|as\s+follows)\s*:?\s*$", last, re.I):
        return True          # "... read as follows:" is the page's last line: old text is on the next page
    quoting = re.search(r"read\s+as\s+(?:follows|under)|as\s+follows\s*:", tail, re.I)
    unbalanced = sum(ln.count(OPEN) - ln.count(CLOSE) for ln in lines) > 0
    if bool(quoting or unbalanced) and not _TERMINAL.search(last):
        return True
    # A long quoted section ("Section 153 substituted ... read as follows:") that has
    # not reached its closing quote may run on: "maybe" allows only the safest cut.
    starts = [i for i in range(len(block)) if _footnote_start(block, i)]
    last_fn = " ".join(ln.strip() for ln in block[starts[-1]:]) if starts else ""
    m = re.search(r"read\s+as\s+(?:follows|under)\s*:?", last_fn, re.I)
    if m and CLOSE not in last_fn[m.end():] and len(last_fn) - m.end() > 200:
        return "maybe"
    return False


_HEADER = re.compile(r"_{4,}|^(?:Income Tax Ordinance|Income Tax Rules|Sales Tax Act|Sales Tax Rules)[^a-z]{0,8}\d{0,4}\s*$"
                     r"|^CHAPTER\s*[-–]", re.I)
_PAGE_NO = re.compile(r"^\(?\d{1,4}\)?$")


_LAST_BLOCK = [[]]       # footnote block of the last _clean_page call (Batch 21 part 2)


def _clean_page(page, carry):
    """Return (body lines, carry_to_next_page). The page's footnote lines are left in _LAST_BLOCK[0]."""
    _LAST_BLOCK[0] = []
    lines = [re.sub(r"(?:^|\s)\.\.(?=\s|$)", " ", ln).rstrip() for ln in page]   # ".." layout marks
    # running header (first 1-2 non-empty lines) and page number (last non-empty line)
    for _ in range(2):
        idx = next((i for i, ln in enumerate(lines) if ln.strip()), None)
        if idx is not None and _HEADER.search(lines[idx].strip()):
            lines[idx] = ""
    idx = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].strip()), None)
    if idx is not None and _PAGE_NO.match(lines[idx].strip()):
        lines[idx] = ""

    start = _block_start(lines)
    body = lines if start is None else lines[:start]
    block = [] if start is None else lines[start:]

    if carry is True and start is None:
        # a page with no footnotes of its own, where the previous page's quoted old
        # text runs on below the live text and closes (”) on this page: drop from
        # the end of the live insertion ("...]") to the closing quote
        qs = [k for k, ln in enumerate(body) if "\u201d" in ln]
        if qs:
            q = qs[-1]
            j = next((k for k in range(q - 1, -1, -1)
                      if body[k].rstrip().endswith("]") and k + 1 < len(body) and not body[k + 1].strip()), None)
            # the live cell may run on below "...]" in lower case ("exceeding Rs. 500 million")
            k = None if j is None else next(
                (i for i in range(j + 1, q + 1) if body[i].strip() and not body[i - 1].strip()
                 and re.match(r"[A-Z\d(\u201c]", body[i].strip())), None)
            if k is not None and q - k > 2:
                _LAST_BLOCK[0] = body[k:q + 1]
                body = body[:k] + body[q + 1:]
        return body, False
    if carry == "maybe" and start is not None:
        # only: text after a gap below a mid-sentence line, with no live markers in it
        j, blanks = len(body) - 1, 0
        while j >= 0 and len(body) - j < 60:
            t = body[j].strip()
            if t and t != "..":
                if blanks >= 1 and not re.search(r"[.;:\]\u201d,\u2014\-]\s*$", t):
                    cut = j + 1
                    rest = [ln for ln in body[cut:] if ln.strip() and ln.strip() != ".."]
                    if (len(rest) >= 2 and re.match(r"\(\d+[A-Z]*\)\s", rest[0].strip())
                            and not any(_LIVE_MARK.search(ln) for ln in rest)):
                        block = body[cut:] + block
                        body = body[:cut]
                    break
                blanks = 0
            else:
                blanks += 1
            j -= 1
    elif carry and start is not None:
        # old text from the previous page's footnote sits just above this page's
        # footnotes, after a blank line; the body line above that gap is usually
        # mid-sentence (the body runs on to the next page), so cut at the nearest
        # gap below a non-terminal line, else at the nearest double gap
        j, blanks, cut, wide = len(body) - 1, 0, None, None
        while j >= 0 and len(body) - j < 60:
            t = body[j].strip()
            if t:
                if blanks >= 1 and not re.search(r"[.;:\]\u201d]\s*$", t):
                    cut = j + 1
                    break
                if blanks >= 2 and wide is None:
                    wide = j + 1
                blanks = 0
            else:
                blanks += 1
            j -= 1
        cut = cut if cut is not None else wide
        # Quoted old text ("“183. Penalty ...") after a wide gap, with no live
        # markers below it, is the previous page's footnote running on.
        def _only_marks(k):          # nothing but markers ("1[ ] 2[ ]") above line k
            return all(_EMPTY.match(_MARKER.sub("", ln)) for ln in body[:k])
        def _above(k):               # the nearest text line above line k
            return next((body[i].strip() for i in range(k - 1, -1, -1) if body[i].strip()), "")
        quoted = False
        for q in range(len(body) - 1, 0, -1):
            if (body[q].lstrip()[:1] == "“" and not body[q - 1].strip()
                    and (q >= 2 and not body[q - 2].strip() or _only_marks(q))
                    and (not any(_MARKER.search(ln) for ln in body[q:])
                         or (q >= 2 and not body[q - 2].strip()
                             and not re.search(r"[.;:\]”]\s*$", _above(q))))):
                cut, quoted = q, True
                break
        # Live statute text carries footnote markers ("3[five hundred]", "5[(iv)");
        # old text quoted inside a footnote does not. Never drop a block with markers.
        # If the block has markers, keep it up to the last marked line, and move only
        # quoted old text ("“183. Penalty ...") that follows it after a wide gap.
        # A live insertion opened just above the cut ("1[(4) Where the tax ... provision of") and closed
        # inside the cut part ("... the Tenth Schedule.]") is live text split by a blank line: keep it up
        # to its closing bracket (s.169(4)).
        if cut is not None and not quoted:
            above = next((k for k in range(cut - 1, -1, -1) if body[k].strip()), None)
            if above is not None and _LIVE_MARK.search(body[above]):
                depth = sum(ln.count("[") - ln.count("]") for ln in body[:cut])
                if depth > 0:
                    for k in range(cut, len(body)):
                        depth += body[k].count("[") - body[k].count("]")
                        if depth <= 0:
                            nxt = next((i for i in range(k + 1, len(body)) if body[i].strip()), None)
                            cut = nxt
                            break
        gap = 0           # blank lines between the kept text and the cut block
        while cut is not None and cut + gap < len(body) and not body[cut + gap].strip():
            gap += 1
        if cut is not None and not quoted and gap < 3 and any(_LIVE_MARK.search(ln) for ln in body[cut:]):
            m = max(k for k in range(cut, len(body)) if _LIVE_MARK.search(body[k]))
            k = next((k for k in range(m + 1, len(body)) if body[k].strip()), None)
            cut = k if (k is not None and k - m > 2 and body[k].lstrip()[:1] in "“\"") else None
        if cut is not None:
            # the old text starts at its opening quote: keep live lines above it
            qs = [k for k in range(max(cut, 1), len(body))
                  if body[k].lstrip()[:1] == "“" and not body[k - 1].strip()]
            if qs:
                cut = qs[0]
            moved = body[cut:]
            body = body[:cut]
            block = moved + block
    if carry and start is not None:
        body, block = _drop_orphan_old_text(body, block)
    _LAST_BLOCK[0] = block
    return body, _old_text_continues(block)


# ── Batch 21: footnote markers belong to their own page ─────────────────────
# A live marker ("3[and 6% of the") points to a footnote printed on the SAME page. Old text quoted in a
# footnote that runs on from the previous page keeps the markers of the page it was copied from, so its
# numbers often have no footnote on this page (First Schedule Part II: the pre-FA2020 s.148 table with
# "3[3A coal", "3[ ] plastic ... 1.75%" sat below the live table on a page whose only footnote is 1).
_MARK_NUM = re.compile(r"(?<![\w.(/,-])(\d{1,3})\s*\[")


def _page_fn_numbers(block):
    nums = set()
    for i in range(len(block)):
        if _footnote_start(block, i):
            nums.add(_FN_NUM.match(block[i].strip()).group(1))
    return nums


def _marks(lines, k):
    """Footnote numbers marked on line k ("3[..." or "3" alone above a line opening with "[")."""
    found = _MARK_NUM.findall(lines[k])
    t = lines[k].strip()
    if re.fullmatch(r"\d{1,3}", t):
        nxt = next((ln.strip() for ln in lines[k + 1:k + 3] if ln.strip()), "")
        if nxt.startswith("["):
            found.append(t)
    return found


def _drop_orphan_old_text(body, block):
    """Move the run-on old text at the foot of the body into the footnote block when (1) it sits below a
    gap of 2+ blank lines under a mid-sentence live line, (2) it carries at least two markers whose
    footnotes are not on this page, and (3) it carries no marker whose footnote IS on this page."""
    nums = _page_fn_numbers(block)
    if not nums:
        return body, block
    best = None
    k = len(body) - 1
    while k > 0 and len(body) - k < 90:
        if body[k].strip() and not body[k - 1].strip():
            g = k - 1
            while g >= 0 and not body[g].strip():
                g -= 1
            if k - 1 - g >= 2 and g >= 0:
                region = [m for i in range(k, len(body)) for m in _marks(body, i)]
                if any(m in nums for m in region):
                    break                      # live text from here up: stop
                above = body[g].strip()
                if (sum(m not in nums for m in region) >= 2 and not re.search(r"[.;:\]\u201d]\s*$", above)):
                    best = k
            k = g + 1
        k -= 1
    if best is None:
        return body, block
    return body[:best], body[best:] + block


_MARKER = re.compile(r"(?<![\w.(/,-])\d{1,3}\s*(?=\[)")
_LIVE_MARK = re.compile(r"(?<![\w.(/,-])\d{1,3}\s*\[\s*[^\]\s]")   # "3[five hundred]", not "1[ ]"
_EMPTY = re.compile(r"^[\s\[\]\.\*]*$")


def _drop_sandwich(body, next_body):
    """Old text a long footnote quoted, sitting between a live sentence and its
    continuation on the next page (s.153: "... shall, at the time of" / old
    "(6A) ... (9) ..." / next page "making the payment ..."). Dropped when the
    next page starts in lower case, this page ends on a finished sentence, and the
    dropped part starts with a sub-section label."""
    nxt = next((ln.strip() for ln in next_body if ln.strip() and ln.strip() != ".."), "")
    txt = [i for i, ln in enumerate(body) if ln.strip() and ln.strip() != ".."]
    if not nxt or not nxt[0].islower() or len(txt) < 3:
        return body
    if not re.search(r"[.;:\]\u201d]\s*$", body[txt[-1]].strip()):
        return body                       # this page's own last line runs on
    for a, b in zip(txt, txt[1:]):
        line, after = body[a].strip(), body[b].strip()
        gap = b - a > 1 or any(body[k].strip() == ".." for k in range(a + 1, b))
        if (gap and not re.search(r"[.;:\]\u201d,\u2014\-]\s*$", line)
                and re.match(r"\(\d+[A-Z]*\)\s", after)):
            return body[:a + 1]
    return body


def _clean_lines(raw_lines, meta=None):
    """Full cleaned text of a book as a list of lines (footnotes, headers removed).
    meta (a dict), when given, receives "page_of" (page index of every output line) and "blocks" (the
    footnote lines of every page)."""
    text = "\n".join(raw_lines)
    pages = text.split("\f")
    out, carry, bodies, blocks, page_of = [], False, [], [], []
    for p in pages:
        body, carry = _clean_page(p.split("\n"), carry)
        bodies.append(body)
        blocks.append(_LAST_BLOCK[0])
    for n, body in enumerate(bodies):
        body = _drop_sandwich(body, bodies[n + 1] if n + 1 < len(bodies) else [])
        for ln in body:
            t = _MARKER.sub("", ln.strip())
            t = re.sub(r"[ \t]{2,}", " ", t)
            if not t or _EMPTY.match(t) or t == "..":
                continue
            out.append(t)
            page_of.append(n)
    if meta is not None:
        meta.update(page_of=page_of, blocks=blocks)
    return out


# ── sections ─────────────────────────────────────────────────────────────────
_HEAD = re.compile(r"^\[{0,2}\s*[“\"]?\s*0?(\d{1,3}[A-Z]{0,4})(?:\.|\](?=\s+[A-Z]))\s*[-–]?\s*(?:\[\s*\*+\s*\]\s*)?"
                   r"\[?\d{0,3}\s*\[?\s*[“\"]?\s*([A-Z][^\n]{1,160}|$)")
# Batch 34: "Non-active taxpayer.– (1)", "Maintenance and Preservation of registers.- (1)" — a rule / section
# heading by its shape, for headings inserted after the table of contents was printed
_STRONG_TITLE = re.compile(r"^[A-Z][A-Za-z ,'’()/&-]{2,90}?\.?\s*[-–—]+\s*(?:\(1\)|[A-Z“\"]|$)")
_BODY_START = re.compile(r"^\s*\[?\s*0?1\.\s*\[?\s*Short title", re.I)
_TOC_NUM = re.compile(r"^\s*\[?\s*0*(\d{1,3}[A-Z]{0,4})\.?(?=\s|$)")
_SCHEDULE = re.compile(
    r"^\s*\[?(?:THE\s+)?(FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|"
    r"TWELFTH|THIRTEENTH|FOURTEENTH|FIFTEENTH)\s+SCHEDULE\b[^a-z]{0,30}$")
_PART = re.compile(r"^\s*\[?PART\s*[-–]?\s*([IVXL]+[A-Z]?)\b", re.I)
_DIV = re.compile(r"^\s*(?:\d{1,3}\s*)?\[?\s*(?:Division|DIVISION)\s+([IVXL]+[A-Z]{0,2})\b")


def _key(num):
    m = re.match(r"(\d+)([A-Z]*)", num)
    return (int(m.group(1)), m.group(2))


def _norm(num):
    num = str(num).strip().upper().rstrip(".")
    num = re.sub(r"^(?:SECTION|SEC|S|RULE|R)\.?\s*", "", num)
    num = re.sub(r"\(.*$", "", num).strip()                   # "37(1A)" -> "37"
    m = re.match(r"0*(\d{1,3}[A-Z]{0,4})$", num)
    return m.group(1) if m else ""


def _longest_chain(cands):
    """Longest run of headings whose numbers strictly increase down the book.
    Stray numbers (table rows, cross references, a form line '14. Net gain')
    fall out because keeping them would break the longer real sequence."""
    import bisect
    tails, tails_idx, prev = [], [], [None] * len(cands)
    for n, c in enumerate(cands):
        pos = bisect.bisect_left(tails, c[0])
        if pos == len(tails):
            tails.append(c[0]); tails_idx.append(n)
        else:
            tails[pos] = c[0]; tails_idx[pos] = n
        prev[n] = tails_idx[pos - 1] if pos else None
    out, n = [], tails_idx[-1] if tails_idx else None
    while n is not None:
        out.append(cands[n]); n = prev[n]
    return out[::-1]


_BOOKS = {}   # key -> parsed book


def _parse(book):
    if book in _BOOKS:
        return _BOOKS[book]
    path = os.path.join(LAW_DIR, BOOKS[book][0])
    with open(path, encoding="utf-8", errors="ignore") as f:
        raw = f.read().split("\n")
    # table of contents = everything before the body's "1. Short title" heading
    starts = [i for i, ln in enumerate(raw) if _BODY_START.match(ln)]
    body_at = starts[-1] if starts else 0
    toc = set()
    for ln in raw[:body_at]:
        m = _TOC_NUM.match(ln)
        if m and int(re.match(r"\d+", m.group(1)).group()) <= 400:
            toc.add(m.group(1))
    meta = {}
    lines = _clean_lines(raw[body_at:], meta)
    first_sched = next((i for i, ln in enumerate(lines) if _SCHEDULE.match(ln)
                        and _SCHEDULE.match(ln).group(1).upper() == "FIRST"), len(lines))
    keep = [i for i, ln in enumerate(lines) if i >= first_sched or not re.fullmatch(r"\d{1,3}", ln)]
    lines = [lines[i] for i in keep]
    page_of = [meta["page_of"][i] for i in keep]

    # schedules start at the first schedule title after the sections
    sched_at = next((i for i, ln in enumerate(lines) if _SCHEDULE.match(ln)
                     and (_SCHEDULE.match(ln).group(1).upper() == "FIRST")), len(lines))

    cands, extras = [], []
    for i, ln in enumerate(lines[:sched_at]):
        m = _HEAD.match(ln)
        if not m:
            continue
        num = m.group(1)
        title = m.group(2)
        at = i
        if not title:                 # "60A." alone, title on the next line
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            prv = lines[i - 1] if i else ""
            if re.match(r"[\[“\"]?[A-Z]", nxt):
                title = nxt.lstrip("[“\" ")
            elif _STRONG_TITLE.match(prv.lstrip("[ ")) and toc and num in toc:
                # Batch 34: "Title.– The following is ...", then "80." alone on the next line (ST rule 80)
                title, at = prv.lstrip("[“\" "), i - 1
            else:
                continue
        if toc and num not in toc:
            if _STRONG_TITLE.match(title):
                extras.append((_key(num), num, at, title.strip()))   # Batch 34: inserted after the TOC
            continue
        i = at
        if "___" in title or ln.lstrip("[ ").startswith(("“", '"')):   # form line / quoted old text
            continue
        cands.append((_key(num), num, i, title.strip()))
    chain = _longest_chain(cands)
    # Batch 34: a heading missing from the TOC (inserted later by an SRO / Finance Act) is added only where it
    # sits between its neighbours by BOTH number and position — it splits one range and moves no other
    for k, num, i, t in sorted(extras, key=lambda x: x[2]):
        if any(c[1] == num for c in chain):
            continue
        prev = max((c for c in chain if c[0] < k), key=lambda c: c[0], default=None)
        nxt = min((c for c in chain if c[0] > k), key=lambda c: c[0], default=None)
        if prev and prev[2] < i and (nxt is None or i < nxt[2]):
            chain = sorted(chain + [(k, num, i, t)], key=lambda c: c[2])
    heads = [(num, i, t) for _k, num, i, t in chain]

    sections = {}
    for n, (num, i, title) in enumerate(heads):
        end = heads[n + 1][1] if n + 1 < len(heads) else sched_at
        title = re.split(r"\s*[.\-–—―:]\s*[—–\-―]|\.\s*$|\.\s+\(", title)[0].strip(" .-–—―[]")
        title = re.sub(r"\s{2,}", " ", re.sub(r"\[\s*\.*\s*\]|[\[\]]", " ", title)).strip()
        sections[num] = {"start": i, "end": end, "title": title[:90]}

    # label every line: section for the body, schedule/part/division after it
    labels = [""] * len(lines)
    order = sorted(sections.items(), key=lambda x: x[1]["start"])
    for num, s in order:
        unit = BOOKS[book][3]
        lab = f"{unit} {num}. {s['title']}"
        for j in range(s["start"], s["end"]):
            labels[j] = lab
    sch = part = div = ""
    for j in range(sched_at, len(lines)):
        ln = lines[j]
        m = _SCHEDULE.match(ln)
        if m:
            sch, part, div = m.group(1).title() + " Schedule", "", ""
        mp = _PART.match(ln)
        if mp and sch:
            part, div = "Part " + mp.group(1).upper(), ""
        md = _DIV.match(ln)
        if md and sch:
            div = "Division " + md.group(1)
        labels[j] = " ".join(x for x in (sch, part, div) if x)
    _BOOKS[book] = {"lines": lines, "sections": sections, "labels": labels, "sched_at": sched_at,
                    "page_of": page_of, "blocks": meta["blocks"]}
    return _BOOKS[book]


# ── Batch 21 part 2: old text quoted in footnotes, for questions about a past tax year ─────────────────
_QUOTES = re.compile(r"read\s+as\s+(?:follows|under)|which\s+read|as\s+follows\s*:", re.I)
_ACT = re.compile(r"(Finance\s+(?:\(Supplementary\)\s+)?(?:\(Amendment\)\s+)?(?:Act|Ordinance)|"
                  r"Tax\s+Laws\s+\(Amendment\)\s+(?:Act|Ordinance)|S\.\s?R\.\s?O\.?\s*[\d()A-Z/]+)"
                  r"[,\s]*(?:No\.?\s*\w+\s*)?(?:of\s+|dated\s+[^,.\n]*?)?(\d{4})", re.I)
MAX_OLD_CHARS = 3000


def _page_notes(b, n):
    """The footnotes of page n as [(number, text)]. Old text that ran on from page n onto page n+1 (the
    lines of page n+1's block above its first numbered footnote) is joined to page n's last footnote."""
    def split(block):
        starts = [i for i in range(len(block)) if _footnote_start(block, i)]
        head = block[:starts[0]] if starts else block
        notes = []
        for k, st in enumerate(starts):
            en = starts[k + 1] if k + 1 < len(starts) else len(block)
            notes.append((_FN_NUM.match(block[st].strip()).group(1),
                          " ".join(ln.strip() for ln in block[st:en] if ln.strip())))
        return head, notes
    blocks = b.get("blocks") or []
    if not 0 <= n < len(blocks):
        return []
    _h, notes = split(blocks[n])
    if notes and n + 1 < len(blocks):
        head, _x = split(blocks[n + 1])
        more = " ".join(ln.strip() for ln in head if ln.strip())
        if more:
            notes[-1] = (notes[-1][0], notes[-1][1] + " " + more)
    return notes


def _tidy(t):
    t = re.sub(r"^\d{1,3}\s+", "", t)
    t = _MARKER.sub("", t)
    return re.sub(r"\s{2,}", " ", t.replace("..", " ")).strip()


def old_versions(book, start, end):
    """Footnotes on the pages of lines [start, end) of a book that quote replaced or omitted text, oldest
    Act last: [{"change": "Table substituted thought Finance Act, 2020 ...", "by": "Finance Act, 2020",
    "year": 2020, "old_text": "PART II RATES OF ADVANCE TAX ..."}]."""
    b = _parse(book)
    pages = sorted(set(b["page_of"][max(start, 0):max(end, start + 1)]))
    out = []
    for n in pages:
        for _num, t in _page_notes(b, n):
            m = _QUOTES.search(t)
            if not m:
                continue
            head, old = t[:m.end()], t[m.end():]
            a = _ACT.search(head)
            item = {"change": _tidy(head).rstrip(":")[:300],
                    "by": re.sub(r"\s+", " ", a.group(0)).strip(" ,") if a else "",
                    "year": int(a.group(2)) if a else None,
                    "old_text": _tidy(old).lstrip(":- ")[:MAX_OLD_CHARS]}
            if len(_tidy(old)) > MAX_OLD_CHARS:
                item["old_text_cut"] = True
            if item["old_text"] and item not in out:
                out.append(item)
    return out


def tax_year_end(value):
    """'2019-2020', '2019-20', 'TY2020', 2020 -> 2020; None when no year is given."""
    m = re.findall(r"(?<!\d)(\d{4})(?:\s*[-/]\s*(\d{2,4}))?", str(value or ""))
    if not m:
        return None
    y1, y2 = m[0]
    if y2:
        return int(y2) if len(y2) == 4 else int(str(y1)[:2] + y2)
    return int(y1)


def history_for(book, start, end, tax_year, current_end):
    """What to attach for a past tax year: the old versions replaced by an Act of that year or later
    (the earliest such Act first), with the reading rule. {} for the current year or no year."""
    ty = tax_year_end(tax_year)
    if not ty or ty >= current_end:
        return {}
    olds = [o for o in old_versions(book, start, end) if o["year"] and o["year"] >= ty]
    olds.sort(key=lambda o: o["year"])
    note = (f"Asked about tax year {ty - 1}-{ty}. The text above is the CURRENT law. ")
    if not olds:
        return {"as_of_tax_year": f"{ty - 1}-{ty}", "older_versions": [],
                "history_note": note + "No footnote on these pages quotes an older version replaced on or after "
                                       f"{ty}. Say the older text is not in the law text here; do not give "
                                       "today's rate as that year's rate without saying so."}
    return {"as_of_tax_year": f"{ty - 1}-{ty}", "older_versions": olds[:4],
            "history_note": note + "older_versions quote text that was replaced, each with the Act that replaced "
                                   "it. The version replaced by the EARLIEST Act dated in or after the year asked "
                                   "is the likeliest text for that year, if it is about the same provision (read "
                                   "'change'). A Finance Act usually takes effect from 1 July of its year, but "
                                   "check: say which Act replaced the text and that the exact date the change "
                                   "took effect should be confirmed. Never present an old version as current law."}


def sections_in(book):
    return list(_parse(book)["sections"]) if book in BOOKS else []


_HISTORY = {}


def history(book, number):
    """Footnotes on when a section / rule was inserted, substituted or omitted,
    e.g. ["Section 7E inserted by the Finance Act, 2022.",
          "Section 7E omitted by the Finance Act, 2026."]. Used when a section is
    not in the current text, so the answer can say it was omitted and when."""
    if book not in BOOKS:
        return []
    if book not in _HISTORY:
        with open(os.path.join(LAW_DIR, BOOKS[book][0]), encoding="utf-8", errors="ignore") as f:
            _HISTORY[book] = f.read()
    num = re.escape(str(number).strip().upper())
    word = "Rule" if book.endswith("rules") else "Section"
    pat = re.compile(rf"\b{word}s?\s+(?:[\dA-Z]+\s*(?:,|and|&)\s*)*{num}(?![\dA-Z])[^\n.]*?"
                     rf"\b(?:inserted|substituted|omitted|added|deleted|renumbered|re-numbered)\b[^\n]*", re.I)
    out = []
    for m in pat.finditer(_HISTORY[book]):
        line = re.split(r"(?<=\d{4}[.)])\s", m.group(0).strip())[0].strip()
        line = re.sub(r"\s*The (?:omitted|substituted).*$", "", line, flags=re.I).strip()
        if line and line not in out:
            out.append(line)
    return out[:6]


def omitted_note(book, number, sub=None):
    """Batch 23a: the footnote saying a section (or one of its sub-units) was omitted, e.g.
    "Section 7E omitted by the Finance Act, 2026." — None when the text records no omission.
    A section counts only when it is absent from the current text."""
    try:
        if sub is None:
            if _norm(number) in set(sections_in(book)):
                return None
            lines = [h for h in history(book, number) if re.search(r"\bomitted\b", h, re.I)]
        else:
            s = re.escape(str(sub).strip("() "))
            lines = [a for a in amendments(book, number)
                     if re.search(rf"(?:sub-?\s*section|clause)s?\s*(?:\(\w+\)\s*(?:,|and|&)\s*)*\({s}\)[^.]*\bomitted\b",
                                  a, re.I)]
    except Exception:
        return None
    if not lines:
        return None
    return re.sub(r"\s*The omitted.*$", "", lines[-1], flags=re.I).strip()


_OMIT_WORDS = re.compile(r"\bomit\w*|\brepeal\w*|no longer (?:in force|exists?|applies)|\bdeleted\b", re.I)


def says_omitted(answer, number):
    """Does the answer say this provision was omitted / repealed (within ~160 characters of naming it)?"""
    num = re.escape(str(number).strip())
    for m in re.finditer(rf"(?<!\w)(?<!\d\.){num}(?![0-9A-Z])", answer or ""):   # Batch 45: "s.62" counts
        if _OMIT_WORDS.search((answer or "")[max(0, m.start() - 160): m.end() + 160]):
            return True
    return False


def _window(text, focus, limit):
    """Part of a long text around the first place the focus words appear."""
    words = [w for w in _tokens(focus) if len(w) > 2]
    if not words:
        return None
    low = text.lower()
    best, best_hits = None, 0
    for m in re.finditer(re.escape(words[0]), low):
        seg = low[max(0, m.start() - 300): m.start() + 1500]
        hits = sum(w in seg for w in words)
        if hits > best_hits:
            best, best_hits = m.start(), hits
    if best is None:
        for w in words[1:]:
            i = low.find(w)
            if i >= 0:
                best = i
                break
    if best is None:
        return None
    start = max(0, best - limit // 4)
    start = text.rfind("\n", 0, start) + 1
    return text[start:start + limit]


CURRENT_TY_END = 2027   # the edition in law_texts/ is the law as amended by the Finance Act, 2026


def get_section(book, number, focus=None, page=None, tax_year=None):
    """Current text of section / rule `number` (e.g. '147A', '114', '81B', 's.37(1A)').
    For a long section, `focus` (e.g. 'return not filed', 'salary definition')
    returns the part that mentions those words."""
    if book not in BOOKS:
        return None
    num = _norm(number)
    if not num:
        return None
    try:
        b = _parse(book)
    except FileNotFoundError:
        return None
    s = b["sections"].get(num)
    if not s:
        return None
    text = "\n".join(b["lines"][s["start"]:s["end"]])
    part = None
    if focus and len(text) > MAX_SECTION_CHARS:
        part = _window(text, focus, MAX_SECTION_CHARS)
    out = {"book": BOOKS[book][1], "edition": BOOKS[book][2], "section": num,
           "unit": BOOKS[book][3], "title": s["title"]}
    if part:
        out.update(text=part, truncated=True, note=f"Part of the section around '{focus}'.")
    else:
        _page_out(out, text, page)
        if out["truncated"]:
            labs = []
            for m in _LABEL.finditer(text):
                if m.group(1) not in labs:
                    labs.append(m.group(1))
            out["clauses"] = labs[:120]
            out["note"] = out["note"] + (" Or read one sub-section / clause with clause=<label> (e.g. clause='43A'),"
                                         " or call again with focus=<words>.")
    out["cross_references"] = cross_refs(book, text, num)
    out["amendments"] = amendments(book, num)
    if tax_year:
        out.update(history_for(book, s["start"], s["end"], tax_year, CURRENT_TY_END))
    return out


# ── sub-units, cross references, amendments ─────────────────────────────────
_LABEL = re.compile(r"(?:^|(?<=[\s\[“\"—–-]))\((\d{1,3}[A-Z]{0,4})\)")


def _full_text(book, number):
    num = _norm(number)
    try:
        b = _parse(book)
    except FileNotFoundError:
        return None, None
    s = b["sections"].get(num) if num else None
    if not s:
        return None, None
    return num, "\n".join(b["lines"][s["start"]:s["end"]])


def get_clause(book, number, clause):
    """One sub-section / clause / sub-rule of a section or rule, e.g. ('sta', '2', '43A') -> clause (43A)
    of section 2; ('it_rules', '81B', '6') -> sub-rule (6) of Rule 81B. Read from the FULL text, so a
    definition deep in a long section is not lost to the length cut."""
    if book not in BOOKS:
        return None
    num, text = _full_text(book, number)
    if not text:
        return None
    c = re.sub(r"[^0-9A-Za-z]", "", str(clause)).upper()
    labels = [(m.start(), m.group(1).upper()) for m in _LABEL.finditer(text)]
    starts = [p for p, lab in labels if lab == c]
    if not starts:
        return _lettered_clause(book, num, text, str(clause))
    def at_start(p):              # label opens a line (only spaces / brackets / quotes / footnote digits before it)
        line = text[text.rfind("\n", 0, p) + 1:p]
        return re.fullmatch(r"[\s\[“\"\d]*", line) is not None

    # the clause proper: an occurrence that opens a line (not a cross reference such as "sub-rule (6)")
    st = next((p for p in starts if at_start(p)), starts[0])
    def key(lab):
        m = re.match(r"(\d+)([A-Z]*)", lab)
        return (int(m.group(1)), m.group(2)) if m else (0, "")

    en = len(text)
    for p, lab in labels:                 # the next sibling: a later number at a line start ("(1)" back-references skip)
        if p > st and lab != c and re.match(r"\d+", lab) and at_start(p) and key(lab) > key(c):
            en = p
            break
    body = text[st:en].strip()
    return {"book": BOOKS[book][1], "edition": BOOKS[book][2], "section": num, "unit": BOOKS[book][3],
            "clause": f"({c})", "text": body[:MAX_SECTION_CHARS], "truncated": len(body) > MAX_SECTION_CHARS,
            "amendments": amendments(book, num)}


_LETTER = re.compile(r"(?m)^[\s\[“\"\d]*\(([a-z]{1,3})\)")
_ROMAN_ONLY = re.compile(r"^[ivxl]+$")


def _lettered_clause(book, num, text, clause):
    """Batch 29: a lettered clause directly under a section ("s.10(a)", "s.114(1)(ab)" read as 114 + 'ab').
    It must open a line; it runs to the next lettered sibling or numbered sub-section at a line start.
    Roman numerals ((i), (ii)) are sub-clauses inside it, never its end."""
    c = re.sub(r"[^A-Za-z]", "", clause).lower()
    if not c or c != re.sub(r"[^A-Za-z]", "", clause).lower() or not re.fullmatch(r"[a-z]{1,3}", c):
        return None
    marks = [(m.start(), m.group(1)) for m in _LETTER.finditer(text)]
    st = next((p for p, lab in marks if lab == c), None)
    if st is None:
        return None
    en = len(text)
    for p, lab in marks:
        if p > st and lab != c and not (_ROMAN_ONLY.match(lab) and not _ROMAN_ONLY.match(c)):
            en = p
            break
    m = re.search(r"(?m)^[\s\[“\"\d]*\(\d{1,3}[A-Z]{0,4}\)\s", text[st + 1:en])
    if m:
        en = st + 1 + m.start()
    body = text[st:en].strip()
    return {"book": BOOKS[book][1], "edition": BOOKS[book][2], "section": num, "unit": BOOKS[book][3],
            "clause": f"({c})", "text": body[:MAX_SECTION_CHARS], "truncated": len(body) > MAX_SECTION_CHARS,
            "amendments": amendments(book, num)}


_XREF = [
    (re.compile(r"\bsub-sections?\s+\([\w]+\)(?:\s*(?:,|and|or)\s*\([\w]+\))*\s+of\s+section\s+(\d+[A-Z]{0,4})", re.I), None),
    (re.compile(r"\bsections?\s+(\d+[A-Z]{0,4})(?:\s*(?:,|and|or)\s*(\d+[A-Z]{0,4}))?", re.I), None),
    (re.compile(r"\brules?\s+(\d+[A-Z]{0,4})", re.I), "rules"),
]
_SCHED_REF = re.compile(r"\b(?:(Division\s+[IVXL]+[A-Z]{0,3})\s+of\s+)?(?:(Part[\s-]+[IVXL]+)\s+of\s+)?the\s+"
                        r"(First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth|Eleventh|Twelfth|"
                        r"Thirteenth|Fourteenth)\s+Schedule", re.I)


def cross_refs(book, text, self_num=None):
    """Provisions a text refers to: other sections / rules / schedule divisions, so the related law can be
    read too ("subject to section 7B", "Division IA of Part III of the First Schedule", "Rule 81B")."""
    other = {"ito": "it_rules", "it_rules": "ito", "sta": "st_rules", "st_rules": "sta"}
    out, seen = [], set()
    t = str(text or "")
    for rx, kind in _XREF:
        for m in rx.finditer(t):
            win = t[m.end(): m.end() + 80]
            b = book
            if kind == "rules":
                b = book if book.endswith("rules") else other.get(book, book)
            elif book.endswith("rules"):
                b = other.get(book, book)                     # "section 153" in the Rules = the Act / Ordinance
            if re.match(r"\s*of\s+the\s+Income\s+Tax\s+Ordinance", win, re.I):
                b = "ito"
            elif re.match(r"\s*of\s+the\s+(?:Sales\s+Tax\s+Act|Act)", win, re.I) and book in ("st_rules", "sta"):
                b = "sta"
            elif re.match(r"\s*of\s+the\s+(?:Customs|Federal\s+Excise)", win, re.I):
                continue
            for g in m.groups():
                if not g:
                    continue
                key = (b, g.upper())
                if key in seen or (b == book and g.upper() == str(self_num or "").upper()):
                    continue
                seen.add(key)
                out.append({"book": b, "number": g.upper()})
    for m in _SCHED_REF.finditer(t):
        ref = " ".join(x for x in (m.group(3).title() + " Schedule", m.group(2), m.group(1)) if x)
        if ref not in seen:
            seen.add(ref)
            out.append({"book": book if not book.endswith("rules") else other[book], "schedule": ref})
    return out[:14]


_FA = re.compile(r"(Finance\s+(?:\(Supplementary\)\s+)?Act|Tax\s+Laws\s+\(Amendment\)\s+(?:Act|Ordinance)|"
                 r"Finance\s+Ordinance|S\.?R\.?O\.?\s*\d+)", re.I)


_AMEND = {}


def amendments(book, number):
    """Cached: see _amendments."""
    k = (book, _norm(number))
    if k not in _AMEND:
        _AMEND[k] = _amendments(book, number)
    return list(_AMEND[k])


def _amendments(book, number):
    """Amendment footnotes printed within a section / rule (which Finance Act changed what), newest year
    first, e.g. ['Finance Act, 2025: the words “or fails to issue electronic invoices after integration”
    added']. Empty when the text carries none."""
    if book not in BOOKS:
        return []
    num = _norm(number)
    b = _parse(book)
    s = b["sections"].get(num) if num else None
    if not s:
        return []
    if book not in _HISTORY:
        with open(os.path.join(LAW_DIR, BOOKS[book][0]), encoding="utf-8", errors="ignore") as f:
            _HISTORY[book] = f.read()
    raw = _HISTORY[book]
    order = sorted(b["sections"].items(), key=lambda kv: kv[1]["start"])
    names = [n for n, _v in order]
    nxt = order[names.index(num) + 1] if names.index(num) + 1 < len(order) else None
    head = re.compile(r"(?m)^\W{0,6}\d*\[?\s*" + re.escape(num) + r"\.\s*" +
                      r"\s*".join(re.escape(w) for w in s["title"].split()[:3]))
    hits = [m.start() for m in head.finditer(raw)]
    if not hits:
        return []
    st = hits[-1]
    en = len(raw)
    if nxt:
        nhead = re.compile(r"(?m)^\W{0,6}\d*\[?\s*" + re.escape(nxt[0]) + r"\.\s*" +
                           r"\s*".join(re.escape(w) for w in nxt[1]["title"].split()[:3]))
        nh = [m.start() for m in nhead.finditer(raw, st + 1)]
        if nh:
            en = nh[0]
    out = []
    for ln in raw[st:en].split("\n"):
        ln = " ".join(ln.split())
        other = re.match(r"^(?:New\s+)?(?:section|rule)s?\s+(\d+[A-Z]{0,4})\b", ln, re.I)
        if other and other.group(1).upper() != num:
            continue                                          # a neighbouring section's footnote on the same page
        if _FA.search(ln) and re.search(r"(19|20)\d{2}", ln) and len(ln) < 400 and not re.match(r"^\(", ln):
            ln = ln[:220]
            if ln not in out:
                out.append(ln)
    yr = lambda x: max([int(y) for y in re.findall(r"(?:19|20)\d{2}", x)] or [0])
    return sorted(out, key=yr, reverse=True)[:8]


_ORD = ["FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH", "EIGHTH", "NINTH",
        "TENTH", "ELEVENTH", "TWELFTH", "THIRTEENTH", "FOURTEENTH", "FIFTEENTH"]
_ROMAN = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI", "7": "VII", "8": "VIII",
          "9": "IX", "10": "X", "11": "XI", "12": "XII", "13": "XIII", "14": "XIV", "15": "XV"}


def get_schedule(book, schedule, part=None, division=None, clause=None, focus=None, page=None, tax_year=None):
    """Text from a Schedule: a Part / Division, or one numbered clause such as
    Second Schedule, Part I, clause (139)."""
    if book not in BOOKS:
        return None
    sch = str(schedule).strip().upper().replace("SCHEDULE", "").strip()
    sch = _ORD[int(sch) - 1] if sch.isdigit() and 0 < int(sch) <= 15 else sch
    if sch not in _ORD:
        return None
    want = sch.title() + " Schedule"
    roman = lambda v: _ROMAN.get(str(v).strip().upper().replace("PART", "").replace("DIVISION", "").strip(),
                                 str(v).strip().upper().replace("PART", "").replace("DIVISION", "").strip())
    if part:
        want += " Part " + roman(part)
    if division:
        want += " Division " + roman(division)
    b = _parse(book)
    idx = [i for i, lab in enumerate(b["labels"]) if lab == want or lab.startswith(want + " ")]
    if not idx:
        return None
    lines = b["lines"][idx[0]: idx[-1] + 1]
    rng = (idx[0], idx[-1] + 1)
    label = want
    if clause:
        c = re.sub(r"[^0-9A-Za-z]", "", str(clause)).upper()
        num = re.compile(r"^\[?\s*\((" + re.escape(c) + r")\)", re.I)
        anyc = re.compile(r"^\[?\s*\((\d{1,3}[A-Z]{0,3})\)")
        st = next((i for i, ln in enumerate(lines) if num.match(ln)), None)
        if st is None:
            return None
        en = st + 1
        while en < len(lines) and not (anyc.match(lines[en]) and anyc.match(lines[en]).group(1).upper() != c
                                        and not re.match(r"^\[?\s*\((?:[ivxl]+|[a-z])\)", lines[en])):
            en += 1
        lines = lines[st:en]
        rng = (rng[0] + st, rng[0] + en)
        label += f", clause ({c})"
    text = "\n".join(lines)
    out = {"book": BOOKS[book][1], "edition": BOOKS[book][2], "schedule": label}
    hist = history_for(book, rng[0], rng[1], tax_year, CURRENT_TY_END) if tax_year else {}
    if focus and len(text) > SOFT_MAX_CHARS:
        part_ = _window(text, focus, MAX_SECTION_CHARS)
        if part_:
            out.update(text=part_, truncated=True, note=f"Part of the schedule around '{focus}'.",
                       other_pages=_outline(_paginate(text), 0))
            out.update(hist)
            return out
    out = _page_out(out, text, page)
    out.update(hist)
    return out


# ── search ───────────────────────────────────────────────────────────────────
# Roman Urdu / Urdu / everyday words -> English terms used in the statutes
_GLOSSARY = {
    "jurmana": "penalty", "jurmane": "penalty", "jurmanah": "penalty", "saza": "penalty prosecution",
    "late": "default due date", "dair": "default due date", "deir": "default due date",
    "gosh": "return", "goshwara": "return", "gosha": "return", "wapsi": "refund", "refund": "refund",
    "tankhwa": "salary", "tankhwah": "salary", "tankha": "salary", "salary": "salary employer",
    "kiraya": "rent property", "kiraye": "rent property", "makaan": "immovable property",
    "makan": "immovable property", "ghar": "immovable property house", "plot": "immovable property plot",
    "zameen": "immovable property land", "jaidad": "immovable property", "property": "immovable property",
    "gaari": "motor vehicle", "gari": "motor vehicle", "gaadi": "motor vehicle", "car": "motor vehicle",
    "munafa": "profit gain", "nafa": "profit gain", "faida": "profit gain",
    "hissas": "shares securities", "shares": "shares securities", "share": "shares securities",
    "tohfa": "gift", "tohfe": "gift", "gift": "gift", "wirasat": "inheritance", "virasat": "inheritance",
    "bachat": "saving profit on debt", "bank": "bank profit on debt",
    "filer": "active taxpayers list", "nonfiler": "active taxpayers list", "atl": "active taxpayers list",
    "notice": "notice", "audit": "audit", "chhoot": "exemption", "chhut": "exemption",
    "riayat": "exemption concession", "maaf": "exemption", "kharcha": "expenditure deduction",
    "kharche": "expenditure deduction", "karobar": "business", "kaarobar": "business",
    "dukaan": "business", "dukan": "business", "bechna": "sale disposal", "becha": "sale disposal",
    "bechne": "sale disposal", "khareed": "purchase acquisition", "khareedna": "purchase acquisition",
    "kharida": "purchase acquisition", "bahar": "non-resident abroad", "overseas": "non-resident",
    "pension": "pension", "zakat": "zakat", "sood": "profit on debt interest",
    "talaba": "education", "fees": "fee", "fee": "fee", "school": "educational institution tuition",
    "biwi": "spouse", "shohar": "spouse", "bacha": "child", "bachay": "child", "bachon": "child",
    "rishtedar": "relative", "bhai": "relative", "behan": "relative", "walid": "relative",
    "kaise": "", "kitna": "", "kitni": "", "kya": "", "hai": "", "hain": "", "kab": "",
    # Urdu script
    "ٹیکس": "tax", "جرمانہ": "penalty", "گوشوارہ": "return", "تنخواہ": "salary", "کرایہ": "rent",
    "جائیداد": "immovable property", "گاڑی": "motor vehicle", "منافع": "profit", "تحفہ": "gift",
    "فائلر": "active taxpayers list", "ریفنڈ": "refund", "نوٹس": "notice", "کاروبار": "business",
    "استثنیٰ": "exemption", "زکوٰۃ": "zakat", "پنشن": "pension",
}
_URDU_TOKEN = re.compile(r"[؀-ۿ]+")

_INDEX = {}


def expand_query(query):
    """English legal terms added for Roman Urdu / Urdu words in the question."""
    q = str(query or "")
    extra = []
    for w in _TOKEN.findall(q.lower()) + _URDU_TOKEN.findall(q):
        add = _GLOSSARY.get(w)
        if add:
            extra.append(add)
    return (q + " " + " ".join(extra)).strip()


TITLE_WEIGHT = 1.5


def _stem(w):
    """Very small English stemmer so 'refunds' ~ 'refund', 'penalties' ~ 'penalty'."""
    for suf, rep in (("ies", "y"), ("sses", "ss"), ("ings", ""), ("ing", ""), ("s", "")):
        if len(w) > 4 and w.endswith(suf) and not w.endswith("ss"):
            return w[: -len(suf)] + rep
    return w


def _stem_all(text):
    return " ".join(_stem(w) for w in _TOKEN.findall(str(text).lower()))


def _tokens(text):
    return [t for t in _TOKEN.findall(str(text).lower()) if t not in _STOP]


def _build():
    docs = []
    for key in BOOKS:
        try:
            b = _parse(key)
        except FileNotFoundError:
            continue
        lines, labels = b["lines"], b["labels"]
        # passages never cross a section boundary
        bounds = sorted({s["start"] for s in b["sections"].values()} | {0, b["sched_at"], len(lines)})
        for a, z in zip(bounds, bounds[1:]):
            step = CHUNK_LINES - OVERLAP
            for i in range(a, max(z - OVERLAP, a + 1), step):
                block = lines[i:min(i + CHUNK_LINES, z)]
                if not block:
                    continue
                text = "\n".join(block)[:MAX_PASSAGE_CHARS]
                label = labels[i] if i < len(labels) else ""
                toks = _tokens(_stem_all(text)) + _tokens(_stem_all(label)) * 3     # headings weigh more
                sec = next((n for n, s in b["sections"].items() if s["start"] <= i < s["end"]), None)
                title = b["sections"][sec]["title"] if sec else label
                docs.append({"book": key, "label": label, "section": sec, "text": text,
                             "tf": Counter(toks), "len": len(toks),
                             "title": set(_tokens(_stem_all(title)))})
    df = defaultdict(int)
    for d in docs:
        for t in d["tf"]:
            df[t] += 1
    n = len(docs) or 1
    idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
    avg = sum(d["len"] for d in docs) / n
    return {"docs": docs, "idf": idf, "avg": avg}


def _index():
    if "i" not in _INDEX:
        _INDEX["i"] = _build()
    return _INDEX["i"]


def search_law(query, book=None, k=3):
    """Return the k best passages for query. book = one key of BOOKS or None for all."""
    idx = _index()
    q = _tokens(_stem_all(expand_query(query)))
    if not q:
        return []
    k1, b = 1.5, 0.75
    scored = []
    for d in idx["docs"]:
        if book and d["book"] != book:
            continue
        s = 0.0
        for t in q:
            f = d["tf"].get(t)
            if f:
                s += idx["idf"][t] * f * (k1 + 1) / (f + k1 * (1 - b + b * d["len"] / idx["avg"]))
        if s:
            hit = [t for t in set(q) if t in d["title"]]
            if hit:      # the section's own title names the topic: strong signal
                s += TITLE_WEIGHT * sum(idx["idf"].get(t, 0) for t in hit) / math.sqrt(len(d["title"]) or 1)
            scored.append((s, d))
    scored.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for s, d in scored:
        key = (d["book"], d["label"])
        if key in seen:          # one passage per section keeps results varied
            continue
        seen.add(key)
        out.append({"book": BOOKS[d["book"]][1], "book_key": d["book"], "edition": BOOKS[d["book"]][2],
                    "section": d["section"], "near": d["label"], "text": d["text"]})
        if len(out) >= k:
            break
    return out