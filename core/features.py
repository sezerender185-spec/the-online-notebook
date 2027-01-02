"""İkinci aşama iş kuralları: işlem kaydı, bildirim, hatırlatma, dosya ve şablonlar."""
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from . import clientip, privacy, services
from .models import ActivityLog, Notification, Reminder

MAX_ATTACHMENT_SIZE = 5 * 1024 * 1024
MAX_ATTACHMENTS_PER_NOTE = 10
ALLOWED_EXTENSIONS = {
    "pdf", "png", "jpg", "jpeg", "gif", "webp", "txt", "md", "csv",
    "docx", "xlsx", "pptx", "zip",
}

# Her hesapta hazır gelen şablonlar (kullanıcının kendi şablonları veritabanındadır).
BUILTIN_TEMPLATES = {
    "ders": ("Ders notu", "<h2>Konu</h2><p><br></p><h2>Önemli noktalar</h2>"
             "<ol><li data-list=\"bullet\"><br></li></ol><h2>Sorular</h2><p><br></p>"),
    "toplanti": ("Toplantı notu", "<h2>Katılanlar</h2><p><br></p><h2>Gündem</h2>"
                 "<ol><li data-list=\"ordered\"><br></li></ol><h2>Kararlar</h2><p><br></p>"),
    "yapilacak": ("Yapılacaklar", "<ol><li data-list=\"unchecked\"><br></li>"
                  "<li data-list=\"unchecked\"><br></li></ol>"),
}


def log(request, action, detail="", user=None):
    """İşlem kaydı tutar."""
    if user is None and request is not None and request.user.is_authenticated:
        user = request.user
    ActivityLog.objects.create(
        user=user, action=action, detail=privacy.redact(detail)[:200],
        ip_address=privacy.mask_ip(clientip.client_ip(request)) if request is not None else None)


def notify(user, message, note=None):
    Notification.objects.create(user=user, message=message[:255], note=note)


def note_url(note, user):
    """Bildirimden nota giden adres."""
    url = "%s?note=%d" % (reverse("home"), note.pk)
    if note.notebook.user_id != user.id:
        url += "&view=shared"
    elif note.deleted_at is not None:
        url += "&view=trash"
    return url


def deliver_due_reminders(user=None):
    """Zamanı gelen hatırlatmaları bildirime (ve ayarlıysa e-postaya) çevirir."""
    due = Reminder.objects.filter(sent_at__isnull=True, remind_at__lte=timezone.now())
    if user is not None:
        due = due.filter(user=user)
    count = 0
    for reminder in due.select_related("note", "note__notebook", "user"):
        with transaction.atomic():
            # Aynı hatırlatma iki kez gönderilmesin diye önce işaretlenir.
            claimed = Reminder.objects.filter(pk=reminder.pk, sent_at__isnull=True).update(sent_at=timezone.now())
            note = reminder.note
            if not claimed or note.deleted_at is not None:
                continue
            if services.access_level(reminder.user, note) is None or not reminder.user.is_active:
                continue
            message = "Hatırlatma: “%s”" % note.display_title
            notify(reminder.user, message, note)
            count += 1
        if getattr(settings, "EMAIL_HOST_USER", ""):
            send_mail(message, "The Online Notebook hatırlatması.", None, [reminder.user.email], fail_silently=True)
    return count
