"""Ek özellikler: dosya, kontrol listesi, hatırlatma, yorum, bildirim, şablon, dışa aktarma."""
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.utils.safestring import mark_safe
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_POST

from . import export, features, services
from .forms import ChecklistForm, CommentForm, ReminderForm
from .models import (Attachment, ChecklistItem, Comment, Note, Notebook, Notification, NoteShare, Reminder,
                     Template, User)
from .sanitize import clean_html
from .views import EDITORS, _back, _form_errors, _home_url


def _live_note(request, pk, allowed=(services.OWNER, "edit", "view")):
    """Erişilebilen ve çöpte olmayan not."""
    note, level = services.get_note(request.user, pk, allowed=allowed)
    if note.deleted_at is not None:
        raise Http404("Çöpteki notta bu işlem yapılamaz.")
    return note, level


# ---------- dosya ekleri ----------

@login_required
@require_POST
def attachment_add(request, pk):
    note, _ = _live_note(request, pk, EDITORS)
    upload = request.FILES.get("file")
    if upload is None:
        messages.error(request, "Önce bir dosya seç.")
        return _back(request, note)
    stem, extension = os.path.splitext(get_valid_filename(os.path.basename(upload.name)) or "dosya")
    if extension.lower().lstrip(".") not in features.ALLOWED_EXTENSIONS:
        messages.error(request, "Bu dosya türü yüklenemez.")
    elif upload.size > features.MAX_ATTACHMENT_SIZE:
        messages.error(request, "Dosya en fazla 5 MB olabilir.")
    elif note.attachments.count() >= features.MAX_ATTACHMENTS_PER_NOTE:
        messages.error(request, "Bir nota en fazla 10 dosya eklenebilir.")
    else:
        name = stem[:120 - len(extension)] + extension
        Attachment.objects.create(note=note, uploaded_by=request.user, filename=name,
                                  size=upload.size, data=upload.read())
        features.log(request, "dosya eklendi", "not #%d" % note.pk)
        messages.success(request, "Dosya eklendi.")
    return _back(request, note)


@login_required
def attachment_download(request, pk, item_id):
    note, _ = services.get_note(request.user, pk)
    item = get_object_or_404(Attachment, pk=item_id, note=note)
    # Her dosya "indirme" olarak verilir; tarayıcıda çalıştırılmaz.
    response = HttpResponse(bytes(item.data), content_type="application/octet-stream")
    response["Content-Disposition"] = content_disposition_header(True, item.filename)
    return response


@login_required
@require_POST
def attachment_delete(request, pk, item_id):
    note, _ = _live_note(request, pk, EDITORS)
    get_object_or_404(Attachment.objects.defer("data"), pk=item_id, note=note).delete()
    features.log(request, "dosya silindi", "not #%d" % note.pk)
    messages.success(request, "Dosya silindi.")
    return _back(request, note)


# ---------- kontrol listesi ----------

@login_required
@require_POST
def checklist_add(request, pk):
    note, _ = _live_note(request, pk, EDITORS)
    form = ChecklistForm(request.POST)
    if not form.is_valid():
        messages.error(request, _form_errors(form))
    elif note.checklist_items.count() >= 100:
        messages.error(request, "Bir listede en fazla 100 madde olabilir.")
    else:
        ChecklistItem.objects.create(note=note, **form.cleaned_data)
    return _back(request, note)


@login_required
@require_POST
def checklist_update(request, pk, item_id):
    note, _ = _live_note(request, pk, EDITORS)
    item = get_object_or_404(ChecklistItem, pk=item_id, note=note)
    if request.POST.get("do") == "delete":
        item.delete()
    else:
        item.is_done = request.POST.get("do") == "done"
        item.save(update_fields=["is_done"])
    return _back(request, note)


# ---------- hatırlatmalar ----------

@login_required
@require_POST
def reminder_add(request, pk):
    note, _ = _live_note(request, pk)
    form = ReminderForm(request.POST)
    if form.is_valid():
        Reminder.objects.create(note=note, user=request.user, remind_at=form.cleaned_data["remind_at"])
        messages.success(request, "Hatırlatma kuruldu.")
    else:
        messages.error(request, _form_errors(form))
    return _back(request, note)


@login_required
@require_POST
def reminder_delete(request, pk, item_id):
    note, _ = services.get_note(request.user, pk)
    get_object_or_404(Reminder, pk=item_id, note=note, user=request.user).delete()
    return _back(request, note)


# ---------- yorumlar ----------

