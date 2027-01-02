"""Sayfalar ve işlemler."""
import hashlib
import json
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.db import DatabaseError, transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.formats import date_format
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from . import clientip, errors, features, services
from .forms import DeleteAccountForm, EmailAuthForm, NotebookForm, ProfileForm, RegisterForm, ShareForm
from .models import Note, Notebook, NoteShare, Tag, User
from .sanitize import clean_html
from .textutil import normalize

VIEWS = [
    ("all", "Tüm notlar"),
    ("pinned", "Sabitlenenler"),
    ("shared", "Benimle paylaşılan"),
    ("archive", "Arşiv"),
    ("trash", "Çöp kutusu"),
]
MAX_NOTE_LENGTH = 500_000
EDITORS = (services.OWNER, NoteShare.EDIT)


# ---------- yardımcılar ----------

def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise Http404("Geçersiz istek.")


def _own(model, user, value):
    """Kullanıcıya ait kaydı döndürür; değer boşsa None."""
    if not value:
        return None
    return get_object_or_404(model, pk=_int(value), user=user)


def _date(value):
    try:
        return parse_date(value or "")
    except ValueError:
        return None


def _home_url(**params):
    query = urlencode({key: value for key, value in params.items() if value})
    return reverse("home") + ("?" + query if query else "")


