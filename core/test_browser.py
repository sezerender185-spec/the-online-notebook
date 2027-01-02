"""Uçtan uca testler: gerçek bir tarayıcıda (Playwright) temel akışlar.

Kurulum: py -m pip install -r requirements-dev.txt
Windows'ta yüklü Microsoft Edge kullanılır. Başka sistemlerde önce: playwright install chromium
"""
import os
import unittest

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.cache import cache
from django.utils.crypto import get_random_string

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # Playwright kurulu değilse bu testler atlanır.
    sync_playwright = None

from .models import Note, Notebook, User

PASSWORD = "T-" + get_random_string(16)
CHANNEL = os.environ.get("E2E_BROWSER_CHANNEL", "msedge" if os.name == "nt" else "") or None


@unittest.skipIf(sync_playwright is None, "Playwright kurulu değil")
class BrowserTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        # Playwright'ın olay döngüsü açıkken testin veritabanına bakabilmesi için.
        cls._async_setting = os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE")
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(channel=CHANNEL)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        super().tearDownClass()
        if cls._async_setting is None:
            os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)

    def setUp(self):
        cache.clear()

    def new_page(self):
        context = self.browser.new_context(base_url=self.live_server_url)
        self.addCleanup(context.close)
        page = context.new_page()
        page.set_default_timeout(15000)
        return page

    def user(self, email, name):
        user = User.objects.create_user(email, name, PASSWORD)
        Notebook.objects.create(user=user, name="Notlarım")
        return user

    def login(self, email):
        page = self.new_page()
        page.goto("/login/")
        page.fill("input[name=username]", email)
        page.fill("input[name=password]", PASSWORD)
        page.press("input[name=password]", "Enter")
        expect(page.get_by_role("button", name="+ Yeni not")).to_be_visible()
        return page

    def write_note(self, page, title, text):
        page.get_by_role("button", name="+ Yeni not").click()
        page.fill("#title", title)
        page.locator(".ql-editor").click()
        page.keyboard.type(text)
        expect(page.locator("#save-status")).to_have_text("Kaydedildi")

    def test_register_write_autosave_and_search(self):
        page = self.new_page()
        page.goto("/register/")
        page.fill("input[name=full_name]", "Ece Kaya")
        page.fill("input[name=email]", "ece@example.com")
        page.fill("input[name=password1]", PASSWORD)
        page.fill("input[name=password2]", PASSWORD)
        expect(page.locator("input[name=consent]")).not_to_be_checked()
        page.check("input[name=consent]")
        page.press("input[name=password2]", "Enter")
        self.write_note(page, "Alışveriş", "Süt ve ekmek")
        page.reload()
        expect(page.locator("#title")).to_have_value("Alışveriş")
        expect(page.locator(".ql-editor")).to_contain_text("Süt ve ekmek")
        page.fill("input[name=q]", "alisveris")
        page.press("input[name=q]", "Enter")
        expect(page.locator(".note-list .card")).to_have_count(1)

    def test_checklist_file_and_template(self):
        self.user("ada@example.com", "Ada Yılmaz")
        page = self.login("ada@example.com")
        self.write_note(page, "Ödev", "Rapor")

        page.locator("summary", has_text="Kontrol listesi").click()
        page.fill("input[name=text]", "Kaynakları oku")
        page.get_by_role("button", name="Ekle", exact=True).click()
        page.get_by_role("button", name="Tamamlandı işaretle").click()
        expect(page.get_by_role("button", name="İşareti kaldır")).to_be_visible()

        page.locator("summary", has_text="Dosyalar").click()
        page.set_input_files("input[name=file]", files=[
            {"name": "odev.txt", "mimeType": "text/plain", "buffer": b"deneme dosyasi"}])
        page.get_by_role("button", name="Yükle").click()
        link = page.get_by_role("link", name="odev.txt")
        expect(link).to_be_visible()
        self.assertEqual(page.request.get(link.get_attribute("href")).body(), b"deneme dosyasi")

        page.goto("/templates/")
        page.get_by_role("button", name="Bu şablonla not aç").first.click()
        expect(page.locator("#title")).to_have_value("Ders notu")

    def test_share_comment_and_notification(self):
        owner_user = self.user("ada@example.com", "Ada Yılmaz")
        self.user("can@example.com", "Can Demir")
        owner = self.login("ada@example.com")
        self.write_note(owner, "Proje planı", "İlk taslak")
        owner.locator("summary", has_text="Paylaş").click()
        owner.fill("input[name=email]", "can@example.com")
        owner.locator("details form button", has_text="Paylaş").click()
        expect(owner.locator(".share-list")).to_contain_text("Can Demir")

        friend = self.login("can@example.com")
        note = Note.objects.get(notebook__user=owner_user)
        friend.goto("/?view=shared&note=%d" % note.pk)
        expect(friend.locator("#title")).to_have_attribute("readonly", "")
        friend.locator("summary", has_text="Yorumlar").click()
        friend.fill("input[name=body]", "Güzel olmuş")
        friend.get_by_role("button", name="Gönder").click()
        expect(friend.locator(".comment")).to_contain_text("Güzel olmuş")

        owner.reload()
        expect(owner.locator("#unread-badge")).to_have_text("1")
