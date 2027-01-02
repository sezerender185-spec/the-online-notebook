"""Kişisel verileri (e-posta, IP) günlüklerde ve işlem kayıtlarında maskeler."""
import ipaddress
import logging
import re

EMAIL = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
IPV4 = re.compile(r"\b(\d{1,3}\.\d{1,3}\.\d{1,3})\.\d{1,3}\b")


def mask_email(text):
    """ada@example.com -> a***@example.com"""
    return EMAIL.sub(r"\1***@\2", text)


def mask_ip(value):
    """Adresin son bölümünü siler: 203.0.113.57 -> 203.0.113.0 (IPv6'da /48)."""
    if not value:
        return None
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return None
    prefix = 24 if address.version == 4 else 48
    return str(ipaddress.ip_network("%s/%d" % (address, prefix), strict=False).network_address)


def redact(text):
    return IPV4.sub(r"\1.0", mask_email(text))


class RedactingFormatter(logging.Formatter):
    """Günlük satırının tamamını (hata izi dahil) yazılmadan önce maskeler."""

    def format(self, record):
        return redact(super().format(record))