def _back(request, note):
    """Formdaki güvenli 'next' adresine, yoksa nota döner."""
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(
            target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(target)
    return redirect(_home_url(note=note.pk))


def _form_errors(form):
    return " ".join(error for errors in form.errors.values() for error in errors)


# ---------- hesaplar ----------

def register(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():  # hesap ve ilk defter ya birlikte oluşur ya hiç
                user = form.save()
                Notebook.objects.create(user=user, name="Notlarım")
        except DatabaseError as error:
            return errors.database_failure(request, error)
        login(request, user)
        return redirect("home")
    return render(request, "core/register.html", {"form": form})


class LimitedLoginView(LoginView):
    """Art arda hatalı girişleri geçici olarak engelleyen giriş sayfası."""

    template_name = "registration/login.html"
    authentication_form = EmailAuthForm
    redirect_authenticated_user = True
    max_failures = 5
    block_seconds = 300

    def _cache_key(self):
        raw = "%s|%s" % (clientip.client_ip(self.request) or "",
                         self.request.POST.get("username", "").strip().lower())
        return "login-fail:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def post(self, request, *args, **kwargs):
        if cache.get(self._cache_key(), 0) >= self.max_failures:
            form = self.get_form_class()(request)
            return self.render_to_response(self.get_context_data(form=form, blocked=True), status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        key = self._cache_key()
        cache.add(key, 0, self.block_seconds)
        cache.incr(key)
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete(self._cache_key())
        return super().form_valid(form)


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profil güncellendi.")
        return redirect("profile")
    return render(request, "core/profile.html", {"form": form})


def privacy(request):
    return render(request, "core/privacy.html")


@login_required
def account_delete(request):
    """Hesabı ve ona ait bütün not verilerini kalıcı olarak siler."""
    form = DeleteAccountForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        user = request.user
        try:
            with transaction.atomic():
                logout(request)
                user.delete()  # defterler, notlar, dosyalar, yorumlar birlikte silinir
                features.log(request, "hesap silindi")
        except DatabaseError as error:
            return errors.database_failure(request, error)
        messages.success(request, "Hesabın ve notların silindi.")
        return redirect("login")
    return render(request, "core/account_delete.html", {"form": form})


# ---------- ana sayfa ----------

@login_required
def home(request):
    user = request.user
    view = request.GET.get("view", "all")
    if view not in dict(VIEWS):
        view = "all"
    query = request.GET.get("q", "").strip()[:100]
    date_from = _date(request.GET.get("from"))
    date_to = _date(request.GET.get("to"))
    notebook = _own(Notebook, user, request.GET.get("notebook"))
    tag = _own(Tag, user, request.GET.get("tag"))

    if view == "shared":
        notes = Note.objects.filter(shares__user=user, deleted_at__isnull=True)
    else:
        notes = Note.objects.filter(notebook__user=user, deleted_at__isnull=(view != "trash"))
        if view == "archive":
            notes = notes.filter(is_archived=True)
        elif view == "pinned":
            notes = notes.filter(is_pinned=True, is_archived=False)
        elif view == "all":
            notes = notes.filter(is_archived=False)
    if notebook:
        notes = notes.filter(notebook=notebook)
    if tag:
        notes = notes.filter(tags=tag)
    for word in normalize(query).split():
        notes = notes.filter(search_text__contains=word)
    if date_from:
        notes = notes.filter(updated_at__date__gte=date_from)
    if date_to:
        notes = notes.filter(updated_at__date__lte=date_to)
    order = ("-deleted_at",) if view == "trash" else ("-is_pinned", "-updated_at")
    notes = list(notes.select_related("notebook", "notebook__user").prefetch_related("tags").order_by(*order))

    selected = level = None
    if request.GET.get("note"):
        selected, level = services.get_note(user, _int(request.GET["note"]))

    base_query = urlencode({key: value for key, value in (
        ("view", view if view != "all" else ""),
        ("notebook", notebook.pk if notebook else ""),
        ("tag", tag.pk if tag else ""),
        ("q", query),
        ("from", date_from.isoformat() if date_from else ""),
        ("to", date_to.isoformat() if date_to else ""),
    ) if value})
    list_url = reverse("home") + ("?" + base_query if base_query else "")

    in_use = Q(notes__deleted_at__isnull=True, notes__is_archived=False)
    context = {
        "views": VIEWS,
        "view": view,
        "view_label": dict(VIEWS)[view],
        "notebooks": user.notebooks.annotate(note_count=Count("notes", filter=in_use)).order_by("name"),
        "tags": user.tags.annotate(note_count=Count("notes", filter=Q(notes__deleted_at__isnull=True)))
        .filter(note_count__gt=0).order_by("name"),
        "notebook": notebook,
        "tag": tag,
        "query": query,
        "date_from": date_from.isoformat() if date_from else "",
        "date_to": date_to.isoformat() if date_to else "",
        "notes": notes,
        "selected": selected,
        "level": level,
        "base_query": base_query,
        "list_url": list_url,
        "colors": Notebook.COLORS,
    }
    if selected:
        context["current_url"] = "%s?%snote=%d" % (
            reverse("home"), base_query + "&" if base_query else "", selected.pk)
        context["readonly"] = level == NoteShare.VIEW or selected.deleted_at is not None
        if level == services.OWNER:
            context["tag_text"] = ", ".join(item.name for item in selected.tags.filter(user=user))
            context["shares"] = selected.shares.select_related("user")
            context["share_form"] = ShareForm()
        context["checklist"] = selected.checklist_items.all()
        context["attachments"] = selected.attachments.defer("data")
        context["comments"] = selected.comments.select_related("user")
        context["reminders"] = selected.reminders.filter(user=user, sent_at__isnull=True)
    return render(request, "core/app.html", context)


# ---------- notlar ----------

@login_required
@require_POST
def note_create(request):
    notebook = _own(Notebook, request.user, request.POST.get("notebook"))
    keep_filter = notebook is not None
    if notebook is None:
        notebook = request.user.notebooks.order_by("created_at").first()
    if notebook is None:
        notebook = Notebook.objects.create(user=request.user, name="Notlarım")
    note = Note.objects.create(notebook=notebook, updated_by=request.user)
    return redirect(_home_url(notebook=notebook.pk if keep_filter else None, note=note.pk))


@login_required
@require_POST
def note_save(request, pk):
    try:
        data = json.loads(request.body.decode("utf-8"))
        title, content, revision = str(data["title"]), str(data["content"]), int(data["revision"])
    except (UnicodeDecodeError, ValueError, KeyError, TypeError):
        return JsonResponse({"error": "Geçersiz istek."}, status=400)
    if len(content) > MAX_NOTE_LENGTH:
        return JsonResponse({"error": "Not çok büyük."}, status=413)
    try:
        # Blokta hata olursa eski sürüm kaydı dahil hiçbir yarım kayıt kalmaz (rollback).
        with transaction.atomic():
            note, _ = services.get_note(request.user, pk, allowed=EDITORS, lock=True)
            if note.deleted_at is not None:
                return JsonResponse({"error": "Çöpteki not düzenlenemez."}, status=409)
            if revision != note.revision:
                return JsonResponse({"error": "Not başka bir yerde değiştirildi."}, status=409)
            services.update_note(note, request.user, title, content)
    except DatabaseError as error:
        return errors.database_failure(request, error)
    return JsonResponse({
        "revision": note.revision,
        "title": note.display_title,
        "snippet": note.snippet,
        "updated": date_format(timezone.localtime(note.updated_at), "j M Y H:i"),
    })


@login_required
@require_POST
def note_action(request, pk):
    note, _ = services.get_note(request.user, pk, allowed=(services.OWNER,))
    action = request.POST.get("do")
    trashed = note.deleted_at is not None

    if trashed and action == "restore":
        note.deleted_at = None
        note.save(update_fields=["deleted_at"])
        messages.success(request, "Not geri yüklendi.")
        return redirect(_home_url(note=note.pk))
    if trashed and action == "purge":
        features.log(request, "not kalıcı silindi", "not #%d" % note.pk)
        note.delete()
        messages.success(request, "Not kalıcı olarak silindi.")
        return redirect(_home_url(view="trash"))
    if trashed:
        return HttpResponseBadRequest("Çöpteki notta bu işlem yapılamaz.")

    if action in ("pin", "unpin"):
        note.is_pinned = action == "pin"
        note.save(update_fields=["is_pinned"])
    elif action in ("archive", "unarchive"):
        note.is_archived = action == "archive"
        note.save(update_fields=["is_archived"])
        messages.success(request, "Not arşivlendi." if note.is_archived else "Not arşivden çıkarıldı.")
    elif action == "trash":
        note.deleted_at = timezone.now()
        note.save(update_fields=["deleted_at"])
        messages.success(request, "Not çöp kutusuna taşındı.")
    elif action == "move":
        target = _own(Notebook, request.user, request.POST.get("notebook"))
        if target is None:
            return HttpResponseBadRequest("Defter seçilmedi.")
        note.notebook = target
        note.save(update_fields=["notebook"])
        messages.success(request, "Not “%s” defterine taşındı." % target.name)
        return redirect(_home_url(note=note.pk))
    elif action == "tags":
        services.set_tags(note, request.user, request.POST.get("tags", ""))
        messages.success(request, "Etiketler güncellendi.")
    else:
        return HttpResponseBadRequest("Bilinmeyen işlem.")
    return _back(request, note)


@login_required
@require_POST
def note_share(request, pk):
    note, _ = services.get_note(request.user, pk, allowed=(services.OWNER,))
    if note.deleted_at is not None:
        return HttpResponseBadRequest("Çöpteki not paylaşılamaz.")
    form = ShareForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Geçerli bir e-posta adresi yaz.")
        return _back(request, note)
    target = User.objects.filter(email__iexact=form.cleaned_data["email"], is_active=True).first()
    if target is None:
        messages.error(request, "Bu e-posta ile kayıtlı bir kullanıcı yok.")
    elif target == request.user:
        messages.error(request, "Notu kendinle paylaşamazsın.")
    else:
        NoteShare.objects.update_or_create(
            note=note, user=target, defaults={"permission": form.cleaned_data["permission"]})
        features.notify(target, "%s, “%s” notunu seninle paylaştı." % (request.user.full_name, note.display_title), note)
        features.log(request, "not paylaşıldı", "not #%d, kullanıcı #%d" % (note.pk, target.pk))
        messages.success(request, "Not %s ile paylaşıldı." % target.full_name)
    return _back(request, note)


@login_required
@require_POST
def note_unshare(request, pk, share_id):
    note, _ = services.get_note(request.user, pk, allowed=(services.OWNER,))
    get_object_or_404(NoteShare, pk=share_id, note=note).delete()
    features.log(request, "paylaşım kaldırıldı", "not #%d" % note.pk)
    messages.success(request, "Paylaşım kaldırıldı.")
    return _back(request, note)


@login_required
def note_versions(request, pk):
    note, level = services.get_note(request.user, pk, allowed=EDITORS)
    versions = note.versions.select_related("editor")
    if request.GET.get("version"):
        chosen = get_object_or_404(versions, pk=_int(request.GET["version"]))
    else:
        chosen = versions.first()
    return render(request, "core/versions.html", {
        "note": note,
        "versions": versions,
        "chosen": chosen,
        "preview": mark_safe(clean_html(chosen.content)) if chosen else "",
        "back_url": _home_url(view=None if level == services.OWNER else "shared", note=note.pk),
        "can_restore": note.deleted_at is None,
    })


@login_required
@require_POST
def version_restore(request, pk, version_id):
    try:
        with transaction.atomic():
            note, level = services.get_note(request.user, pk, allowed=EDITORS, lock=True)
            if note.deleted_at is not None:
                return HttpResponseBadRequest("Çöpteki not geri alınamaz.")
            version = get_object_or_404(note.versions.all(), pk=version_id)
            services.restore_version(note, version, request.user)
    except DatabaseError as error:
        return errors.database_failure(request, error)
    messages.success(request, "Seçilen sürüm geri yüklendi.")
    return redirect(_home_url(view=None if level == services.OWNER else "shared", note=note.pk))


# ---------- defterler ve etiketler ----------

@login_required
@require_POST
def notebook_create(request):
    form = NotebookForm(request.POST, user=request.user)
    if form.is_valid():
        notebook = form.save(commit=False)
        notebook.user = request.user
        notebook.save()
        return redirect(_home_url(notebook=notebook.pk))
    messages.error(request, _form_errors(form))
    return redirect("home")


@login_required
@require_POST
def notebook_update(request, pk):
    notebook = get_object_or_404(Notebook, pk=pk, user=request.user)
    form = NotebookForm(request.POST, instance=notebook, user=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, "Defter güncellendi.")
    else:
        messages.error(request, _form_errors(form))
    return redirect(_home_url(notebook=pk))


@login_required
@require_POST
def notebook_delete(request, pk):
    notebook = get_object_or_404(Notebook, pk=pk, user=request.user)
    services.delete_notebook(notebook)
    messages.success(request, "Defter silindi; içindeki notlar çöp kutusuna taşındı.")
    return redirect("home")


@login_required
@require_POST
def tag_delete(request, pk):
    get_object_or_404(Tag, pk=pk, user=request.user).delete()
    messages.success(request, "Etiket silindi.")
    return redirect("home")
