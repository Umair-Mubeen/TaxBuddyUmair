"""
Batch S1 — ai_cleanup: dry run, status record, failure alert, report line. Nothing here touches real data.

    python manage.py test TaxBuddyApp.tests_batch_s1 --settings=TaxBuddy.settings.local
"""
import json
import os
import tempfile
import time
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from . import ai_attach, ai_report
from .models import AIConversation


class CleanupS1Tests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.status = os.path.join(self.tmp, "status.json")
        self.ctx = override_settings(AI_CLEANUP_STATUS_FILE=self.status)
        self.ctx.enable()
        AIConversation.objects.create(owner="o" * 32, cid="gone01", title="x", is_deleted=True)
        old = AIConversation.objects.create(owner="o" * 32, cid="old001", title="y")
        AIConversation.objects.filter(pk=old.pk).update(updated=timezone.now() - timedelta(days=400))
        AIConversation.objects.create(owner="o" * 32, cid="keep01", title="z")

    def tearDown(self):
        self.ctx.disable()

    def run_cmd(self, *args):
        out = StringIO()
        call_command("ai_cleanup", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_deletes_nothing_and_counts(self):
        out = self.run_cmd("--dry-run")
        self.assertIn("DRY RUN", out)
        self.assertIn("deleted chats (1 rows)", out)
        self.assertIn("idle chats over 365 days (1 rows)", out)
        self.assertEqual(AIConversation.objects.count(), 3)
        s = json.load(open(self.status))
        self.assertTrue(s["ok"] and s["dry_run"])

    def test_real_run_deletes_and_records(self):
        out = self.run_cmd()
        self.assertIn("Removed deleted chats (1 rows)", out)
        self.assertEqual(list(AIConversation.objects.values_list("cid", flat=True)), ["keep01"])
        s = json.load(open(self.status))
        self.assertEqual((s["ok"], s["dry_run"], s["deleted_chats"], s["idle_chats"]), (True, False, 1, 1))

    def test_days_option(self):
        self.run_cmd("--days", "500")
        self.assertEqual(AIConversation.objects.count(), 2)           # only the soft-deleted one went

    @override_settings(ADMINS=[("Admin", "admin@example.com")])
    def test_failure_records_alerts_and_exits_nonzero(self):
        with mock.patch.object(AIConversation.objects, "filter", side_effect=RuntimeError("db down")), \
                mock.patch("TaxBuddyApp.management.commands.ai_cleanup.mail_admins") as mail:
            with self.assertRaises(CommandError):
                self.run_cmd()
        self.assertTrue(mail.called)
        s = json.load(open(self.status))
        self.assertFalse(s["ok"])
        self.assertIn("db down", s["error"])

    def test_report_shows_missing_overdue_and_last_run(self):
        line = ai_report._cleanup_status()
        self.assertTrue(line["alert"])
        self.assertIn("NO RUN RECORDED", line["line"])
        self.run_cmd()
        line = ai_report._cleanup_status()
        self.assertFalse(line["alert"])
        self.assertIn("last run", line["line"])
        json.dump({"at": (timezone.now() - timedelta(days=20)).isoformat(), "ok": True, "dry_run": False},
                  open(self.status, "w"))
        self.assertIn("OVERDUE", ai_report._cleanup_status()["line"])
        self.assertIn("AI cleanup", ai_report.as_text(ai_report.build(7)))


class UploadDryRunTests(TestCase):
    def test_upload_cleanup_dry_run_keeps_files(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "a.bin")
        open(p, "w").write("x")
        old = time.time() - 7200
        os.utime(p, (old, old))
        with mock.patch.object(ai_attach, "UPLOAD_DIR", d):
            self.assertEqual(ai_attach.cleanup(dry_run=True), 1)
            self.assertTrue(os.path.exists(p))
            self.assertEqual(ai_attach.cleanup(), 1)
            self.assertFalse(os.path.exists(p))
