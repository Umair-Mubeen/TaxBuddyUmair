"""
TaxBuddyApp/ai_attach.py — Phase 5: PDF / image attachments for TaxBuddy Umair AI.

  POST /api/ai/upload/   (multipart, field "file")  ->  {"id", "name", "kind", "size", "pages"}

The file is checked by its real bytes (not the browser's content type), kept in a
private temp folder OUTSIDE media/static for AI_UPLOAD_TTL seconds (default 1 hour)
and then deleted. It is never stored in the database. The chat sends the file to
Claude as a document / image block on the turn it was attached and on follow-up
questions in the same chat while the file is still kept.

Only the owner (the browser's tbai_uid cookie) can use an upload id.
"""
import base64
import json
import logging
import os
import re
import secrets
import time

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

from . import ai_chats, ai_guard

logger = logging.getLogger(__name__)

UPLOAD_DIR = getattr(settings, "AI_UPLOAD_DIR",
                     os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ai_uploads_tmp"))
TTL = int(getattr(settings, "AI_UPLOAD_TTL", 3600))
MAX_PDF = 10 * 1024 * 1024          # 10 MB
MAX_IMAGE = 5 * 1024 * 1024         # 5 MB (Claude's per-image limit)
MAX_PAGES = 30
MAX_PER_TURN = 3
UPLOADS_PER_HOUR = int(getattr(settings, "AI_UPLOADS_PER_HOUR", 20))

_ID = re.compile(r"^[a-f0-9]{24}$")


def _kind(data):
    """('pdf'|'image', media_type) from the file's first bytes, or (None, None)."""
    if data[:5] == b"%PDF-":
        return "pdf", "application/pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image", "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image", "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image", "image/webp"
    return None, None


def _pages(data):
    """Page count of a PDF (0 if it cannot be told without a PDF library)."""
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))


def _safe_name(name):
    name = os.path.basename(str(name or "file"))
    name = re.sub(r"[^\w.\- ()؀-ۿ]", "_", name).strip() or "file"
    return name[:80]


def _paths(aid):
    return os.path.join(UPLOAD_DIR, aid + ".bin"), os.path.join(UPLOAD_DIR, aid + ".json")


def cleanup(max_age=None, dry_run=False):
    """Delete uploads older than the TTL (dry_run: only count them). Called on every upload and by ai_cleanup."""
    max_age = TTL if max_age is None else max_age
    if not os.path.isdir(UPLOAD_DIR):
        return 0
    now, n = time.time(), 0
    for f in os.listdir(UPLOAD_DIR):
        p = os.path.join(UPLOAD_DIR, f)
        try:
            if now - os.path.getmtime(p) > max_age:
                if not dry_run:
                    os.remove(p)
                n += 1
        except OSError:
            pass
    return n


def _owner(request):
    return ai_chats.owner_id(request)


@require_POST
@csrf_protect
def upload(request):
    def fail(msg, code=400):
        return ai_chats.attach_cookie(request, JsonResponse({"ok": False, "error": msg}, status=code))

    owner = _owner(request)
    hour = time.strftime("%Y%m%d%H")
    if ai_guard._bump(f"ai:up:{owner}:{hour}", 3700) > UPLOADS_PER_HOUR:
        return fail("Too many uploads this hour. Please try again later.", 429)
    f = request.FILES.get("file")
    if f is None:
        return fail("No file received.")
    if f.size > MAX_PDF:
        return fail("File is too large (PDF max 10 MB, image max 5 MB).")
    data = f.read(MAX_PDF + 1)
    kind, media = _kind(data)
    if kind is None:
        return fail("Only PDF, JPG, PNG or WEBP files can be attached.")
    if kind == "image" and len(data) > MAX_IMAGE:
        return fail("Image is too large (max 5 MB).")
    pages = _pages(data) if kind == "pdf" else 0
    if pages > MAX_PAGES:
        return fail(f"PDF has {pages} pages. Please attach {MAX_PAGES} pages or fewer.")
    if kind == "pdf" and b"/Encrypt" in data[:4096] + data[-4096:]:
        return fail("This PDF is password-protected. Please remove the password and attach again.")

    os.makedirs(UPLOAD_DIR, mode=0o700, exist_ok=True)
    cleanup()
    aid = secrets.token_hex(12)
    bin_path, meta_path = _paths(aid)
    with open(bin_path, "wb") as fh:
        fh.write(data)
    meta = {"owner": owner, "name": _safe_name(f.name), "kind": kind, "media": media,
            "size": len(data), "pages": pages, "cid": "", "t": time.time()}
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    return ai_chats.attach_cookie(request, JsonResponse(
        {"ok": True, "id": aid, "name": meta["name"], "kind": kind, "size": meta["size"], "pages": pages}))


def _load(aid, owner):
    if not _ID.match(str(aid or "")):
        return None, None
    bin_path, meta_path = _paths(aid)
    try:
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)
        if meta.get("owner") != owner or time.time() - meta.get("t", 0) > TTL:
            return None, None
        with open(bin_path, "rb") as fh:
            return meta, fh.read()
    except (OSError, ValueError):
        return None, None


def _bind(aid, meta, cid):
    """Remember which chat the upload belongs to, for follow-up questions."""
    if meta.get("cid") == cid:
        return
    meta["cid"] = cid
    try:
        with open(_paths(aid)[1], "w", encoding="utf-8") as fh:
            json.dump(meta, fh)
    except OSError:
        pass


def _chat_uploads(owner, cid):
    if not cid or not os.path.isdir(UPLOAD_DIR):
        return []
    out = []
    for f in os.listdir(UPLOAD_DIR):
        if not f.endswith(".json"):
            continue
        aid = f[:-5]
        meta, _ = _load(aid, owner) if _ID.match(aid) else (None, None)
        if meta and meta.get("cid") == cid:
            out.append((meta.get("t", 0), aid))
    return [aid for _t, aid in sorted(out)][-MAX_PER_TURN:]


def any_valid(request, ids):
    owner = _owner(request)
    return any(_load(i, owner)[0] for i in (ids or [])[:MAX_PER_TURN] if isinstance(i, str))


def blocks(request, ids, cid):
    """Claude content blocks + file names for this turn.

    ids: uploads attached to this question. With none, files attached earlier in
    the same chat (still within the TTL) are sent again so follow-ups can use them.
    Returns (blocks, new_names, earlier_names)."""
    owner = _owner(request)
    new = [i for i in (ids or []) if isinstance(i, str)][:MAX_PER_TURN]
    earlier = [] if new else _chat_uploads(owner, cid)
    out, names_new, names_old = [], [], []
    for aid in new + earlier:
        meta, data = _load(aid, owner)
        if not meta:
            continue
        _bind(aid, meta, cid)
        b64 = base64.standard_b64encode(data).decode("ascii")
        if meta["kind"] == "pdf":
            out.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64},
                        "title": meta["name"]})
        else:
            out.append({"type": "image", "source": {"type": "base64", "media_type": meta["media"], "data": b64}})
        (names_new if aid in new else names_old).append(meta["name"])
    return out, names_new, names_old
