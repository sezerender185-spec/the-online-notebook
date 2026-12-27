"""Ek özelliklerin testleri."""
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from .export import html_to_markdown
from .models import (ActivityLog, Attachment, ChecklistItem, Comment, Note, Notification, NoteShare, Reminder,
                     Template, User)
from .tests import PASSWORD, Base


class ExtraBase(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ada)

    def share(self, permission):
        NoteShare.objects.create(note=self.note, user=self.can, permission=permission)

    def post(self, name, *args, **data):
        return self.client.post(reverse(name, args=args), data)

    def upload(self, name="odev.pdf", content=b"%PDF-1.4 deneme"):
        return self.post("attachment_add", self.note.pk, file=SimpleUploadedFile(name, content))


class AttachmentTests(ExtraBase):
    def test_upload_and_download_returns_same_bytes(self):
        self.upload()
        item = Attachment.objects.get()
        response = self.client.get(reverse("attachment_download", args=[self.note.pk, item.pk]))
        self.assertEqual(response.content, b"%PDF-1.4 deneme")
        self.assertTrue(response["Content-Disposition"].startswith("attachment"))
        self.assertEqual(response["Content-Type"], "application/octet-stream")

    def test_dangerous_type_and_large_file_are_rejected(self):
        self.upload("zarar.html", b"<script>alert(1)</script>")
        self.upload("buyuk.pdf", b"x" * (5 * 1024 * 1024 + 1))
        self.assertFalse(Attachment.objects.exists())

    def test_viewer_can_download_but_not_upload_or_delete(self):
        self.upload()
        item = Attachment.objects.get()
        self.share(NoteShare.VIEW)
        self.client.force_login(self.can)
        self.assertEqual(self.client.get(reverse("attachment_download", args=[self.note.pk, item.pk])).status_code, 200)
        self.assertEqual(self.upload("x.txt", b"x").status_code, 403)
        self.assertEqual(self.post("attachment_delete", self.note.pk, item.pk).status_code, 403)

    def test_stranger_cannot_download(self):
        self.upload()
        item = Attachment.objects.get()
        self.client.force_login(self.can)
        self.assertEqual(self.client.get(reverse("attachment_download", args=[self.note.pk, item.pk])).status_code, 404)


class ChecklistTests(ExtraBase):
    def test_add_toggle_delete(self):
        self.post("checklist_add", self.note.pk, text="Rapor yaz", due_date="2027-01-10")
        item = ChecklistItem.objects.get()
        self.assertEqual(item.due_date.isoformat(), "2027-01-10")
        self.post("checklist_update", self.note.pk, item.pk, do="done")
        item.refresh_from_db()
        self.assertTrue(item.is_done)
        self.post("checklist_update", self.note.pk, item.pk, do="delete")
        self.assertFalse(ChecklistItem.objects.exists())

    def test_viewer_cannot_change(self):
        self.share(NoteShare.VIEW)
        self.client.force_login(self.can)
        self.assertEqual(self.post("checklist_add", self.note.pk, text="x").status_code, 403)


