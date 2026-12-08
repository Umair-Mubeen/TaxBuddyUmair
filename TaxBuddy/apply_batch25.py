"""Batch 25: today's date and governing-law reads for informal questions
Run once from the folder that contains manage.py:
    python apply_batch25.py
Keeps CRLF, makes .bak backups, stops without writing if a file does not match.
Delete this script and the .bak files afterwards.
"""
import json
import shutil
import sys
from pathlib import Path

EDITS = json.loads('{"TaxBuddyApp/ai_verify.py": [["\\n    dropped = [c for c in cards_built if c.get(\\"type\\") == \\"calc\\" and c not in cards_kept]\\n", "\\n    # Batch 25: an informal question with a known governing provision must read it\\n    from . import ai_context\\n    miss = ai_context.missing_reads(user_text, calls)\\n    checks[\\"governing_law\\"] = ([\\"fail\\", \\"governing law not read: \\" + \\"; \\".join(f\\"{n} ({s})\\" for n, s in miss)]\\n                               if miss else [\\"ok\\", \\"\\"] if ai_context.intents(user_text) else [\\"na\\", \\"\\"])\\n\\n    dropped = [c for c in cards_built if c.get(\\"type\\") == \\"calc\\" and c not in cards_kept]\\n"], ["        key, reason = \\"partial\\", dims[\\"tax_year\\"][\\"reason\\"]\\n    elif \\"notice_guide\\" in names:\\n", "        key, reason = \\"partial\\", dims[\\"tax_year\\"][\\"reason\\"]\\n    elif checks.get(\\"governing_law\\", [\\"na\\"])[0] == \\"fail\\":\\n        key, reason = \\"partial\\", checks[\\"governing_law\\"][1]\\n    elif \\"notice_guide\\" in names:\\n"]], "TaxBuddyApp/ai_views.py": [["\\nfrom . import agent_tools, ai_facts\\nfrom . import ai_guard\\n", "\\nfrom . import agent_tools, ai_context, ai_facts\\nfrom . import ai_guard\\n"], ["        if isinstance(last, str):\\n            msgs[-1] = {\\"role\\": \\"user\\", \\"content\\": last + \\"\\\\n\\\\n\\" + ai_cards.LANG_HINT[lang]}\\n        elif isinstance(last, list) and last and last[-1].get(\\"type\\") == \\"text\\":\\n", "        if isinstance(last, str):\\n            msgs[-1] = {\\"role\\": \\"user\\", \\"content\\": last + ai_context.turn_suffix(user_msg, ai_cards.LANG_HINT[lang])}\\n        elif isinstance(last, list) and last and last[-1].get(\\"type\\") == \\"text\\":\\n"], ["            last = list(last)\\n            last[-1] = {\\"type\\": \\"text\\", \\"text\\": last[-1][\\"text\\"] + \\"\\\\n\\\\n\\" + ai_cards.LANG_HINT[lang]}\\n            msgs[-1] = {\\"role\\": \\"user\\", \\"content\\": last}\\n", "            last = list(last)\\n            last[-1] = {\\"type\\": \\"text\\", \\"text\\": last[-1][\\"text\\"] + ai_context.turn_suffix(user_msg, ai_cards.LANG_HINT[lang])}\\n            msgs[-1] = {\\"role\\": \\"user\\", \\"content\\": last}\\n"]], "TaxBuddyApp/management/commands/ai_test.py": [["                lang = ai_cards.detect_lang(q)\\n                msgs.append({\\"role\\": \\"user\\", \\"content\\": q + \\"\\\\n\\\\n\\" + ai_cards.LANG_HINT[lang]})\\n                info = {}\\n", "                lang = ai_cards.detect_lang(q)\\n                from TaxBuddyApp import ai_context\\n                msgs.append({\\"role\\": \\"user\\", \\"content\\": q + ai_context.turn_suffix(q, ai_cards.LANG_HINT[lang])})\\n                info = {}\\n"]]}')
out = {}
for rel, pairs in EDITS.items():
    path = Path(rel)
    if not path.exists():
        sys.exit(f"STOP: {path} not found. Run this next to manage.py.")
    raw = path.read_bytes()
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if rel.endswith('ai_verify.py') and 'governing law not read' in text:
        sys.exit("STOP: Batch 25 already applied")
    for i, (old, new) in enumerate(pairs, 1):
        if text.count(old) != 1:
            sys.exit(f"STOP: {path} edit {i} does not match your file. Nothing was written. Send me this file.")
        text = text.replace(old, new)
    out[path] = (text, crlf)
for path, (text, crlf) in out.items():
    shutil.copy2(path, str(path) + ".bak")
    path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    print("updated", path)
print("Done.")
