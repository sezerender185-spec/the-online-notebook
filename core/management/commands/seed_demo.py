"""Yerel deneme için örnek hesaplar ve notlar: py manage.py seed_demo"""
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.crypto import get_random_string

from core import services
from core.models import Note, Notebook, NoteShare, User

# YALNIZCA yerel deneme hesapları. Canlı ortamda bu komut çalışmaz.
# Parola koda yazılmaz: DEMO_PASSWORD ortam değişkeninden alınır, yoksa rastgele üretilir.
OWNER = ("ogrenci@example.com", "Deneme Öğrenci")
FRIEND = ("arkadas@example.com", "Deneme Arkadaş")
ADMIN = ("yonetici@example.com", "Deneme Yönetici")  # /admin/ paneli için

NOTES = [
    ("Dersler", "Yazılım Mühendisliği - hafta 8",
     "<h2>Gereksinim analizi</h2><p>İşlevsel ve <strong>işlevsel olmayan</strong> gereksinimler ayrılacak.</p>"
     "<ol><li data-list=\"bullet\">Paydaşları belirle</li><li data-list=\"bullet\">Kullanım durumlarını çiz</li></ol>",
     "ders, rapor"),
    ("Dersler", "Veritabanı notları",
     "<p>Birinci normal form: her alanda tek bir değer bulunur.</p>", "ders"),
    ("Kişisel", "Alışveriş listesi",
     "<ol><li data-list=\"unchecked\">Süt</li><li data-list=\"checked\">Ekmek</li>"
     "<li data-list=\"unchecked\">Çay</li></ol>", "ev"),
]


class Command(BaseCommand):
    help = "Yerel deneme için örnek kullanıcılar ve notlar oluşturur."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Örnek veri yalnızca DEBUG açıkken yüklenebilir.")
        self.password = os.environ.get("DEMO_PASSWORD") or get_random_string(14)
        self.created = []
        owner = self._user(*OWNER)
        friend = self._user(*FRIEND)
        if not User.objects.filter(email=ADMIN[0]).exists():
            User.objects.create_superuser(ADMIN[0], ADMIN[1], self.password)
            self.created.append(ADMIN[0])
        if self.created:
            self.stdout.write("Yeni hesaplar: %s" % ", ".join(self.created))
            self.stdout.write("Parolaları: %s" % self.password)
        if Note.objects.filter(notebook__user=owner).exists():
            self.stdout.write("Örnek notlar zaten var.")
            return
        colors = {"Dersler": "blue", "Kişisel": "green"}
        for notebook_name, title, content, tags in NOTES:
            notebook, _ = Notebook.objects.get_or_create(
                user=owner, name=notebook_name, defaults={"color": colors[notebook_name]})
            note = Note.objects.create(notebook=notebook, updated_by=owner)
            services.update_note(note, owner, title, content)
            services.set_tags(note, owner, tags)
            if title.startswith("Yazılım"):
                NoteShare.objects.create(note=note, user=friend, permission=NoteShare.EDIT)
        Notebook.objects.get_or_create(user=friend, name="Notlarım")
        self.stdout.write(self.style.SUCCESS("Örnek veri hazır."))

    def _user(self, email, name):
        user = User.objects.filter(email=email).first()
        if user is None:
            user = User.objects.create_user(email, name, self.password)
            self.created.append(email)
        return user
