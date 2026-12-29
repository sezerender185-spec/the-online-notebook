"""Ziyaretçinin IP adresi.

Site bir tünelin arkasındayken REMOTE_ADDR herkes için aynıdır; gerçek adres vekilin
eklediği başlıktadır. Bu başlık dışarıdan taklit edilebildiği için yalnızca ayarda adı
verilmişse ve istek Unix soketinden (REMOTE_ADDR boş) geldiyse okunur.
"""
import ipaddress

from django.conf import settings


def client_ip(request):
    """Geçerli IP adresini metin olarak, bulunamazsa None döndürür."""
    address = request.META.get("REMOTE_ADDR", "")
    header = settings.CLIENT_IP_HEADER
    if header and not address:
        address = request.META.get(header, "")
    try:
        return str(ipaddress.ip_address(address.strip()))
    except ValueError:
        return None
