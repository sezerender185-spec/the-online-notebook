"""Yerel deneme için örnek hesaplar ve notlar: py manage.py seed_demo"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import services
from core.models import Note, Notebook, NoteShare, User

# YALNIZCA yerel deneme hesapları. Canlı ortamda bu komut çalışmaz.
DEMO_PASSWORD = "Deneme-Defter-2026"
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
        owner = self._user(*OWNER)
        friend = self._user(*FRIEND)
        if not User.objects.filter(email=ADMIN[0]).exists():
            User.objects.create_superuser(ADMIN[0], ADMIN[1], DEMO_PASSWORD)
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
        self.stdout.write(self.style.SUCCESS(
            "Örnek veri hazır. Hesap bilgileri: core/management/commands/seed_demo.py"))

    def _user(self, email, name):
        user = User.objects.filter(email=email).first()
        return user or User.objects.create_user(email, name, DEMO_PASSWORD)
