#!/usr/bin/env bash
# Render her yayında bu betiği çalıştırır.
set -o errexit

pip install -r requirements-prod.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput

# Yönetici hesabı yalnızca bu üç değişken Render panelinde tanımlıysa oluşturulur.
if [ -n "${DJANGO_SUPERUSER_EMAIL:-}" ] && [ -n "${DJANGO_SUPERUSER_FULL_NAME:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
  python manage.py createsuperuser --noinput || echo "Yonetici hesabi olusturulmadi (zaten olabilir)."
fi
