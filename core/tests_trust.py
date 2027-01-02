"""Güvenlik, güvenli çalışma (safety) ve gizlilik testleri."""
import json
import logging
from unittest import mock

from django.contrib.auth.hashers import make_password
from django.db import OperationalError
from django.test import Client, SimpleTestCase
from django.urls import reverse

from . import privacy
from .models import ActivityLog, Note, Notebook, NoteVersion, User
from .tests import PASSWORD, Base


class PasswordHashTests(Base):
    def test_new_passwords_use_argon2id(self):
        self.assertTrue(self.ada.password.startswith("argon2$argon2id$"))

    def test_old_pbkdf2_password_is_upgraded_at_login(self):
        User.objects.filter(pk=self.ada.pk).update(password=make_password(PASSWORD, hasher="pbkdf2_sha256"))
        self.client.post(reverse("login"), {"username": "ada@example.com", "password": PASSWORD})
        self.ada.refresh_from_db()
        self.assertTrue(self.ada.password.startswith("argon2$argon2id$"))


class InjectionTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ada)

    def test_sql_injection_in_search_returns_nothing(self):
        self.assertEqual(self.listed(q="' OR '1'='1"), [])
        self.assertEqual(Note.objects.count(), 1)

    def test_script_in_saved_note_is_escaped_or_removed(self):
        self.save_note("x", "<p>&lt;script&gt;alert(1)&lt;/script&gt;</p><script>alert(2)</script>")
        self.note.refresh_from_db()
        self.assertNotIn("<script", self.note.content)
        self.assertNotIn("alert(2)", self.note.content)
        self.assertIn("&lt;script&gt;", self.note.content)


class GracefulDegradationTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ada)

    def test_failed_write_is_rolled_back(self):
        """Eski sürüm yazıldıktan sonra hata olursa o sürüm de geri alınır."""
        with mock.patch("core.services._write", side_effect=OperationalError("disk")), \
                self.assertLogs("core.errors", level="ERROR"):
            response = self.save_note("Yeni başlık", "<p>yeni</p>")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(NoteVersion.objects.count(), 0)
        self.note.refresh_from_db()
        self.assertEqual((self.note.title, self.note.revision), ("Alışveriş", 0))

    def test_database_outage_shows_friendly_page_without_details(self):
        broken = OperationalError("connection to server at 127.0.0.1 failed")
        with mock.patch("core.views._own", side_effect=broken), self.assertLogs("core.errors", level="ERROR"):
            response = self.client.get(reverse("home"))
        self.assertContains(response, "kullanılamıyor", status_code=503)
        self.assertNotContains(response, "127.0.0.1", status_code=503)
        self.assertNotContains(response, "Traceback", status_code=503)

    def test_database_outage_answers_editor_with_json(self):
        with mock.patch("core.services.get_note", side_effect=OperationalError("down")), \
                self.assertLogs("core.errors", level="ERROR"):
            response = self.save_note("a", "<p>b</p>")
        self.assertEqual(response.status_code, 503)
        self.assertIn("ref", response.json())

    def test_stale_form_gets_friendly_csrf_page(self):
        client = Client(enforce_csrf_checks=True)
        with self.assertLogs("core.errors", level="WARNING"):
            response = client.post(reverse("login"), {"username": "ada@example.com", "password": PASSWORD})
        self.assertContains(response, "Sayfa eskimiş", status_code=403)


class MaskingTests(Base):
    def test_failed_login_log_hides_email_and_address(self):
        self.client.post(reverse("login"), {"username": "ada@example.com", "password": "yanlis"},
                         REMOTE_ADDR="203.0.113.57")
        entry = ActivityLog.objects.get(action="hatalı giriş")
        self.assertEqual((entry.detail, entry.ip_address), ("a***@example.com", "203.0.113.0"))


class PrivacyHelperTests(SimpleTestCase):
    def test_masks(self):
        self.assertEqual(privacy.mask_ip("2001:db8:1:2::9"), "2001:db8:1::")
        self.assertIsNone(privacy.mask_ip("yanlis"))
        self.assertEqual(privacy.redact("can@example.com 10.1.2.3"), "c***@example.com 10.1.2.0")

    def test_log_formatter_redacts_traceback(self):
        try:
            raise ValueError("kullanıcı can@example.com")
        except ValueError:
            import sys
            record = logging.LogRecord("x", logging.ERROR, "", 0, "hata", None, sys.exc_info())
        text = privacy.RedactingFormatter().format(record)
        self.assertNotIn("can@example.com", text)


class ConsentAndDeletionTests(Base):
    def register(self, **extra):
        return self.client.post(reverse("register"), {
            "full_name": "Ece Kaya", "email": "ece@example.com",
            "password1": PASSWORD, "password2": PASSWORD, **extra})

    def test_register_requires_consent(self):
        self.assertContains(self.register(), "gizlilik onayı gerekli")
        self.assertFalse(User.objects.filter(email="ece@example.com").exists())

    def test_consent_time_is_stored(self):
        self.register(consent="on")
        self.assertIsNotNone(User.objects.get(email="ece@example.com").consent_at)

    def test_privacy_page_is_public(self):
        self.assertContains(self.client.get(reverse("privacy")), "Hangi veriler saklanır")

    def test_account_deletion_removes_own_data_only(self):
        other = Notebook.objects.create(user=self.can, name="Can defteri")
        Note.objects.create(notebook=other, title="kalacak", updated_by=self.can)
        self.client.force_login(self.ada)
        response = self.client.post(reverse("account_delete"), {"password": PASSWORD})
        self.assertRedirects(response, reverse("login"))
        self.assertFalse(User.objects.filter(email="ada@example.com").exists())
        self.assertEqual([note.title for note in Note.objects.all()], ["kalacak"])
        self.assertTrue(ActivityLog.objects.filter(action="hesap silindi", user=None).exists())

    def test_wrong_password_keeps_account(self):
        self.client.force_login(self.ada)
        response = self.client.post(reverse("account_delete"), {"password": "yanlis"})
        self.assertContains(response, "Parola hatalı")
        self.assertTrue(User.objects.filter(email="ada@example.com").exists())
