"""Zamanı gelen bütün hatırlatmaları gönderir: py manage.py send_reminders (zamanlanmış görev için)."""
from django.core.management.base import BaseCommand

from core import features


class Command(BaseCommand):
    help = "Zamanı gelen hatırlatmaları gönderir."

    def handle(self, *args, **options):
        self.stdout.write("Gönderilen hatırlatma: %d" % features.deliver_due_reminders())
