"""Hata durumunda sistemi ayakta tutan parçalar (graceful degradation)."""
import logging
import uuid

from django.db import Error as DatabaseFailure
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string

logger = logging.getLogger("core.errors")

DATABASE_MESSAGE = "Veritabanına şu an ulaşılamıyor. Değişiklik kaydedilmedi; biraz sonra tekrar dene."


def database_failure(request, error):
    """Ayrıntıyı yalnızca sunucu günlüğüne yazar, kullanıcıya sade bir yanıt döndürür."""
    reference = uuid.uuid4().hex[:8]
    logger.error("Veritabanı hatası ref=%s yol=%s", reference, request.path, exc_info=error)
    if request.content_type == "application/json":
        response = JsonResponse({"error": DATABASE_MESSAGE, "ref": reference}, status=503)
    else:
        # request verilmez: sayfa çizilirken veritabanına hiç dokunulmaz.
        response = HttpResponse(render_to_string("503.html", {"reference": reference}), status=503)
    response["Retry-After"] = "30"
    return response


def csrf_failure(request, reason=""):
    """Eskimiş ya da sahte formlar için anlaşılır bir 403 sayfası."""
    logger.warning("CSRF reddedildi yol=%s neden=%s", request.path, reason)
    return HttpResponse(render_to_string("403_csrf.html"), status=403)


class FriendlyErrorMiddleware:
    """Herhangi bir sayfada veritabanı hatası olursa siteyi çökertmeden yanıt verir."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if isinstance(exception, DatabaseFailure):
            return database_failure(request, exception)
        return None
