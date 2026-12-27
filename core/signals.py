"""Giriş ve kayıt olaylarını işlem kaydına yazar."""
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_save
from django.dispatch import receiver

from . import features
from .models import User


@receiver(user_logged_in)
def logged_in(sender, request, user, **kwargs):
    features.log(request, "giriş", user=user)


@receiver(user_logged_out)
def logged_out(sender, request, user, **kwargs):
    if user is not None:
        features.log(request, "çıkış", user=user)


@receiver(user_login_failed)
def login_failed(sender, credentials, request=None, **kwargs):
    features.log(request, "hatalı giriş", str(credentials.get("username", "")))


@receiver(post_save, sender=User)
def account_created(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        features.log(None, "hesap açıldı", user=instance)
