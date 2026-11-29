"""Tests for ai_attach.py (Phase 5 attachments).
    python manage.py test TaxBuddyApp.tests_ai_attach --settings=TaxBuddy.settings.local
"""
import json
import os
import shutil
import tempfile
import time

from django.test import SimpleTestCase

from . import ai_attach as A

PDF = b"%PDF-1.4\n3 0 obj<</Type /Page /Parent 2 0 R>>endobj\n4 0 obj<</Type /Page>>endobj\n2 0 obj<</Type /Pages>>endobj"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20


class KindTests(SimpleTestCase):
    def test_real_bytes_not_name(self):
        self.assertEqual(A._kind(PDF)[0], "pdf")
        self.assertEqual(A._kind(PNG), ("image", "image/png"))
        self.assertEqual(A._kind(b"\xff\xd8\xff\xe0rest"), ("image", "image/jpeg"))
        self.assertEqual(A._kind(b"MZ\x90\x00 renamed exe"), (None, None))

    def test_page_count(self):
        self.assertEqual(A._pages(PDF), 2)            # "/Type /Pages" is not counted

    def test_safe_name(self):
        self.assertEqual(A._safe_name("../../etc/passwd"), "passwd")
        self.assertNotIn("<", A._safe_name("<script>.pdf"))


class StoreTests(SimpleTestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.old = A.UPLOAD_DIR
        A.UPLOAD_DIR = self.dir

    def tearDown(self):
        A.UPLOAD_DIR = self.old
        shutil.rmtree(self.dir, ignore_errors=True)

    def put(self, aid, owner, t=None, cid=""):
        b, m = A._paths(aid)
        open(b, "wb").write(PDF)
        json.dump({"owner": owner, "name": "n.pdf", "kind": "pdf", "media": "application/pdf",
                   "size": len(PDF), "pages": 2, "cid": cid, "t": t or time.time()}, open(m, "w"))

    def test_only_owner_can_load(self):
        self.put("a" * 24, "owner1")
        self.assertIsNotNone(A._load("a" * 24, "owner1")[0])
        self.assertIsNone(A._load("a" * 24, "someone_else")[0])

    def test_bad_id_and_expiry(self):
        self.assertIsNone(A._load("../../x", "owner1")[0])
        self.put("b" * 24, "owner1", t=time.time() - A.TTL - 5)
        self.assertIsNone(A._load("b" * 24, "owner1")[0])

    def test_chat_uploads_follow_ups(self):
        self.put("c" * 24, "o", cid="chat1")
        self.put("d" * 24, "o", cid="chat2")
        self.assertEqual(A._chat_uploads("o", "chat1"), ["c" * 24])

    def test_cleanup_removes_old_files(self):
        self.put("e" * 24, "o")
        for f in os.listdir(self.dir):
            os.utime(os.path.join(self.dir, f), (time.time() - A.TTL - 10,) * 2)
        self.assertEqual(A.cleanup(), 2)
        self.assertEqual(os.listdir(self.dir), [])
