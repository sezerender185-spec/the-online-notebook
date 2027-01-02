import json
from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import get_random_string

from .models import ActivityLog, Note, Notebook, NoteShare, NoteVersion, User
from .sanitize import clean_html
from .textutil import normalize

PASSWORD = "T-" + get_random_string(16)  # her çalıştırmada yeni; koda parola yazılmaz


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.ada = User.objects.create_user("ada@example.com", "Ada Yılmaz", PASSWORD)
        self.can = User.objects.create_user("can@example.com", "Can Demir", PASSWORD)
        self.notebook = Notebook.objects.create(user=self.ada, name="Dersler")
        self.note = Note.objects.create(
            notebook=self.notebook, title="Alışveriş", content="<p>Süt ve ekmek</p>", updated_by=self.ada)

    def save_note(self, title, content, revision=None):
        self.note.refresh_from_db()
        payload = {"title": title, "content": content,
                   "revision": self.note.revision if revision is None else revision}
        return self.client.post(reverse("note_save", args=[self.note.pk]),
                                json.dumps(payload), content_type="application/json")

    def action(self, do, **extra):
        return self.client.post(reverse("note_action", args=[self.note.pk]), {"do": do, **extra})

    def listed(self, **params):
        return self.client.get(reverse("home"), params).context["notes"]


