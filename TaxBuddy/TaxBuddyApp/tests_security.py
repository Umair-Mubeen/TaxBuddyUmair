"""Batch 1 security tests: secrets from env, AI hashing salts, staff-only admin.

    python manage.py test TaxBuddyApp.tests_security --settings=TaxBuddy.settings.local
"""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from . import ai_guard

PROJECT = Path(__file__).resolve().parent.parent          # .../TaxBuddy
SETTINGS_DIR = PROJECT / "TaxBuddy" / "settings"


def _load_production(env):
    """Import settings.production in a clean subprocess with only `env` set."""
    code = ("import TaxBuddy.settings.production as p;"
            "print(p.SECRET_KEY == 'k'*50, p.DATABASES['default']['PASSWORD'] == 'dbpw',"
            " p.SESSION_COOKIE_SECURE, p.CSRF_COOKIE_SECURE, p.DEBUG)")
    clean = {k: v for k, v in os.environ.items()
             if k not in ("DJANGO_SECRET_KEY", "DB_PASSWORD")}
    clean.update(env)
    clean["PYTHONPATH"] = str(PROJECT)


    return subprocess.run([sys.executable, "-c", code], cwd=str(PROJECT),
                          env=clean, capture_output=True, text=True, timeout=60)


class SettingsSecretsTests(SimpleTestCase):
    def test_no_hardcoded_secrets_in_settings(self):
        bad = []
        for f in SETTINGS_DIR.glob("*.py"):
            text = f.read_text(encoding="utf-8")
            if re.search(r"^SECRET_KEY\s*=\s*['\"][^'\"]{20,}['\"]", text, re.M):
                bad.append(f"{f.name}: SECRET_KEY literal")
            if re.search(r"['\"]PASSWORD['\"]\s*:\s*['\"][^'\"]+['\"]", text):
                bad.append(f"{f.name}: DB PASSWORD literal")
        self.assertEqual(bad, [])

    def test_legacy_settings_module_removed(self):
        self.assertFalse((PROJECT / "TaxBuddy" / "settings.py").exists())

    def test_production_refuses_to_start_without_secrets(self):
        if (SETTINGS_DIR.parent / ".env").exists():
            self.skipTest("a real .env exists here; it would supply the values")
        r = _load_production({})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY is missing", r.stderr)

    def test_production_reads_env_and_secures_cookies(self):
        if (SETTINGS_DIR.parent / ".env").exists():
            self.skipTest("a real .env exists here; it would override the test values")
        r = _load_production({"DJANGO_SECRET_KEY": "k" * 50, "DB_PASSWORD": "dbpw"})
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertEqual(r.stdout.split(), ["True", "True", "True", "True", "False"])


class AIHashSaltTests(SimpleTestCase):
    def _old(self, value):
        from django.conf import settings
        salt = settings.SECRET_KEY[:16]
        return hashlib.sha256((salt + value).encode()).hexdigest()[:24]

    @override_settings(AI_OWNER_SALT="", AI_IP_SALT="")
    def test_unset_salts_keep_old_hashes(self):
        for kind in ("", "owner", "ip"):
            self.assertEqual(ai_guard._hash("uid:abc", kind), self._old("uid:abc"))

    @override_settings(AI_OWNER_SALT="owner-salt-123456", AI_IP_SALT="")
    def test_owner_salt_survives_secret_key_rotation(self):
        before_owner = ai_guard._hash("uid:abc", "owner")
        before_general = ai_guard._hash("uid:abc")
        with override_settings(SECRET_KEY="a-completely-new-secret-key-" + "x" * 30):
            self.assertEqual(ai_guard._hash("uid:abc", "owner"), before_owner)
            self.assertNotEqual(ai_guard._hash("uid:abc"), before_general)

    @override_settings(AI_OWNER_SALT="", AI_IP_SALT="ip-salt-abcdef123456")
    def test_ip_salt_only_affects_ip_hashes(self):
        self.assertNotEqual(ai_guard._hash("1.2.3.4", "ip"), self._old("1.2.3.4"))
        self.assertEqual(ai_guard._hash("1.2.3.4", "owner"), self._old("1.2.3.4"))
        self.assertEqual(ai_guard._hash("1.2.3.4"), self._old("1.2.3.4"))


class StaffOnlyAdminTests(TestCase):
    PAGES = ["manage_sros", "add_sro", "manage_glossary", "add_glossary"]

    def setUp(self):
        self.user = User.objects.create_user("plain", password="pw-12345-x")
        self.staff = User.objects.create_user("staff", password="pw-12345-x", is_staff=True)

    def test_anonymous_redirected_to_login(self):
        for name in self.PAGES:
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)

    def test_logged_in_non_staff_forbidden(self):
        self.client.force_login(self.user)
        for name in self.PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_non_staff_cannot_delete(self):
        from .models import GlossaryTerm
        term = GlossaryTerm.objects.create(term="Test term", short_meaning="x")
        self.client.force_login(self.user)
        r = self.client.get(reverse("delete_glossary", args=[term.pk]))
        self.assertEqual(r.status_code, 403)
        self.assertTrue(GlossaryTerm.objects.filter(pk=term.pk).exists())

    def test_staff_allowed(self):
        self.client.force_login(self.staff)
        for name in self.PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
