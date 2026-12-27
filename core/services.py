"""İş kuralları: erişim yetkisi, kaydetme, sürüm geçmişi, defter silme ve etiketler."""
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from .models import Note, Notebook, NoteTag, NoteVersion, Tag
from .sanitize import clean_html
from .textutil import tr_lower

# Art arda yapılan düzenlemelerde en fazla bu sıklıkta yeni sürüm tutulur.
VERSION_INTERVAL = timedelta(minutes=5)
OWNER = "owner"


def access_level(user, note):
    """'owner', 'edit', 'view' veya erişim yoksa None döndürür."""
    if note.notebook.user_id == user.id:
        return OWNER
    if note.deleted_at is not None:
        return None
    share = note.shares.filter(user=user).first()
    return share.permission if share else None


def get_note(user, pk, allowed=(OWNER, "edit", "view"), lock=False):
    notes = Note.objects.select_for_update() if lock else Note.objects.all()
    note = notes.filter(pk=pk).first()
    level = access_level(user, note) if note else None
    if level is None:
        raise Http404("Not bulunamadı.")
    if level not in allowed:
        raise PermissionDenied("Bu işlem için yetkin yok.")
    return note, level


def _snapshot(note):
    NoteVersion.objects.create(
        note=note,
        editor=note.updated_by or note.notebook.user,
        title=note.title,
        content=note.content,
    )


def _write(note, editor, title, content):
    note.title = title
    note.content = content
    note.updated_by = editor
    note.updated_at = timezone.now()
    note.revision += 1
    note.save(update_fields=["title", "content", "updated_by", "updated_at", "revision"])


@transaction.atomic
def update_note(note, editor, title, content):
    """Notu kaydeder. Gerekirse önceki hâli sürüm geçmişine alır."""
    title = (title or "").strip()[:200]
    content = clean_html(content)
    if title == note.title and content == note.content:
        return False
    if note.title or note.content:
        latest = note.versions.first()
        someone_else = note.updated_by_id != editor.id
        if latest is None or someone_else or timezone.now() - latest.saved_at >= VERSION_INTERVAL:
            _snapshot(note)
    _write(note, editor, title, content)
    return True


@transaction.atomic
def restore_version(note, version, user):
    if (note.title, note.content) == (version.title, version.content):
        return
    if note.title or note.content:
        _snapshot(note)
    _write(note, user, version.title, version.content)


def unique_notebook_name(user, base):
    name, number = base, 2
    while user.notebooks.filter(name=name).exists():
        name = "%s %d" % (base, number)
        number += 1
    return name


@transaction.atomic
def delete_notebook(notebook):
    """Defteri siler; içindeki notlar kaybolmaz, başka deftere ve çöp kutusuna taşınır."""
    user = notebook.user
    target = user.notebooks.exclude(pk=notebook.pk).order_by("created_at").first()
    if target is None:
        target = Notebook.objects.create(user=user, name=unique_notebook_name(user, "Genel"))
    notebook.notes.filter(deleted_at__isnull=True).update(deleted_at=timezone.now())
    notebook.notes.update(notebook=target)
    notebook.delete()
    return target


@transaction.atomic
def set_tags(note, user, raw):
    """Virgülle ayrılmış etiketleri nota uygular."""
    wanted = {}
    for part in (raw or "").split(","):
        name = " ".join(part.split()).lstrip("#")[:40]
        if name:
            wanted.setdefault(tr_lower(name), name)
    existing = {tr_lower(tag.name): tag for tag in user.tags.all()}
    tags = [existing.get(key) or Tag.objects.create(user=user, name=name)
            for key, name in list(wanted.items())[:20]]
    NoteTag.objects.filter(note=note).exclude(tag__in=tags).delete()
    for tag in tags:
        NoteTag.objects.get_or_create(note=note, tag=tag)