@login_required
@require_POST
def comment_add(request, pk):
    note, _ = _live_note(request, pk)
    form = CommentForm(request.POST)
    if not form.is_valid():
        messages.error(request, _form_errors(form))
        return _back(request, note)
    Comment.objects.create(note=note, user=request.user, body=form.cleaned_data["body"])
    # Not sahibine ve daha önce yorum yazıp hâlâ erişimi olanlara haber ver.
    ids = set(note.comments.values_list("user_id", flat=True)) | {note.notebook.user_id}
    ids.discard(request.user.id)
    for user in User.objects.filter(pk__in=ids, is_active=True):
        if services.access_level(user, note):
            features.notify(user, "%s, “%s” notuna yorum yazdı." % (request.user.full_name, note.display_title), note)
    return _back(request, note)


@login_required
@require_POST
def comment_delete(request, pk, item_id):
    note, level = services.get_note(request.user, pk)
    comment = get_object_or_404(Comment, pk=item_id, note=note)
    if comment.user_id != request.user.id and level != services.OWNER:
        return HttpResponse("Bu yorumu silemezsin.", status=403)
    comment.delete()
    return _back(request, note)


# ---------- bildirimler ----------

@login_required
def notifications(request):
    return render(request, "core/notifications.html", {"items": request.user.notifications.all()[:100]})


@login_required
def notification_count(request):
    features.deliver_due_reminders(request.user)
    return JsonResponse({"unread": request.user.notifications.filter(is_read=False).count()})


@login_required
@require_POST
def notification_open(request, pk):
    item = get_object_or_404(Notification, pk=pk, user=request.user)
    item.is_read = True
    item.save(update_fields=["is_read"])
    note = item.note
    if note is None or services.access_level(request.user, note) is None:
        messages.error(request, "Bu nota artık erişemiyorsun.")
        return redirect("notifications")
    return redirect(features.note_url(note, request.user))


@login_required
@require_POST
def notifications_read_all(request):
    request.user.notifications.filter(is_read=False).update(is_read=True)
    return redirect("notifications")


# ---------- şablonlar ----------

def _new_note(user, title, content):
    notebook = user.notebooks.order_by("created_at").first()
    if notebook is None:
        notebook = Notebook.objects.create(user=user, name="Notlarım")
    note = Note.objects.create(notebook=notebook, updated_by=user)
    services.update_note(note, user, title, content)
    return note


@login_required
def templates(request):
    return render(request, "core/templates.html", {
        "builtin": [(key, name) for key, (name, _) in features.BUILTIN_TEMPLATES.items()],
        "own": request.user.templates.all(),
    })


@login_required
@require_POST
def template_use(request):
    key = request.POST.get("template", "")
    if key in features.BUILTIN_TEMPLATES:
        name, content = features.BUILTIN_TEMPLATES[key]
    else:
        if not key.isdigit():
            raise Http404("Şablon bulunamadı.")
        item = get_object_or_404(Template, pk=int(key), user=request.user)
        name, content = item.name, item.content
    return redirect(_home_url(note=_new_note(request.user, name, content).pk))


@login_required
@require_POST
def template_save(request, pk):
    note, _ = services.get_note(request.user, pk, allowed=(services.OWNER,))
    Template.objects.create(user=request.user, name=note.display_title[:80], content=clean_html(note.content))
    messages.success(request, "Not şablon olarak kaydedildi.")
    return _back(request, note)


@login_required
@require_POST
def template_delete(request, pk):
    get_object_or_404(Template, pk=pk, user=request.user).delete()
    messages.success(request, "Şablon silindi.")
    return redirect("templates")


# ---------- dışa aktarma ----------

@login_required
def note_export(request, pk, fmt):
    note, _ = services.get_note(request.user, pk)
    if fmt == "pdf":
        # Yazdırma görünümü: tarayıcının "PDF olarak kaydet" seçeneği kullanılır.
        return render(request, "core/print.html", {
            "note": note,
            "body": mark_safe(clean_html(note.content)),
            "items": note.checklist_items.all(),
            "now": timezone.now(),
        })
    builders = {"txt": (export.as_text, "text/plain"), "md": (export.as_markdown, "text/markdown")}
    if fmt not in builders:
        return HttpResponseBadRequest("Bilinmeyen biçim.")
    build, content_type = builders[fmt]
    response = HttpResponse(build(note), content_type=content_type + "; charset=utf-8")
    name = "".join(ch for ch in note.display_title if ch.isalnum() or ch in " -_").strip()[:60] or "not"
    response["Content-Disposition"] = content_disposition_header(True, "%s.%s" % (name, fmt))
    return response
