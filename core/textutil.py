"""Metin yardımcıları: HTML'den düz metin ve Türkçe karakterlere duyarsız arama."""
import re
import unicodedata
from html.parser import HTMLParser

BLOCK_TAGS = {"p", "li", "h1", "h2", "h3", "div", "blockquote", "pre", "ol", "ul"}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(html):
    parser = _TextExtractor()
    parser.feed(html or "")
    parser.close()
    text = "".join(parser.parts).replace("\xa0", " ")
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def tr_lower(text):
    """Türkçe kurallarına göre küçük harf (İ -> i, I -> ı)."""
    return (text or "").replace("İ", "i").replace("I", "ı").lower()


def normalize(text):
    """Arama anahtarı: 'Alışveriş', 'ALIŞVERİŞ' ve 'alisveris' aynı sonucu verir."""
    decomposed = unicodedata.normalize("NFD", tr_lower(text))
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return plain.replace("ı", "i")
