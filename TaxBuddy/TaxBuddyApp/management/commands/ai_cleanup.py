"""
python manage.py ai_cleanup --dry-run       # show what WOULD be removed; deletes nothing
python manage.py ai_cleanup                 # purge deleted chats + chats idle > 365 days
python manage.py ai_cleanup --days 180
python manage.py ai_cleanup --usage-days 365  # also drop AIUsage rows older than this

Run weekly from cron. Deleted chats are removed for good; idle chats too.
Every run writes a timestamped line to stdout (the cron log) and its result to
AI_CLEANUP_STATUS_FILE, which ai_report shows. A failed run exits non-zero, logs the
error and, when settings.ADMINS is set, emails the admins.
"""
import json
import logging
import os
from datetime import timedelta

from django.conf import settings
from django.core.mail import mail_admins
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from TaxBuddyApp.models import AIConversation, AIUsage

log = logging.getLogger(__name__)


def status_file():
    return getattr(settings, "AI_CLEANUP_STATUS_FILE",
                   os.path.join(str(settings.BASE_DIR), "ai_cleanup_status.json"))


def write_status(data):
    try:
        with open(status_file(), "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        log.warning("ai_cleanup: could not write the status file %s", status_file())


def read_status():
    try:
        with open(status_file(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


class Command(BaseCommand):
    help = "Delete removed / old TaxBuddy Umair AI chats"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=365, help="delete chats idle longer than this")
        parser.add_argument("--usage-days", type=int, default=0, help="also delete AIUsage older than this (0 = keep)")
        parser.add_argument("--dry-run", action="store_true", help="count only; delete nothing")

    def handle(self, *args, **o):
        from TaxBuddyApp import ai_attach
        started = timezone.now()
        dry = o["dry_run"]
        try:
            cutoff = started - timedelta(days=o["days"])
            deleted = AIConversation.objects.filter(is_deleted=True)
            idle = AIConversation.objects.filter(is_deleted=False, updated__lt=cutoff)
            usage = (AIUsage.objects.filter(created__lt=started - timedelta(days=o["usage_days"]))
                     if o["usage_days"] else AIUsage.objects.none())
            if dry:
                n1, n2, n3 = deleted.count(), idle.count(), usage.count()
                n4 = ai_attach.cleanup(dry_run=True)
            else:
                n1, _ = deleted.delete()
                n2, _ = idle.delete()
                n3 = usage.delete()[0] if o["usage_days"] else 0
                n4 = ai_attach.cleanup()
        except Exception as e:
            log.exception("ai_cleanup failed")
            write_status({"at": started.isoformat(), "ok": False, "dry_run": dry, "error": str(e)[:300]})
            if getattr(settings, "ADMINS", None):
                mail_admins("TaxBuddy AI cleanup FAILED", f"ai_cleanup failed at {started:%Y-%m-%d %H:%M}: {e}",
                            fail_silently=True)
            raise CommandError(f"ai_cleanup failed: {e}")
        verb = "Would remove" if dry else "Removed"
        msg = (f"[{started:%Y-%m-%d %H:%M}] {'DRY RUN — nothing deleted. ' if dry else ''}"
               f"{verb} deleted chats ({n1} rows) and idle chats over {o['days']} days ({n2} rows)."
               + (f" {verb} {n3} usage rows older than {o['usage_days']} days." if o["usage_days"] else "")
               + f" {verb} {n4} expired upload files.")
        write_status({"at": started.isoformat(), "ok": True, "dry_run": dry, "days": o["days"],
                      "usage_days": o["usage_days"], "deleted_chats": n1, "idle_chats": n2,
                      "usage_rows": n3, "uploads": n4})
        self.stdout.write(msg)