class ReminderTests(ExtraBase):
    def test_past_time_is_rejected(self):
        past = timezone.localtime(timezone.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        self.post("reminder_add", self.note.pk, remind_at=past)
        self.assertFalse(Reminder.objects.exists())

    def test_due_reminder_becomes_one_notification(self):
        later = timezone.localtime(timezone.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        self.post("reminder_add", self.note.pk, remind_at=later)
        self.assertEqual(self.client.get(reverse("notification_count")).json(), {"unread": 0})
        Reminder.objects.update(remind_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.client.get(reverse("notification_count")).json(), {"unread": 1})
        self.assertEqual(self.client.get(reverse("notification_count")).json(), {"unread": 1})

    def test_no_reminder_after_access_is_removed(self):
        self.share(NoteShare.VIEW)
        Reminder.objects.create(note=self.note, user=self.can, remind_at=timezone.now())
        NoteShare.objects.all().delete()
        self.client.force_login(self.can)
        self.client.get(reverse("home"))
        self.assertFalse(Notification.objects.exists())


class CommentTests(ExtraBase):
    def test_share_and_comment_notify_the_other_person(self):
        self.post("note_share", self.note.pk, email="can@example.com", permission="view")
        self.assertEqual(Notification.objects.filter(user=self.can).count(), 1)
        self.client.force_login(self.can)
        self.post("comment_add", self.note.pk, body="Eline sağlık")
        self.assertEqual(Notification.objects.filter(user=self.ada).count(), 1)
        self.assertContains(self.client.get(reverse("home"), {"note": self.note.pk, "view": "shared"}),
                            "Eline sağlık")

    def test_stranger_cannot_comment(self):
        self.client.force_login(self.can)
        self.assertEqual(self.post("comment_add", self.note.pk, body="x").status_code, 404)

    def test_only_author_or_owner_can_delete(self):
        self.share(NoteShare.VIEW)
        own = Comment.objects.create(note=self.note, user=self.ada, body="sahip")
        self.client.force_login(self.can)
        self.assertEqual(self.post("comment_delete", self.note.pk, own.pk).status_code, 403)
        mine = Comment.objects.create(note=self.note, user=self.can, body="benim")
        self.client.force_login(self.ada)
        self.post("comment_delete", self.note.pk, mine.pk)
        self.assertFalse(Comment.objects.filter(pk=mine.pk).exists())


class TemplateTests(ExtraBase):
    def test_builtin_template_creates_note(self):
        self.post("template_use", template="toplanti")
        note = Note.objects.latest("pk")
        self.assertEqual(note.title, "Toplantı notu")
        self.assertIn("Gündem", note.content)

    def test_own_template_is_private(self):
        self.post("template_save", self.note.pk)
        item = Template.objects.get()
        self.client.force_login(self.can)
        self.assertEqual(self.post("template_use", template=str(item.pk)).status_code, 404)
        self.assertEqual(self.post("template_delete", item.pk).status_code, 404)


class ExportTests(ExtraBase):
    def export(self, fmt):
        return self.client.get(reverse("note_export", args=[self.note.pk, fmt]))

    def test_text_markdown_and_print(self):
        ChecklistItem.objects.create(note=self.note, text="Market", is_done=True)
        self.assertIn("Süt ve ekmek", self.export("txt").content.decode("utf-8"))
        markdown = self.export("md").content.decode("utf-8")
        self.assertIn("# Alışveriş", markdown)
        self.assertIn("- [x] Market", markdown)
        self.assertContains(self.export("pdf"), "PDF olarak kaydet")
        self.assertEqual(self.export("exe").status_code, 400)

    def test_markdown_formatting(self):
        html = ('<h2>Konu</h2><p><strong>kalın</strong> ve <a href="https://x.test">bağ</a></p>'
                '<ol><li data-list="ordered">bir</li><li data-list="ordered">iki</li></ol>'
                '<ol><li data-list="unchecked">yap</li></ol>')
        self.assertEqual(html_to_markdown(html),
                         "## Konu\n\n**kalın** ve [bağ](https://x.test)\n\n1. bir\n2. iki\n\n- [ ] yap")

    def test_stranger_cannot_export(self):
        self.client.force_login(self.can)
        self.assertEqual(self.export("txt").status_code, 404)


class AdminTests(ExtraBase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser("yonetim@example.com", "Yönetici", PASSWORD)
        self.client.force_login(self.admin)

    def test_suspend_blocks_login_and_is_logged(self):
        self.client.post(reverse("admin:core_user_changelist"),
                         {"action": "suspend", "_selected_action": [self.can.pk]})
        self.can.refresh_from_db()
        self.assertFalse(self.can.is_active)
        self.assertTrue(ActivityLog.objects.filter(action="hesap askıya alındı").exists())
        self.client.logout()
        self.assertFalse(self.client.login(username="can@example.com", password=PASSWORD))

    def test_logs_are_visible_and_contain_no_note_text(self):
        self.assertEqual(self.client.get(reverse("admin:core_activitylog_changelist")).status_code, 200)
        self.client.force_login(self.ada)
        self.post("note_share", self.note.pk, email="can@example.com", permission="view")
        self.assertTrue(ActivityLog.objects.filter(action="not paylaşıldı").exists())
        self.assertFalse(ActivityLog.objects.filter(detail__contains="Alışveriş").exists())

    def test_normal_user_cannot_open_admin(self):
        self.client.force_login(self.ada)
        self.assertEqual(self.client.get(reverse("admin:core_activitylog_changelist")).status_code, 302)
