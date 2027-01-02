"""Veritabanı tabloları: users, notebooks, notes, tags, note_tags, note_shares, note_versions."""
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone

from .textutil import html_to_text, normalize


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, full_name, password=None, **extra):
        if not email:
            raise ValueError("E-posta zorunludur.")
        user = self.model(email=email.strip().lower(), full_name=full_name, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, full_name, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self.create_user(email, full_name, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    THEMES = [("system", "Sistem"), ("light", "Açık"), ("dark", "Koyu")]

    email = models.EmailField("e-posta", unique=True)
    full_name = models.CharField("ad soyad", max_length=120)
    theme = models.CharField("tema", max_length=10, choices=THEMES, default="system")
    is_active = models.BooleanField("etkin", default=True)
    is_staff = models.BooleanField("yönetici", default=False)
    created_at = models.DateTimeField("kayıt tarihi", default=timezone.now)
    consent_at = models.DateTimeField("gizlilik onayı", null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        db_table = "users"
        verbose_name = "kullanıcı"
        verbose_name_plural = "kullanıcılar"

    def __str__(self):
        return self.email


class Notebook(models.Model):
    COLORS = [
        ("blue", "Mavi"), ("green", "Yeşil"), ("amber", "Sarı"),
        ("red", "Kırmızı"), ("violet", "Mor"), ("slate", "Gri"),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notebooks")
    name = models.CharField("defter adı", max_length=80)
    color = models.CharField("renk", max_length=10, choices=COLORS, default="blue")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "notebooks"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="unique_notebook_per_user")]

    def __str__(self):
        return self.name


class Tag(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tags")
    name = models.CharField("etiket", max_length=40)

    class Meta:
        db_table = "tags"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="unique_tag_per_user")]

    def __str__(self):
        return self.name


class Note(models.Model):
    notebook = models.ForeignKey(Notebook, on_delete=models.CASCADE, related_name="notes")
    title = models.CharField("başlık", max_length=200, blank=True)
    content = models.TextField("içerik", blank=True)  # temizlenmiş HTML
    search_text = models.TextField(blank=True, editable=False)
    is_pinned = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)  # doluysa not çöp kutusundadır
    revision = models.PositiveIntegerField(default=0)  # eş zamanlı yazmaları yakalamak için
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)
    tags = models.ManyToManyField(Tag, through="NoteTag", related_name="notes", blank=True)

    class Meta:
        db_table = "notes"

    def __str__(self):
        return self.display_title

    def save(self, *args, **kwargs):
        self.search_text = normalize("%s\n%s" % (self.title, html_to_text(self.content)))
        fields = kwargs.get("update_fields")
        if fields is not None and {"title", "content"} & set(fields):
            kwargs["update_fields"] = list(set(fields) | {"search_text"})
        super().save(*args, **kwargs)

    @property
    def display_title(self):
        if self.title:
            return self.title
        lines = html_to_text(self.content).splitlines()
        return (lines[0].strip()[:60] if lines else "") or "Adsız not"

    @property
    def snippet(self):
        text = html_to_text(self.content)
        if not self.title:
            text = "\n".join(text.splitlines()[1:])
        return " ".join(text.split())[:120] or "Boş not"


class NoteTag(models.Model):
    note = models.ForeignKey(Note, on_delete=models.CASCADE)
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)

    class Meta:
        db_table = "note_tags"
        constraints = [models.UniqueConstraint(fields=["note", "tag"], name="unique_note_tag")]


class NoteShare(models.Model):
    VIEW = "view"
    EDIT = "edit"
    PERMISSIONS = [(VIEW, "Görüntüleyebilir"), (EDIT, "Düzenleyebilir")]

    note = models.ForeignKey(Note, on_delete=models.CASCADE, related_name="shares")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_shares")
    permission = models.CharField("yetki", max_length=4, choices=PERMISSIONS, default=VIEW)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "note_shares"
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["note", "user"], name="unique_note_share")]


class NoteVersion(models.Model):
    note = models.ForeignKey(Note, on_delete=models.CASCADE, related_name="versions")
    editor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    title = models.CharField(max_length=200, blank=True)
    content = models.TextField(blank=True)
    saved_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "note_versions"
        ordering = ["-saved_at", "-id"]


# ---------- ikinci aşama tabloları ----------

class Attachment(models.Model):
    """Nota eklenen dosya. Ücretsiz sunucularda disk kalıcı olmadığı için veritabanında durur."""

    note = models.ForeignKey(Note, on_delete=models.CASCADE, related_name="attachments")
    uploaded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    filename = models.CharField(max_length=120)
    size = models.PositiveIntegerField()
    data = models.BinaryField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "attachments"
        ordering = ["created_at", "id"]


class ChecklistItem(models.Model):
    note = models.ForeignKey(Note, on_delete=models.CASCADE, related_name="checklist_items")
    text = models.CharField("madde", max_length=200)
    due_date = models.DateField("son tarih", null=True, blank=True)
    is_done = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "checklist_items"
        ordering = ["created_at", "id"]


class Reminder(models.Model):
    note = models.ForeignKey(Note, on_delete=models.CASCADE, related_name="reminders")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reminders")
    remind_at = models.DateTimeField("zaman")
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "reminders"
        ordering = ["remind_at", "id"]


class Comment(models.Model):
    note = models.ForeignKey(Note, on_delete=models.CASCADE, related_name="comments")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="comments")
    body = models.TextField("yorum", max_length=2000)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "comments"
        ordering = ["created_at", "id"]


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    note = models.ForeignKey(Note, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "notifications"
        ordering = ["-created_at", "-id"]


class Template(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="templates")
    name = models.CharField("şablon adı", max_length=80)
    content = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "templates"
        ordering = ["name", "id"]


class ActivityLog(models.Model):
    """Hassas işlemlerin kaydı. Not başlığı ya da içeriği burada tutulmaz."""

    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                             verbose_name="kullanıcı")
    action = models.CharField("işlem", max_length=60)
    detail = models.CharField("ayrıntı", max_length=200, blank=True)
    ip_address = models.GenericIPAddressField("IP", null=True, blank=True)
    created_at = models.DateTimeField("zaman", default=timezone.now)

    class Meta:
        db_table = "activity_logs"
        ordering = ["-created_at", "-id"]
        verbose_name = "işlem kaydı"
        verbose_name_plural = "işlem kayıtları"
