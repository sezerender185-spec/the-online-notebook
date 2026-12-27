"""Zengin metin için izin listesi tabanlı HTML temizleyici (XSS koruması).

Çıktı, girdiden kopyalanmaz; yalnızca izin verilen etiket ve nitelikler
yeniden üretilir, bütün metin kaçışlanır.
"""
import re
from html import escape
from html.parser import HTMLParser

ALLOWED_TAGS = {
    "p", "br", "strong", "b", "em", "i", "u", "s", "h1", "h2", "h3",
    "ol", "ul", "li", "blockquote", "pre", "code", "a", "span", "div",
}
VOID_TAGS = {"br"}
# Bu etiketlerin içeriği de tamamen atılır.
DROP_CONTENT_TAGS = {"script", "style", "iframe", "object", "template", "noscript", "svg", "math", "textarea", "title"}
SAFE_LINK_PREFIXES = ("http://", "https://", "mailto:")
QUILL_CLASS = re.compile(r"^ql-[a-z0-9-]+$")
LIST_KINDS = {"bullet", "ordered", "checked", "unchecked"}


class _Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.open_tags = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP_CONTENT_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth or tag not in ALLOWED_TAGS:
            return
        kept = []
        for name, value in attrs:
            value = value or ""
            if name == "class":
                classes = [item for item in value.split() if QUILL_CLASS.match(item)]
                if classes:
                    kept.append(("class", " ".join(classes)))
            elif tag == "a" and name == "href" and value.strip().lower().startswith(SAFE_LINK_PREFIXES):
                kept.append(("href", value.strip()))
            elif tag == "li" and name == "data-list" and value in LIST_KINDS:
                kept.append(("data-list", value))
        if tag == "a":
            kept += [("rel", "noopener noreferrer nofollow"), ("target", "_blank")]
        rendered = "".join(' %s="%s"' % (name, escape(value, quote=True)) for name, value in kept)
        self.out.append("<%s%s>" % (tag, rendered))
        if tag not in VOID_TAGS:
            self.open_tags.append(tag)

    def handle_endtag(self, tag):
        if tag in DROP_CONTENT_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth or tag not in self.open_tags:
            return
        while self.open_tags:
            current = self.open_tags.pop()
            self.out.append("</%s>" % current)
            if current == tag:
                break

    def handle_data(self, data):
        if not self.skip_depth:
            self.out.append(escape(data, quote=False))


def clean_html(html):
    cleaner = _Cleaner()
    cleaner.feed(html or "")
    cleaner.close()
    while cleaner.open_tags:
        cleaner.out.append("</%s>" % cleaner.open_tags.pop())
    return "".join(cleaner.out)