class AccountTests(Base):
    def test_register_creates_default_notebook_and_logs_in(self):
        response = self.client.post(reverse("register"), {
            "full_name": "Ece Kaya", "email": "Ece@Example.com",
            "password1": PASSWORD, "password2": PASSWORD, "consent": "on"})
        self.assertRedirects(response, reverse("home"))
        user = User.objects.get(email="ece@example.com")
        self.assertTrue(user.notebooks.filter(name="Notlarım").exists())
        self.assertNotEqual(user.password, PASSWORD)

    def test_duplicate_email_is_rejected(self):
        response = self.client.post(reverse("register"), {
            "full_name": "Başka Ada", "email": "ADA@example.com",
            "password1": PASSWORD, "password2": PASSWORD, "consent": "on"})
        self.assertContains(response, "zaten var")
        self.assertEqual(User.objects.count(), 2)

    def test_login_accepts_email_in_any_case(self):
        response = self.client.post(reverse("login"), {"username": "ADA@example.com", "password": PASSWORD})
        self.assertRedirects(response, reverse("home"))

    def test_login_is_blocked_after_repeated_failures(self):
        for _ in range(5):
            response = self.client.post(reverse("login"), {"username": "ada@example.com", "password": "yanlis"})
            self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse("login"), {"username": "ada@example.com", "password": PASSWORD})
        self.assertEqual(response.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_password_reset_sends_link(self):
        self.client.post(reverse("password_reset"), {"email": "ada@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/password/reset/", mail.outbox[0].body)

    def test_home_requires_login(self):
        response = self.client.get(reverse("home"))
        self.assertRedirects(response, reverse("login") + "?next=/")

    def test_account_pages_render(self):
        for name in ("login", "register", "password_reset", "password_reset_done", "password_reset_complete"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.client.force_login(self.ada)
        for name in ("profile", "password_change", "password_change_done"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_profile_theme_is_applied(self):
        self.client.force_login(self.ada)
        self.client.post(reverse("profile"), {"full_name": "Ada Y.", "theme": "dark"})
        self.assertContains(self.client.get(reverse("home")), 'data-theme="dark"')


class NoteTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ada)

    def test_every_view_and_editor_render(self):
        self.assertContains(self.client.get(reverse("home"), {"note": self.note.pk}), 'id="editor"')
        for view in ("all", "pinned", "shared", "archive", "trash"):
            self.assertEqual(self.client.get(reverse("home"), {"view": view}).status_code, 200, view)
        self.assertEqual(self.client.get(reverse("home"), {"notebook": self.notebook.pk}).status_code, 200)

    def test_create_note(self):
        response = self.client.post(reverse("note_create"), {"notebook": self.notebook.pk})
        note = Note.objects.exclude(pk=self.note.pk).get()
        self.assertRedirects(response, "%s?notebook=%d&note=%d" % (reverse("home"), self.notebook.pk, note.pk))

    def test_save_cleans_html(self):
        response = self.save_note("Liste", '<p onclick="x()">Çay<script>alert(1)</script></p>')
        self.assertEqual(response.status_code, 200)
        self.note.refresh_from_db()
        self.assertEqual(self.note.content, "<p>Çay</p>")
        self.assertEqual(response.json()["revision"], self.note.revision)

    def test_stale_revision_is_rejected(self):
        self.assertEqual(self.save_note("Bir", "<p>1</p>", revision=0).status_code, 200)
        self.assertEqual(self.save_note("İki", "<p>2</p>", revision=0).status_code, 409)
        self.note.refresh_from_db()
        self.assertEqual(self.note.title, "Bir")

    def test_invalid_save_request(self):
        response = self.client.post(reverse("note_save", args=[self.note.pk]), "x", content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_turkish_search(self):
        for query in ("alisveris", "ALIŞVERİŞ", "süt", "SUT ekmek"):
            self.assertEqual(self.listed(q=query), [self.note], query)
        self.assertEqual(self.listed(q="peynir"), [])

    def test_date_filter(self):
        today = timezone.localdate()
        self.assertEqual(self.listed(**{"from": today.isoformat()}), [self.note])
        self.assertEqual(self.listed(**{"from": (today + timedelta(days=1)).isoformat()}), [])
        self.assertEqual(self.listed(**{"from": "2026-13-45"}), [self.note])

    def test_pin_archive_trash_restore_and_purge(self):
        self.action("pin")
        self.assertEqual(self.listed(view="pinned"), [self.note])
        self.action("archive")
        self.assertEqual(self.listed(), [])
        self.assertEqual(self.listed(view="archive"), [self.note])
        self.action("unarchive")
        self.assertEqual(self.action("purge").status_code, 400)
        self.action("trash")
        self.assertEqual(self.listed(view="trash"), [self.note])
        self.assertEqual(self.save_note("x", "<p>x</p>").status_code, 409)
        self.action("restore")
        self.assertEqual(self.listed(), [self.note])
        self.action("trash")
        self.action("purge")
        self.assertFalse(Note.objects.filter(pk=self.note.pk).exists())

    def test_tags_and_tag_filter(self):
        self.action("tags", tags="Ders, ders, #Proje")
        self.assertEqual(sorted(tag.name for tag in self.note.tags.all()), ["Ders", "Proje"])
        tag = self.ada.tags.get(name="Proje")
        self.assertEqual(self.listed(tag=tag.pk), [self.note])
        self.action("tags", tags="")
        self.assertEqual(self.note.tags.count(), 0)

    def test_external_next_address_is_ignored(self):
        response = self.action("pin", next="https://example.org/")
        self.assertEqual(response.url, "%s?note=%d" % (reverse("home"), self.note.pk))

    def test_deleting_notebook_moves_notes_to_trash(self):
        self.client.post(reverse("notebook_delete", args=[self.notebook.pk]))
        self.note.refresh_from_db()
        self.assertIsNotNone(self.note.deleted_at)
        self.assertEqual(self.note.notebook.name, "Genel")

    def test_notebook_names_are_unique_per_user(self):
        self.client.post(reverse("notebook_create"), {"name": "dersler", "color": "red"})
        self.assertEqual(self.ada.notebooks.count(), 1)


class VersionTests(Base):
    def test_change_keeps_previous_version_and_restore(self):
        self.client.force_login(self.ada)
        self.save_note("Alışveriş", "<p>Yeni liste</p>")
        version = NoteVersion.objects.get(note=self.note)
        self.assertEqual(version.content, "<p>Süt ve ekmek</p>")
        self.save_note("Alışveriş", "<p>Biraz daha</p>")
        self.assertEqual(NoteVersion.objects.count(), 1)  # kısa aralıkta tek sürüm
        self.assertContains(self.client.get(reverse("note_versions", args=[self.note.pk])), "Süt ve ekmek")
        self.client.post(reverse("version_restore", args=[self.note.pk, version.pk]))
        self.note.refresh_from_db()
        self.assertEqual(self.note.content, "<p>Süt ve ekmek</p>")
        self.assertEqual(NoteVersion.objects.count(), 2)

    def test_old_change_creates_new_version(self):
        self.client.force_login(self.ada)
        self.save_note("A", "<p>1</p>")
        NoteVersion.objects.update(saved_at=timezone.now() - timedelta(minutes=10))
        self.save_note("A", "<p>2</p>")
        self.assertEqual(NoteVersion.objects.count(), 2)


class SharingTests(Base):
    def share(self, permission):
        self.client.force_login(self.ada)
        self.client.post(reverse("note_share", args=[self.note.pk]),
                         {"email": "CAN@example.com", "permission": permission})

    def open_as_can(self):
        self.client.force_login(self.can)
        return self.client.get(reverse("home"), {"view": "shared", "note": self.note.pk})

    def test_stranger_cannot_see_or_change(self):
        self.client.force_login(self.can)
        self.assertEqual(self.client.get(reverse("home"), {"note": self.note.pk}).status_code, 404)
        self.assertEqual(self.save_note("x", "<p>x</p>").status_code, 404)
        self.assertEqual(self.action("trash").status_code, 404)
        self.assertEqual(self.client.get(reverse("note_versions", args=[self.note.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("notebook_delete", args=[self.notebook.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("home"), {"notebook": self.notebook.pk}).status_code, 404)

    def test_viewer_can_only_read(self):
        self.share("view")
        response = self.open_as_can()
        self.assertContains(response, 'data-readonly="1"')
        self.assertNotContains(response, "Çöpe at")
        self.assertEqual(self.save_note("x", "<p>x</p>").status_code, 403)
        self.assertEqual(self.client.get(reverse("note_versions", args=[self.note.pk])).status_code, 403)

    def test_editor_can_edit_but_not_delete_or_share(self):
        self.share("edit")
        self.assertContains(self.open_as_can(), 'data-readonly="0"')
        self.assertEqual(self.save_note("Ortak", "<p>Can ekledi</p>").status_code, 200)
        self.assertEqual(self.action("trash").status_code, 403)
        response = self.client.post(reverse("note_share", args=[self.note.pk]),
                                    {"email": "can@example.com", "permission": "edit"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(NoteVersion.objects.get().editor, self.ada)

    def test_trash_and_revoke_remove_access(self):
        self.share("view")
        share = NoteShare.objects.get()
        self.action("trash")
        self.assertEqual(self.open_as_can().status_code, 404)
        self.client.force_login(self.ada)
        self.action("restore")
        self.assertEqual(self.open_as_can().status_code, 200)
        self.client.force_login(self.ada)
        self.client.post(reverse("note_unshare", args=[self.note.pk, share.pk]))
        self.assertEqual(self.open_as_can().status_code, 404)


class TextTests(SimpleTestCase):
    def test_sanitizer_removes_dangerous_markup(self):
        dirty = ('<a href="javascript:alert(1)">kötü</a><img src=x onerror=alert(1)>'
                 '<iframe src="https://example.com">x</iframe><p style="color:red">metin</p>')
        self.assertEqual(clean_html(dirty),
                         '<a rel="noopener noreferrer nofollow" target="_blank">kötü</a><p>metin</p>')

    def test_sanitizer_keeps_editor_markup_and_escapes_text(self):
        html = ('<ol><li data-list="bullet" class="ql-indent-1">a &lt;b&gt;</li></ol>'
                '<a href="https://example.com">x</a>')
        self.assertEqual(clean_html(html), (
            '<ol><li data-list="bullet" class="ql-indent-1">a &lt;b&gt;</li></ol>'
            '<a href="https://example.com" rel="noopener noreferrer nofollow" target="_blank">x</a>'))

    def test_sanitizer_closes_open_tags(self):
        self.assertEqual(clean_html("<p><strong>a"), "<p><strong>a</strong></p>")

    def test_turkish_normalize(self):
        self.assertEqual(normalize("IŞIK İzmir Çağrı"), "isik izmir cagri")

@override_settings(CLIENT_IP_HEADER="HTTP_CF_CONNECTING_IP")
class ClientAddressTests(Base):
    def login(self, password, **meta):
        return self.client.post(reverse("login"), {"username": "ada@example.com", "password": password}, **meta)

    def test_login_block_is_per_visitor_behind_tunnel(self):
        stranger = {"REMOTE_ADDR": "", "HTTP_CF_CONNECTING_IP": "203.0.113.5"}
        owner = {"REMOTE_ADDR": "", "HTTP_CF_CONNECTING_IP": "198.51.100.7"}
        for _ in range(5):
            self.login("yanlis", **stranger)
        self.assertEqual(self.login(PASSWORD, **stranger).status_code, 429)
        self.assertRedirects(self.login(PASSWORD, **owner), reverse("home"))
        self.assertTrue(ActivityLog.objects.filter(ip_address="203.0.113.0").exists())

    def test_forged_address_header_is_ignored_on_tcp(self):
        for number in range(5):
            self.login("yanlis", HTTP_CF_CONNECTING_IP="203.0.113.%d" % number)
        self.assertEqual(self.login(PASSWORD, HTTP_CF_CONNECTING_IP="203.0.113.99").status_code, 429)
